#!/usr/bin/env python3
"""Week6 offline RL strategy optimization v2.

This script keeps the Week5 online loop intact and adds a conservative offline
policy layer for small-sample tuning. It uses offline samples as weak priors,
real feedback as stronger evidence, and ranks planned actions by an
uncertainty-penalized fitted reward score.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
WEEK4_RESULTS = ROOT / "results" / "week4"
WEEK5_RESULTS = ROOT / "results" / "week5"
WEEK5_INTERFACES = ROOT / "interfaces" / "week5"
WEEK6_RESULTS = ROOT / "results" / "week6"
WEEK6_DOCS = ROOT / "docs" / "week6"

FEEDBACK = WEEK5_RESULTS / "b2_online_feedback_buffer.csv"
PLANNED_TRIALS = WEEK5_RESULTS / "real_parameter_trial_plan.csv"
OFFLINE_EVAL = WEEK4_RESULTS / "b2_offline_eval_real_week4.csv"
IMPORTANCE = WEEK4_RESULTS / "b1_top30_parameter_importance_real_week4.csv"
BOUNDARY = WEEK5_INTERFACES / "b1_parameter_safety_boundary.csv"
NOISE_FLOOR = WEEK6_RESULTS / "noise_floor_summary_v1.csv"

CHECKPOINT = WEEK6_RESULTS / "offline_rl_policy_v2_checkpoint.json"
METRICS = WEEK6_RESULTS / "offline_rl_policy_v2_metrics.csv"
CANDIDATES = WEEK6_RESULTS / "offline_rl_policy_v2_candidates.csv"
REJECTIONS = WEEK6_RESULTS / "offline_rl_policy_v2_rejections.csv"
REPORT = WEEK6_DOCS / "offline_rl_strategy_optimization_v2.md"

SAFE_AUTO_PARAMETERS = {
    "log_disk_utilization_limit_threshold",
    "log_disk_utilization_threshold",
    "log_disk_throttling_percentage",
}

WORKLOAD_ENCODING = {
    "OLTP": [1.0, 0.0, 0.0],
    "OLAP": [0.0, 1.0, 0.0],
    "MIXED": [0.0, 0.0, 1.0],
    "TPC-C": [1.0, 0.0, 0.0],
    "TPC-H": [0.0, 1.0, 0.0],
}

FEATURE_NAMES = [
    "bias",
    "workload_oltp",
    "workload_olap",
    "workload_mixed",
    "old_norm",
    "new_norm",
    "delta_norm",
    "importance_score",
    "before_throughput_norm",
    "before_p95_norm",
    "is_limit_threshold",
    "is_utilization_threshold",
    "is_throttling_percentage",
]


@dataclass
class Sample:
    sample_id: str
    source_type: str
    workload_type: str
    parameter_name: str
    old_value: float
    new_value: float
    safe_min: float
    safe_max: float
    before_throughput: float
    before_p95_latency_ms: float
    reward: float
    weight: float


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in fieldnames})


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except Exception:
        return default


def normalize_int(value: Any) -> int:
    number = float(value)
    rounded = int(round(number))
    if abs(number - rounded) <= 0.5:
        return rounded
    raise ValueError(f"unsafe non-integer candidate: {value}")


def boundaries_by_parameter() -> dict[str, dict[str, str]]:
    return {row["parameter_name"]: row for row in read_csv(BOUNDARY)}


def importance_by_parameter() -> dict[str, float]:
    return {row["parameter_name"]: to_float(row.get("importance_score")) for row in read_csv(IMPORTANCE)}


def feedback_rows() -> list[dict[str, str]]:
    rows = read_csv(FEEDBACK)
    return [
        row
        for row in rows
        if row.get("status") == "success"
        and row.get("rollback_status") == "success"
        and row.get("reward") not in {"", None}
    ]


def workload_vector(workload_type: str) -> list[float]:
    return WORKLOAD_ENCODING.get(workload_type, [0.0, 0.0, 1.0])


def feature_vector(
    workload_type: str,
    parameter_name: str,
    old_value: float,
    new_value: float,
    safe_min: float,
    safe_max: float,
    importance_score: float,
    before_throughput: float,
    before_p95_latency_ms: float,
) -> list[float]:
    span = max(safe_max - safe_min, 1.0)
    return [
        1.0,
        *workload_vector(workload_type),
        (old_value - safe_min) / span,
        (new_value - safe_min) / span,
        (new_value - old_value) / span,
        importance_score,
        min(before_throughput / 3000.0, 5.0),
        min(before_p95_latency_ms / 1000.0, 5.0),
        1.0 if parameter_name == "log_disk_utilization_limit_threshold" else 0.0,
        1.0 if parameter_name == "log_disk_utilization_threshold" else 0.0,
        1.0 if parameter_name == "log_disk_throttling_percentage" else 0.0,
    ]


def build_training_samples(real_weight: float, offline_weight: float) -> list[Sample]:
    boundaries = boundaries_by_parameter()
    importance = importance_by_parameter()
    samples: list[Sample] = []

    for row in read_csv(OFFLINE_EVAL):
        parameter = row.get("parameter_name", "")
        boundary = boundaries.get(parameter)
        if parameter not in SAFE_AUTO_PARAMETERS or not boundary:
            continue
        safe_min = to_float(boundary.get("safe_min"))
        safe_max = to_float(boundary.get("safe_max"), safe_min + 1.0)
        old_value = to_float(boundary.get("current_value"))
        new_value = min(max(to_float(row.get("recommended_value"), old_value), safe_min), safe_max)
        samples.append(
            Sample(
                sample_id=f"offline_{len(samples) + 1:03d}",
                source_type="offline_prior",
                workload_type=row.get("workload_type", ""),
                parameter_name=parameter,
                old_value=old_value,
                new_value=new_value,
                safe_min=safe_min,
                safe_max=safe_max,
                before_throughput=to_float(row.get("baseline_throughput")),
                before_p95_latency_ms=to_float(row.get("baseline_p95_latency_ms")),
                reward=to_float(row.get("estimated_reward")),
                weight=offline_weight,
            )
        )

    for row in feedback_rows():
        parameter = row.get("parameter_name", "")
        boundary = boundaries.get(parameter)
        if parameter not in SAFE_AUTO_PARAMETERS or not boundary:
            continue
        rollback_verified = str(row.get("rollback_verified", "")).strip()
        if rollback_verified and rollback_verified.lower() not in {"true", "1", "yes"}:
            continue
        safe_min = to_float(boundary.get("safe_min"))
        safe_max = to_float(boundary.get("safe_max"), safe_min + 1.0)
        samples.append(
            Sample(
                sample_id=f"real_{row.get('trial_id')}",
                source_type="real_feedback",
                workload_type=row.get("workload_type", ""),
                parameter_name=parameter,
                old_value=to_float(row.get("old_value")),
                new_value=to_float(row.get("new_value")),
                safe_min=safe_min,
                safe_max=safe_max,
                before_throughput=to_float(row.get("before_throughput")),
                before_p95_latency_ms=to_float(row.get("before_p95_latency_ms")),
                reward=to_float(row.get("reward")),
                weight=real_weight,
            )
        )
    _ = importance
    return samples


def solve_linear_system(matrix: list[list[float]], vector: list[float]) -> list[float]:
    n = len(vector)
    aug = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        aug[col], aug[pivot] = aug[pivot], aug[col]
        if abs(aug[col][col]) < 1e-12:
            continue
        divisor = aug[col][col]
        aug[col] = [value / divisor for value in aug[col]]
        for row_idx in range(n):
            if row_idx == col:
                continue
            factor = aug[row_idx][col]
            aug[row_idx] = [aug[row_idx][i] - factor * aug[col][i] for i in range(n + 1)]
    return [aug[i][-1] for i in range(n)]


def train_fitted_reward(samples: list[Sample], ridge: float) -> dict[str, Any]:
    dim = len(FEATURE_NAMES)
    xtx = [[0.0 for _ in range(dim)] for _ in range(dim)]
    xty = [0.0 for _ in range(dim)]
    importance = importance_by_parameter()
    for sample in samples:
        features = feature_vector(
            sample.workload_type,
            sample.parameter_name,
            sample.old_value,
            sample.new_value,
            sample.safe_min,
            sample.safe_max,
            importance.get(sample.parameter_name, 0.0),
            sample.before_throughput,
            sample.before_p95_latency_ms,
        )
        for i in range(dim):
            xty[i] += sample.weight * features[i] * sample.reward
            for j in range(dim):
                xtx[i][j] += sample.weight * features[i] * features[j]
    for i in range(dim):
        xtx[i][i] += ridge
    weights = solve_linear_system(xtx, xty)
    residuals = []
    for sample in samples:
        pred = predict_reward(weights, sample)
        residuals.append(pred - sample.reward)
    mse = sum(error * error for error in residuals) / max(len(residuals), 1)
    residual_std = math.sqrt(mse)
    return {
        "algorithm": "conservative_offline_fitted_reward_policy_v2",
        "feature_names": FEATURE_NAMES,
        "weights": weights,
        "ridge": ridge,
        "train_samples": len(samples),
        "train_mse": round(mse, 8),
        "residual_std": round(residual_std, 8),
        "trained_at": now(),
    }


def predict_reward(weights: list[float], sample: Sample) -> float:
    importance = importance_by_parameter()
    features = feature_vector(
        sample.workload_type,
        sample.parameter_name,
        sample.old_value,
        sample.new_value,
        sample.safe_min,
        sample.safe_max,
        importance.get(sample.parameter_name, 0.0),
        sample.before_throughput,
        sample.before_p95_latency_ms,
    )
    return float(sum(w * x for w, x in zip(weights, features)))


def predict_reward_from_values(
    model: dict[str, Any],
    workload_type: str,
    parameter_name: str,
    old_value: float,
    new_value: float,
    safe_min: float,
    safe_max: float,
    before_throughput: float,
    before_p95_latency_ms: float,
) -> float:
    features = feature_vector(
        workload_type,
        parameter_name,
        old_value,
        new_value,
        safe_min,
        safe_max,
        importance_by_parameter().get(parameter_name, 0.0),
        before_throughput,
        before_p95_latency_ms,
    )
    return float(sum(w * x for w, x in zip(model["weights"], features)))


def sample_support(samples: list[Sample]) -> dict[str, dict[str, Any]]:
    support: dict[str, dict[str, Any]] = {}
    for sample in samples:
        item = support.setdefault(sample.parameter_name, {"real": 0, "offline": 0, "values": []})
        if sample.source_type == "real_feedback":
            item["real"] += 1
        else:
            item["offline"] += 1
        item["values"].append(sample.new_value)
    return support


def noise_by_config() -> dict[str, float]:
    noise: dict[str, float] = {}
    for row in read_csv(NOISE_FLOOR):
        noise[row.get("config_id", "")] = to_float(row.get("reward_noise_band_95pct"))
    return noise


def latest_baseline_by_parameter(real_rows: list[dict[str, str]]) -> dict[str, dict[str, float]]:
    baseline: dict[str, dict[str, float]] = {}
    for row in real_rows:
        baseline[row.get("parameter_name", "")] = {
            "before_throughput": to_float(row.get("before_throughput"), 2600.0),
            "before_p95_latency_ms": to_float(row.get("before_p95_latency_ms"), 0.8),
        }
    return baseline


def safety_check(trial: dict[str, str], tried_trial_ids: set[str]) -> tuple[bool, str]:
    parameter = trial.get("parameter_name", "")
    if trial.get("trial_id") in tried_trial_ids:
        return False, "already_has_real_feedback"
    if parameter not in SAFE_AUTO_PARAMETERS:
        return False, "not_in_auto_allowlist"
    if trial.get("risk_level") != "LOW":
        return False, "risk_level_not_low"
    if str(trial.get("requires_approval")) not in {"0", "False", "false"}:
        return False, "requires_manual_approval"
    try:
        new_value = normalize_int(trial.get("new_value"))
        rollback_value = normalize_int(trial.get("rollback_value"))
    except Exception as exc:
        return False, f"invalid_int_value:{type(exc).__name__}"
    safe_min = to_float(trial.get("safe_min"))
    safe_max = to_float(trial.get("safe_max"), safe_min)
    old_value = normalize_int(trial.get("old_value"))
    if not (safe_min <= new_value <= safe_max):
        return False, "new_value_outside_safe_range"
    if rollback_value != old_value:
        return False, "rollback_value_mismatch_plan_old_value"
    return True, "accepted"


def uncertainty_penalty(
    trial: dict[str, str],
    support: dict[str, dict[str, Any]],
    model: dict[str, Any],
    beta: float,
    noise: dict[str, float],
) -> tuple[float, str]:
    parameter = trial.get("parameter_name", "")
    new_value = float(normalize_int(trial.get("new_value")))
    item = support.get(parameter, {"real": 0, "offline": 0, "values": []})
    real_count = int(item["real"])
    offline_count = int(item["offline"])
    support_count = real_count + 0.25 * offline_count
    nearest_distance = min((abs(new_value - float(value)) for value in item.get("values", [])), default=999.0)
    span = max(to_float(trial.get("safe_max")) - to_float(trial.get("safe_min")), 1.0)
    evidence_penalty = model["residual_std"] / math.sqrt(max(support_count, 0.25))
    distance_penalty = 0.015 * min(nearest_distance / span, 1.0)
    noise_key = f"candidate_{parameter}_{int(new_value)}"
    noise_penalty = 0.25 * noise.get(noise_key, 0.0)
    no_real_penalty = 0.02 if real_count == 0 else 0.0
    total = beta * evidence_penalty + distance_penalty + noise_penalty + no_real_penalty
    reason = (
        f"uncertainty=residual/sqrt(evidence) {evidence_penalty:.6f}; "
        f"distance {distance_penalty:.6f}; noise {noise_penalty:.6f}; "
        f"no_real {no_real_penalty:.6f}; real={real_count}; offline={offline_count}"
    )
    return total, reason


def generate_policy_candidates(
    model: dict[str, Any],
    samples: list[Sample],
    limit: int,
    beta: float,
    min_conservative_score: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    support = sample_support(samples)
    noise = noise_by_config()
    real_rows = feedback_rows()
    tried_ids = {row.get("trial_id", "") for row in real_rows}
    baselines = latest_baseline_by_parameter(real_rows)
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for trial in read_csv(PLANNED_TRIALS):
        ok, reason = safety_check(trial, tried_ids)
        if not ok:
            rejected.append(
                {
                    "trial_id": trial.get("trial_id"),
                    "parameter_name": trial.get("parameter_name"),
                    "new_value": trial.get("new_value"),
                    "reject_reason": reason,
                }
            )
            continue

        parameter = trial["parameter_name"]
        baseline = baselines.get(parameter, {"before_throughput": 2600.0, "before_p95_latency_ms": 0.8})
        old_value = float(normalize_int(trial.get("old_value")))
        new_value = float(normalize_int(trial.get("new_value")))
        safe_min = to_float(trial.get("safe_min"))
        safe_max = to_float(trial.get("safe_max"), safe_min + 1.0)
        predicted = predict_reward_from_values(
            model,
            trial.get("workload_type", ""),
            parameter,
            old_value,
            new_value,
            safe_min,
            safe_max,
            baseline["before_throughput"],
            baseline["before_p95_latency_ms"],
        )
        penalty, penalty_reason = uncertainty_penalty(trial, support, model, beta, noise)
        conservative_score = predicted - penalty
        if conservative_score < min_conservative_score:
            rejected.append(
                {
                    "trial_id": trial.get("trial_id"),
                    "parameter_name": parameter,
                    "new_value": int(new_value),
                    "reject_reason": f"conservative_score_below_threshold:{conservative_score:.6f}",
                }
            )
            continue
        accepted.append(
            {
                "rank": 0,
                "trial_id": trial["trial_id"],
                "workload_type": trial["workload_type"],
                "parameter_name": parameter,
                "old_value": int(old_value),
                "new_value": int(new_value),
                "safe_min": safe_min,
                "safe_max": safe_max,
                "predicted_reward": round(predicted, 6),
                "uncertainty_penalty": round(penalty, 6),
                "conservative_score": round(conservative_score, 6),
                "selection_reason": penalty_reason,
            }
        )

    accepted.sort(key=lambda row: (-float(row["conservative_score"]), str(row["trial_id"])))
    for rank, row in enumerate(accepted[:limit], start=1):
        row["rank"] = rank
    return accepted[:limit], rejected


def save_checkpoint(model: dict[str, Any], samples: list[Sample], beta: float, min_score: float) -> None:
    real_count = sum(1 for sample in samples if sample.source_type == "real_feedback")
    offline_count = sum(1 for sample in samples if sample.source_type == "offline_prior")
    payload = {
        **model,
        "offline_samples": offline_count,
        "real_samples": real_count,
        "policy": {
            "type": "uncertainty_penalized_conservative_policy",
            "score": "predicted_reward - beta * uncertainty - distance/noise/no-real penalties",
            "beta": beta,
            "min_conservative_score": min_score,
            "offline_samples_are_prior_only": True,
        },
    }
    CHECKPOINT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def save_metrics(model: dict[str, Any], samples: list[Sample], candidates: list[dict[str, Any]], rejected: list[dict[str, Any]]) -> None:
    real_count = sum(1 for sample in samples if sample.source_type == "real_feedback")
    offline_count = sum(1 for sample in samples if sample.source_type == "offline_prior")
    positive_real = sum(1 for sample in samples if sample.source_type == "real_feedback" and sample.reward > 0)
    write_csv(
        METRICS,
        [
            {
                "trained_at": model["trained_at"],
                "algorithm": model["algorithm"],
                "offline_samples": offline_count,
                "real_samples": real_count,
                "total_samples": len(samples),
                "positive_real_samples": positive_real,
                "ridge": model["ridge"],
                "train_mse": model["train_mse"],
                "residual_std": model["residual_std"],
                "accepted_candidates": len(candidates),
                "rejected_candidates": len(rejected),
            }
        ],
        [
            "trained_at",
            "algorithm",
            "offline_samples",
            "real_samples",
            "total_samples",
            "positive_real_samples",
            "ridge",
            "train_mse",
            "residual_std",
            "accepted_candidates",
            "rejected_candidates",
        ],
    )


def write_report(
    model: dict[str, Any],
    samples: list[Sample],
    candidates: list[dict[str, Any]],
    rejected: list[dict[str, Any]],
    beta: float,
    min_score: float,
) -> None:
    real_count = sum(1 for sample in samples if sample.source_type == "real_feedback")
    offline_count = sum(1 for sample in samples if sample.source_type == "offline_prior")
    lines = [
        "# Week6 离线强化学习策略优化 v2",
        "",
        "## 优化目标",
        "",
        "Week5 的在线训练 v1 已经打通 replay buffer -> 小样本 bandit -> 安全候选 -> 真实闭环，但排序主要依赖预测 reward。v2 在不重写闭环执行器的前提下，增加保守离线策略层，避免小样本下把离线估计或单次噪声误当成稳定收益。",
        "",
        "## 数据量",
        "",
        f"- 真实 feedback：{real_count} 条，来自本机 OceanBase 真实改参、回滚后的反馈表。",
        f"- 离线先验样本：{offline_count} 条，来自 Week4 离线评估，只以低权重参与训练。",
        f"- 总训练样本：{len(samples)} 条。",
        "",
        "## 算法",
        "",
        "- 算法名称：conservative offline fitted reward policy。",
        "- 模型：weighted ridge fitted reward model。",
        "- 策略：`conservative_score = predicted_reward - uncertainty_penalty`。",
        f"- 不确定性系数 beta：{beta}。",
        f"- 最低保守分阈值：{min_score}。",
        "- 离线样本只作为 prior，真实 feedback 权重更高；候选若缺少真实支持、远离已观测动作、落在噪声带内，会被额外扣分。",
        "",
        "## State / Action / Reward",
        "",
        "- State：workload 类型、参数名、当前值、安全上下界、B1 importance、before throughput、before P95 latency。",
        "- Action：单参数候选值、delta、delta_norm。",
        "- Reward：沿用真实闭环 reward，综合吞吐变化、P95 延迟变化和错误数惩罚；离线样本使用 Week4 estimated_reward 且低权重。",
        "",
        "## 训练结果",
        "",
        f"- train MSE：{model['train_mse']}",
        f"- residual std：{model['residual_std']}",
        "- checkpoint：`b1_b2/results/week6/offline_rl_policy_v2_checkpoint.json`",
        "",
        "## v2 安全候选",
        "",
        "| rank | trial_id | workload | parameter | new_value | predicted_reward | uncertainty_penalty | conservative_score |",
        "|---:|---|---|---|---:|---:|---:|---:|",
    ]
    if candidates:
        for row in candidates:
            lines.append(
                f"| {row['rank']} | {row['trial_id']} | {row['workload_type']} | {row['parameter_name']} | "
                f"{row['new_value']} | {row['predicted_reward']} | {row['uncertainty_penalty']} | {row['conservative_score']} |"
            )
    else:
        lines.append("| - | - | - | - | - | - | - | - |")
    lines.extend(
        [
            "",
            "## 拒绝与约束",
            "",
            f"- 拒绝候选：{len(rejected)} 条，明细见 `b1_b2/results/week6/offline_rl_policy_v2_rejections.csv`。",
            "- 已有真实 feedback 的 trial 不重复推荐。",
            "- 只允许 allowlist 中 LOW risk、无需审批、可转为 INT、在 safe_min/safe_max 内且 rollback_value 等于 old_value 的候选。",
            "- 本脚本只生成离线策略候选，不执行 ALTER SYSTEM；真实执行仍由 `run_real_closed_loop.py` 限制每轮最多 2 条。",
            "",
            "## 当前限制",
            "",
            "- 真实 feedback 仍只有个位数，v2 只能形成保守候选排序，不能证明策略已收敛。",
            "- 离线 estimated_reward 来自 surrogate，不等同真实收益。",
            "- 噪声地板目前只覆盖少数配置，因此没有噪声记录的候选仍需重复实验确认。",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(args: argparse.Namespace) -> dict[str, Any]:
    samples = build_training_samples(args.real_weight, args.offline_weight)
    model = train_fitted_reward(samples, args.ridge)
    candidates, rejected = generate_policy_candidates(
        model,
        samples,
        args.candidate_limit,
        args.beta,
        args.min_conservative_score,
    )
    save_checkpoint(model, samples, args.beta, args.min_conservative_score)
    save_metrics(model, samples, candidates, rejected)
    write_csv(
        CANDIDATES,
        candidates,
        [
            "rank",
            "trial_id",
            "workload_type",
            "parameter_name",
            "old_value",
            "new_value",
            "safe_min",
            "safe_max",
            "predicted_reward",
            "uncertainty_penalty",
            "conservative_score",
            "selection_reason",
        ],
    )
    write_csv(REJECTIONS, rejected, ["trial_id", "parameter_name", "new_value", "reject_reason"])
    write_report(model, samples, candidates, rejected, args.beta, args.min_conservative_score)
    return {
        "algorithm": model["algorithm"],
        "real_samples": sum(1 for sample in samples if sample.source_type == "real_feedback"),
        "offline_samples": sum(1 for sample in samples if sample.source_type == "offline_prior"),
        "total_samples": len(samples),
        "train_mse": model["train_mse"],
        "residual_std": model["residual_std"],
        "candidates": candidates,
        "rejected": len(rejected),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-limit", type=int, default=6)
    parser.add_argument("--ridge", type=float, default=1.0)
    parser.add_argument("--real-weight", type=float, default=1.0)
    parser.add_argument("--offline-weight", type=float, default=0.15)
    parser.add_argument("--beta", type=float, default=1.25)
    parser.add_argument("--min-conservative-score", type=float, default=-0.04)
    return parser.parse_args()


def main() -> int:
    result = run(parse_args())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
