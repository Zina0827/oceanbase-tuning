#!/usr/bin/env python3
"""Build Week5 B1 dynamic parameter-impact analysis outputs.

Inputs are existing Week4/Week5 artifacts. The script does not modify
OceanBase; it turns real feedback into B1-side dynamic evidence:

- sliding-window reward and metric deltas;
- workload-specific parameter rankings for OLTP/OLAP/MIXED;
- high/medium/low sensitivity levels;
- a safety-boundary view enriched with sensitivity evidence.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[3]
WEEK4_RESULTS = ROOT / "results" / "week4"
WEEK5_RESULTS = ROOT / "results" / "week5"
WEEK5_INTERFACES = ROOT / "interfaces" / "week5"
WEEK5_DOCS = ROOT / "docs" / "week5"

WINDOW_SIZE = 3
WORKLOAD_ALIASES = {
    "TPC-C": "OLTP",
    "BenchmarkSQL_TPC-C": "OLTP",
    "TPC-H": "OLAP",
    "TPC-H-22-lightweight-real": "OLAP",
    "lightweight_sql": "MIXED",
}


def ensure_dirs() -> None:
    for path in [WEEK5_RESULTS, WEEK5_INTERFACES, WEEK5_DOCS]:
        path.mkdir(parents=True, exist_ok=True)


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


def canonical_workload(value: str) -> str:
    return WORKLOAD_ALIASES.get(value, value)


def sensitivity_level(score: float) -> str:
    if score >= 0.70:
        return "HIGH"
    if score >= 0.40:
        return "MEDIUM"
    return "LOW"


def prepare_feedback(feedback: pd.DataFrame, boundary: pd.DataFrame) -> pd.DataFrame:
    if feedback.empty:
        return pd.DataFrame(
            columns=[
                "trial_id",
                "workload_type",
                "parameter_name",
                "old_value",
                "new_value",
                "reward",
                "throughput_gain",
                "p95_latency_change",
                "delta_norm",
                "ended_at",
            ]
        )
    safe_span = {
        row["parameter_name"]: max(to_float(row["safe_max"]) - to_float(row["safe_min"]), 1.0)
        for _, row in boundary.iterrows()
    }
    rows: list[dict[str, Any]] = []
    for _, row in feedback.iterrows():
        if row.get("status") != "success" or row.get("rollback_status") != "success":
            continue
        before_t = to_float(row.get("before_throughput"))
        after_t = to_float(row.get("after_throughput"))
        before_p95 = to_float(row.get("before_p95_latency_ms"))
        after_p95 = to_float(row.get("after_p95_latency_ms"))
        old_value = to_float(row.get("old_value"))
        new_value = to_float(row.get("new_value"))
        span = safe_span.get(row.get("parameter_name", ""), 1.0)
        rows.append(
            {
                "trial_id": row.get("trial_id"),
                "workload_type": canonical_workload(row.get("workload_type", "")),
                "parameter_name": row.get("parameter_name"),
                "old_value": old_value,
                "new_value": new_value,
                "reward": to_float(row.get("reward")),
                "throughput_gain": (after_t - before_t) / max(before_t, 1.0),
                "p95_latency_change": (after_p95 - before_p95) / max(before_p95, 1.0),
                "delta_norm": (new_value - old_value) / span,
                "ended_at": row.get("ended_at"),
            }
        )
    return pd.DataFrame(rows)


def build_sliding_window(feedback: pd.DataFrame) -> pd.DataFrame:
    if feedback.empty:
        return pd.DataFrame(
            columns=[
                "window_id",
                "workload_type",
                "parameter_name",
                "window_size",
                "trial_ids",
                "avg_reward",
                "avg_abs_reward",
                "avg_throughput_gain",
                "avg_p95_latency_change",
                "avg_delta_norm",
                "latest_ended_at",
            ]
        )
    rows: list[dict[str, Any]] = []
    ordered = feedback.sort_values(["parameter_name", "workload_type", "ended_at", "trial_id"])
    for (parameter, workload), group in ordered.groupby(["parameter_name", "workload_type"], sort=True):
        records = group.to_dict("records")
        for idx in range(len(records)):
            window = records[max(0, idx - WINDOW_SIZE + 1) : idx + 1]
            rows.append(
                {
                    "window_id": f"{parameter}_{workload}_{idx + 1:03d}",
                    "workload_type": workload,
                    "parameter_name": parameter,
                    "window_size": len(window),
                    "trial_ids": "|".join(str(item["trial_id"]) for item in window),
                    "avg_reward": round(sum(item["reward"] for item in window) / len(window), 6),
                    "avg_abs_reward": round(sum(abs(item["reward"]) for item in window) / len(window), 6),
                    "avg_throughput_gain": round(sum(item["throughput_gain"] for item in window) / len(window), 6),
                    "avg_p95_latency_change": round(sum(item["p95_latency_change"] for item in window) / len(window), 6),
                    "avg_delta_norm": round(sum(item["delta_norm"] for item in window) / len(window), 6),
                    "latest_ended_at": window[-1]["ended_at"],
                }
            )
    return pd.DataFrame(rows)


def build_workload_rankings(feature_matrix: pd.DataFrame, sliding: pd.DataFrame) -> pd.DataFrame:
    dynamic_by_key: dict[tuple[str, str], dict[str, float]] = {}
    if not sliding.empty:
        latest = sliding.sort_values("latest_ended_at").groupby(["parameter_name", "workload_type"], as_index=False).tail(1)
        for _, row in latest.iterrows():
            dynamic_by_key[(row["parameter_name"], row["workload_type"])] = {
                "dynamic_reward": to_float(row["avg_reward"]),
                "dynamic_abs_reward": to_float(row["avg_abs_reward"]),
                "dynamic_throughput_gain": to_float(row["avg_throughput_gain"]),
                "dynamic_p95_latency_change": to_float(row["avg_p95_latency_change"]),
                "dynamic_window_size": to_float(row["window_size"]),
            }

    rows: list[dict[str, Any]] = []
    for _, row in feature_matrix.iterrows():
        workload = canonical_workload(row["workload_type"])
        key = (row["parameter_name"], workload)
        dynamic = dynamic_by_key.get(key, {})
        static_impact = to_float(row.get("impact_score"))
        dynamic_reward = dynamic.get("dynamic_reward", 0.0)
        dynamic_abs_reward = dynamic.get("dynamic_abs_reward", 0.0)
        dynamic_evidence_weight = min(dynamic.get("dynamic_window_size", 0.0) / WINDOW_SIZE, 1.0)
        dynamic_component = 0.5 + 4.0 * dynamic_reward + 2.0 * dynamic_abs_reward
        dynamic_component = min(max(dynamic_component, 0.0), 1.0)
        final_score = (1.0 - 0.35 * dynamic_evidence_weight) * static_impact + 0.35 * dynamic_evidence_weight * dynamic_component
        rows.append(
            {
                "workload_type": workload,
                "parameter_name": row["parameter_name"],
                "category": row["category"],
                "static_impact_score": round(static_impact, 6),
                "dynamic_reward": round(dynamic_reward, 6),
                "dynamic_abs_reward": round(dynamic_abs_reward, 6),
                "dynamic_throughput_gain": round(dynamic.get("dynamic_throughput_gain", 0.0), 6),
                "dynamic_p95_latency_change": round(dynamic.get("dynamic_p95_latency_change", 0.0), 6),
                "dynamic_evidence_count": int(dynamic.get("dynamic_window_size", 0.0)),
                "final_dynamic_weight": round(final_score, 6),
                "evidence_type": "real_feedback_window" if dynamic else "week4_static_prior",
                "risk_level": row["risk_level"],
                "can_modify": row["can_modify"],
                "action_type": row["action_type"],
                "interpretation": row.get("interpretation", ""),
            }
        )
    ranked = pd.DataFrame(rows)
    ranked = ranked.sort_values(["workload_type", "final_dynamic_weight"], ascending=[True, False])
    ranked["rank"] = ranked.groupby("workload_type").cumcount() + 1
    return ranked[
        [
            "workload_type",
            "rank",
            "parameter_name",
            "category",
            "final_dynamic_weight",
            "static_impact_score",
            "dynamic_reward",
            "dynamic_abs_reward",
            "dynamic_throughput_gain",
            "dynamic_p95_latency_change",
            "dynamic_evidence_count",
            "evidence_type",
            "risk_level",
            "can_modify",
            "action_type",
            "interpretation",
        ]
    ]


def build_sensitivity(ranking: pd.DataFrame, boundary: pd.DataFrame) -> pd.DataFrame:
    agg = (
        ranking.groupby("parameter_name", as_index=False)
        .agg(
            max_dynamic_weight=("final_dynamic_weight", "max"),
            avg_dynamic_weight=("final_dynamic_weight", "mean"),
            max_abs_reward=("dynamic_abs_reward", "max"),
            real_evidence_count=("dynamic_evidence_count", "sum"),
        )
        .fillna(0)
    )
    boundary_cols = boundary[
        [
            "parameter_name",
            "category",
            "current_value",
            "safe_min",
            "safe_max",
            "risk_level",
            "can_modify",
            "auto_execute_allowed",
            "requires_approval",
            "rollback_value",
            "constraint_reason",
        ]
    ]
    merged = boundary_cols.merge(agg, on="parameter_name", how="left").fillna(0)
    max_reward = max(merged["max_abs_reward"].astype(float).max(), 0.001)
    rows: list[dict[str, Any]] = []
    for _, row in merged.iterrows():
        normalized_reward = to_float(row["max_abs_reward"]) / max_reward
        sensitivity_score = 0.65 * to_float(row["max_dynamic_weight"]) + 0.35 * normalized_reward
        rows.append(
            {
                "parameter_name": row["parameter_name"],
                "category": row["category"],
                "current_value": row["current_value"],
                "safe_min": row["safe_min"],
                "safe_max": row["safe_max"],
                "risk_level": row["risk_level"],
                "can_modify": row["can_modify"],
                "auto_execute_allowed": row["auto_execute_allowed"],
                "requires_approval": row["requires_approval"],
                "rollback_value": row["rollback_value"],
                "sensitivity_score": round(sensitivity_score, 6),
                "sensitivity_level": sensitivity_level(sensitivity_score),
                "real_evidence_count": int(to_float(row["real_evidence_count"])),
                "max_abs_reward": round(to_float(row["max_abs_reward"]), 6),
                "constraint_reason": row["constraint_reason"],
            }
        )
    result = pd.DataFrame(rows).sort_values("sensitivity_score", ascending=False)
    result["rank"] = range(1, len(result) + 1)
    return result[
        [
            "rank",
            "parameter_name",
            "category",
            "sensitivity_level",
            "sensitivity_score",
            "real_evidence_count",
            "max_abs_reward",
            "current_value",
            "safe_min",
            "safe_max",
            "risk_level",
            "can_modify",
            "auto_execute_allowed",
            "requires_approval",
            "rollback_value",
            "constraint_reason",
        ]
    ]


def build_dynamic_boundary(boundary: pd.DataFrame, sensitivity: pd.DataFrame) -> pd.DataFrame:
    merged = boundary.merge(
        sensitivity[
            [
                "parameter_name",
                "sensitivity_level",
                "sensitivity_score",
                "real_evidence_count",
                "max_abs_reward",
            ]
        ],
        on="parameter_name",
        how="left",
    ).fillna("")
    merged["dynamic_guard"] = merged.apply(
        lambda row: "max_2_trials_per_round_and_rollback_required"
        if row["sensitivity_level"] == "HIGH"
        else "standard_safe_window_and_rollback_required",
        axis=1,
    )
    return merged


def write_doc(sliding: pd.DataFrame, ranking: pd.DataFrame, sensitivity: pd.DataFrame) -> None:
    real_windows = int((sliding["window_size"].astype(int) > 0).sum()) if not sliding.empty else 0
    high_count = int((sensitivity["sensitivity_level"] == "HIGH").sum())
    medium_count = int((sensitivity["sensitivity_level"] == "MEDIUM").sum())
    low_count = int((sensitivity["sensitivity_level"] == "LOW").sum())

    lines = [
        "# Week5 B1 动态参数影响分析补充报告",
        "",
        "## 目标",
        "",
        "补齐 Week5 对 B1 的动态化要求：滑动窗口实时更新、按 OLTP/OLAP/MIXED 输出差异化参数权重榜单、参数敏感度高/中/低分级，并把结果回写为 B2 可消费的安全边界增强文件。",
        "",
        "## 数据来源",
        "",
        "- 静态先验：`b1_b2/results/week4/b1_feature_matrix_real_week4.csv`。",
        "- 安全边界：`b1_b2/interfaces/week5/b1_parameter_safety_boundary.csv`。",
        "- 真实反馈：`b1_b2/results/week5/b2_online_feedback_buffer.csv`，当前 8 条真实闭环 feedback。",
        "",
        "## 方法",
        "",
        f"- 滑动窗口大小：最近 {WINDOW_SIZE} 条同参数、同负载反馈。",
        "- 动态指标：avg_reward、avg_abs_reward、avg_throughput_gain、avg_p95_latency_change、avg_delta_norm。",
        "- 差异化权重：以 Week4 impact_score 为静态先验，按真实窗口证据对权重进行修正。",
        "- 敏感度分级：综合 workload 最大动态权重和真实 reward 振幅，划分 HIGH/MEDIUM/LOW。",
        "",
        "## 结果概览",
        "",
        f"- 滑动窗口记录：{real_windows} 条。",
        f"- HIGH 敏感参数：{high_count} 个。",
        f"- MEDIUM 敏感参数：{medium_count} 个。",
        f"- LOW 敏感参数：{low_count} 个。",
        "",
        "## 各负载 Top5 参数",
        "",
    ]
    for workload in ["OLTP", "OLAP", "MIXED"]:
        lines.append(f"### {workload}")
        top = ranking[ranking["workload_type"] == workload].head(5)
        lines.append("")
        lines.append("| rank | parameter | weight | evidence | sensitivity_hint |")
        lines.append("|---:|---|---:|---|---|")
        sens_map = sensitivity.set_index("parameter_name")["sensitivity_level"].to_dict()
        for _, row in top.iterrows():
            lines.append(
                f"| {row['rank']} | {row['parameter_name']} | {row['final_dynamic_weight']} | "
                f"{row['evidence_type']} | {sens_map.get(row['parameter_name'], 'LOW')} |"
            )
        lines.append("")
    lines.extend(
        [
            "## 产出文件",
            "",
            "- `b1_b2/results/week5/b1_sliding_window_impact_week5.csv`",
            "- `b1_b2/results/week5/b1_workload_specific_weights_week5.csv`",
            "- `b1_b2/results/week5/b1_parameter_sensitivity_levels_week5.csv`",
            "- `b1_b2/interfaces/week5/b1_dynamic_safety_boundary_week5.csv`",
            "",
            "## 限制",
            "",
            "- 当前真实 feedback 只有 8 条，滑动窗口是可持续更新机制的 v1，不代表统计上稳定的最终结论。",
            "- OLTP/OLAP/MIXED 的负载标签来自 trial plan；底层 workload 仍是本机轻量读写 runner，尚未替换为完整 BenchmarkSQL/TPC-H。",
            "- 未命中真实 feedback 的参数仍主要依赖 Week4 静态先验，报告中用 `week4_static_prior` 标注。",
        ]
    )
    (WEEK5_DOCS / "b1_dynamic_parameter_impact_week5.md").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    ensure_dirs()
    feature_matrix = read_csv(WEEK4_RESULTS / "b1_feature_matrix_real_week4.csv")
    boundary = read_csv(WEEK5_INTERFACES / "b1_parameter_safety_boundary.csv")
    feedback = read_csv(WEEK5_RESULTS / "b2_online_feedback_buffer.csv")
    prepared_feedback = prepare_feedback(feedback, boundary)
    sliding = build_sliding_window(prepared_feedback)
    ranking = build_workload_rankings(feature_matrix, sliding)
    sensitivity = build_sensitivity(ranking, boundary)
    dynamic_boundary = build_dynamic_boundary(boundary, sensitivity)

    sliding.to_csv(WEEK5_RESULTS / "b1_sliding_window_impact_week5.csv", index=False)
    ranking.to_csv(WEEK5_RESULTS / "b1_workload_specific_weights_week5.csv", index=False)
    sensitivity.to_csv(WEEK5_RESULTS / "b1_parameter_sensitivity_levels_week5.csv", index=False)
    dynamic_boundary.to_csv(WEEK5_INTERFACES / "b1_dynamic_safety_boundary_week5.csv", index=False)
    write_doc(sliding, ranking, sensitivity)

    print(
        json.dumps(
            {
                "feedback_rows": int(len(prepared_feedback)),
                "sliding_rows": int(len(sliding)),
                "workload_ranking_rows": int(len(ranking)),
                "sensitivity_rows": int(len(sensitivity)),
                "high_sensitivity": int((sensitivity["sensitivity_level"] == "HIGH").sum()),
                "medium_sensitivity": int((sensitivity["sensitivity_level"] == "MEDIUM").sum()),
                "low_sensitivity": int((sensitivity["sensitivity_level"] == "LOW").sum()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
