#!/usr/bin/env python3
"""Week6 tuning-efficiency comparison v1.

This script compares policy selection efficiency with existing data only.
It is an offline replay/surrogate comparison, not a new real experiment.
"""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[3]
WEEK5_RESULTS = ROOT / "results" / "week5"
WEEK6_RESULTS = ROOT / "results" / "week6"
WEEK6_DOCS = ROOT / "docs" / "week6"

EFFICIENCY_CURVE = WEEK6_RESULTS / "tuning_efficiency_curve_v1.csv"
EFFICIENCY_SUMMARY = WEEK6_RESULTS / "tuning_efficiency_summary_v1.csv"
EFFICIENCY_REPORT = WEEK6_DOCS / "tuning_efficiency_comparison_report_v1.md"


def ensure_dirs() -> None:
    WEEK6_RESULTS.mkdir(parents=True, exist_ok=True)
    WEEK6_DOCS.mkdir(parents=True, exist_ok=True)


def read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(path)
    return pd.read_csv(path, dtype=str).fillna("")


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value == "" or pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def real_feedback() -> pd.DataFrame:
    rows = read_csv(WEEK5_RESULTS / "b2_online_feedback_buffer.csv")
    return rows[(rows["status"] == "success") & (rows["rollback_status"] == "success")].copy()


def bandit_order(feedback: pd.DataFrame) -> list[str]:
    candidates = read_csv(WEEK5_RESULTS / "online_rl_candidates_v1.csv")
    order = [trial for trial in candidates["trial_id"].tolist() if trial in set(feedback["trial_id"])]
    remaining = [trial for trial in feedback["trial_id"].tolist() if trial not in order]
    return order + remaining


def bo_order(feedback: pd.DataFrame) -> list[str]:
    path = WEEK6_RESULTS / "pareto_candidates_v1.csv"
    if not path.exists():
        return bandit_order(feedback)
    candidates = read_csv(path)
    order = [trial for trial in candidates["trial_id"].tolist() if trial in set(feedback["trial_id"])]
    remaining = [trial for trial in feedback["trial_id"].tolist() if trial not in order]
    return order + remaining


def random_order(feedback: pd.DataFrame) -> list[str]:
    rows = feedback["trial_id"].tolist()
    rng = random.Random(42)
    rng.shuffle(rows)
    return rows


def build_curve(feedback: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    reward_by_trial = {row["trial_id"]: to_float(row["reward"]) for _, row in feedback.iterrows()}
    policies = {
        "random_replay_baseline": random_order(feedback),
        "contextual_bandit_replay": bandit_order(feedback),
        "multi_objective_bo_replay": bo_order(feedback),
    }
    curve: list[dict[str, Any]] = []
    summary: list[dict[str, Any]] = []
    for policy, order in policies.items():
        best = -10**9
        best_at = 0
        for idx, trial_id in enumerate(order, start=1):
            reward = reward_by_trial[trial_id]
            if reward > best:
                best = reward
                best_at = idx
            curve.append(
                {
                    "policy": policy,
                    "step": idx,
                    "trial_id": trial_id,
                    "reward": round(reward, 6),
                    "best_reward_so_far": round(best, 6),
                }
            )
        summary.append(
            {
                "policy": policy,
                "evaluated_real_trials": len(order),
                "best_reward": round(best, 6),
                "steps_to_best": best_at,
                "mean_reward_top3": round(
                    sum(reward_by_trial[trial] for trial in order[:3]) / max(min(3, len(order)), 1),
                    6,
                ),
            }
        )
    baseline_steps = next(row["steps_to_best"] for row in summary if row["policy"] == "random_replay_baseline")
    for row in summary:
        row["step_reduction_vs_random"] = round(
            (baseline_steps - row["steps_to_best"]) / max(baseline_steps, 1),
            6,
        )
    return curve, summary


def write_report(summary: list[dict[str, Any]]) -> None:
    lines = [
        "# Week6 调优效率对比报告 v1",
        "",
        "## 目的",
        "",
        "对比 random search、contextual bandit 和多目标 BO 在已有真实 feedback 上的离线回放效率。该报告用于支撑“策略优化”说明，不把离线回放写成真实在线 30% 提升。",
        "",
        "## 对比方法",
        "",
        "- 数据：Week5 已完成并回滚成功的真实 feedback。",
        "- 指标：前 k 次选择中的 best_reward_so_far、steps_to_best、top3 平均 reward。",
        "- random baseline：固定随机种子 42 的随机 trial 顺序。",
        "- contextual bandit：使用 `online_rl_candidates_v1.csv` 的候选排序，剩余真实 trial 按已有顺序补齐。",
        "- multi-objective BO：使用 `pareto_candidates_v1.csv` 的 Pareto/acquisition 排序，剩余真实 trial 按已有顺序补齐。",
        "",
        "## 结果",
        "",
        "| policy | real_trials | best_reward | steps_to_best | top3_mean_reward | step_reduction_vs_random |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in summary:
        lines.append(
            f"| {row['policy']} | {row['evaluated_real_trials']} | {row['best_reward']} | "
            f"{row['steps_to_best']} | {row['mean_reward_top3']} | {row['step_reduction_vs_random']} |"
        )
    lines.extend(
        [
            "",
            "## 解释边界",
            "",
            "- 当前样本只有 8 条，结论只能说明离线回放排序趋势。",
            "- 若要声称真实在线收敛速度提升 30% 以上，需要在独立 BenchmarkSQL/TPC-H 环境中跑固定预算对照实验。",
            "- 本报告的价值是把“有没有优化策略”讲清楚，并明确还不能夸大为稳定线上收益。",
        ]
    )
    EFFICIENCY_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ensure_dirs()
    feedback = real_feedback()
    curve, summary = build_curve(feedback)
    write_csv(EFFICIENCY_CURVE, curve, ["policy", "step", "trial_id", "reward", "best_reward_so_far"])
    write_csv(
        EFFICIENCY_SUMMARY,
        summary,
        [
            "policy",
            "evaluated_real_trials",
            "best_reward",
            "steps_to_best",
            "mean_reward_top3",
            "step_reduction_vs_random",
        ],
    )
    write_report(summary)
    print(json.dumps({"real_trials": len(feedback), "policies": len(summary)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
