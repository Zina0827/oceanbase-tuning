#!/usr/bin/env python3
"""Week6 multi-objective Bayesian optimization v1.

This is a dry-run optimizer. It uses Week5 real feedback plus low-weight
Week4 offline estimates to fit small Gaussian-process surrogate models, then
scores remaining planned trials and exports a Pareto candidate set.

No OceanBase parameter is modified by this script.
"""

from __future__ import annotations

import csv
import json
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[3]
WEEK4_RESULTS = ROOT / "results" / "week4"
WEEK5_RESULTS = ROOT / "results" / "week5"
WEEK5_INTERFACES = ROOT / "interfaces" / "week5"
WEEK6_RESULTS = ROOT / "results" / "week6"
WEEK6_DOCS = ROOT / "docs" / "week6"

PARETO_CANDIDATES = WEEK6_RESULTS / "pareto_candidates_v1.csv"
BO_METRICS = WEEK6_RESULTS / "multi_objective_metrics_v1.csv"
BO_REJECTIONS = WEEK6_RESULTS / "bo_rejections_v1.csv"
BO_CHECKPOINT = WEEK6_RESULTS / "multi_objective_bo_checkpoint_v1.json"
BO_REPORT = WEEK6_DOCS / "multi_objective_bo_report_v1.md"

SAFE_AUTO_PARAMETERS = {
    "log_disk_utilization_limit_threshold",
    "log_disk_utilization_threshold",
    "log_disk_throttling_percentage",
}

WORKLOADS = ["OLTP", "OLAP", "MIXED"]
PARAMETERS = sorted(SAFE_AUTO_PARAMETERS)


@dataclass
class TrainingRow:
    source_type: str
    workload_type: str
    parameter_name: str
    old_value: float
    new_value: float
    safe_min: float
    safe_max: float
    sensitivity_score: float
    qps_gain: float
    p95_reduction: float
    reward: float
    resource_cost_proxy: float
    sample_weight: float


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure_dirs() -> None:
    WEEK6_RESULTS.mkdir(parents=True, exist_ok=True)
    WEEK6_DOCS.mkdir(parents=True, exist_ok=True)


def read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(path)
    return pd.read_csv(path, dtype=str).fillna("")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value == "" or pd.isna(value):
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


def canonical_workload(value: str) -> str:
    if value in {"TPC-C", "BenchmarkSQL_TPC-C"}:
        return "OLTP"
    if value in {"TPC-H", "TPC-H-22-lightweight-real"}:
        return "OLAP"
    return value if value in WORKLOADS else "MIXED"


def one_hot(value: str, choices: list[str]) -> list[float]:
    return [1.0 if value == choice else 0.0 for choice in choices]


def feature_vector(row: TrainingRow | dict[str, Any]) -> list[float]:
    workload = str(row.workload_type if isinstance(row, TrainingRow) else row["workload_type"])
    parameter = str(row.parameter_name if isinstance(row, TrainingRow) else row["parameter_name"])
    old_value = float(row.old_value if isinstance(row, TrainingRow) else row["old_value"])
    new_value = float(row.new_value if isinstance(row, TrainingRow) else row["new_value"])
    safe_min = float(row.safe_min if isinstance(row, TrainingRow) else row["safe_min"])
    safe_max = float(row.safe_max if isinstance(row, TrainingRow) else row["safe_max"])
    sensitivity = float(row.sensitivity_score if isinstance(row, TrainingRow) else row["sensitivity_score"])
    span = max(safe_max - safe_min, 1.0)
    return [
        *one_hot(workload, WORKLOADS),
        *one_hot(parameter, PARAMETERS),
        (old_value - safe_min) / span,
        (new_value - safe_min) / span,
        (new_value - old_value) / span,
        abs(new_value - old_value) / span,
        sensitivity,
    ]


def sensitivity_map() -> dict[str, float]:
    path = WEEK5_RESULTS / "b1_parameter_sensitivity_levels_week5.csv"
    if not path.exists():
        return {}
    rows = read_csv(path)
    return {row["parameter_name"]: to_float(row["sensitivity_score"]) for _, row in rows.iterrows()}


def boundary_map() -> dict[str, dict[str, str]]:
    path = WEEK5_INTERFACES / "b1_dynamic_safety_boundary_week5.csv"
    if not path.exists():
        path = WEEK5_INTERFACES / "b1_parameter_safety_boundary.csv"
    rows = read_csv(path)
    return {row["parameter_name"]: row.to_dict() for _, row in rows.iterrows()}


def build_real_training_rows(boundaries: dict[str, dict[str, str]], sensitivities: dict[str, float]) -> list[TrainingRow]:
    rows = read_csv(WEEK5_RESULTS / "b2_online_feedback_buffer.csv")
    result: list[TrainingRow] = []
    for _, row in rows.iterrows():
        if row.get("status") != "success" or row.get("rollback_status") != "success":
            continue
        parameter = row["parameter_name"]
        if parameter not in boundaries:
            continue
        boundary = boundaries[parameter]
        before_t = to_float(row["before_throughput"])
        after_t = to_float(row["after_throughput"])
        before_p95 = to_float(row["before_p95_latency_ms"])
        after_p95 = to_float(row["after_p95_latency_ms"])
        old_value = to_float(row["old_value"])
        new_value = to_float(row["new_value"])
        safe_min = to_float(boundary["safe_min"])
        safe_max = to_float(boundary["safe_max"], safe_min + 1.0)
        span = max(safe_max - safe_min, 1.0)
        result.append(
            TrainingRow(
                source_type="real_feedback",
                workload_type=canonical_workload(row["workload_type"]),
                parameter_name=parameter,
                old_value=old_value,
                new_value=new_value,
                safe_min=safe_min,
                safe_max=safe_max,
                sensitivity_score=sensitivities.get(parameter, 0.5),
                qps_gain=(after_t - before_t) / max(before_t, 1.0),
                p95_reduction=(before_p95 - after_p95) / max(before_p95, 1.0),
                reward=to_float(row["reward"]),
                resource_cost_proxy=abs(new_value - old_value) / span * sensitivities.get(parameter, 0.5),
                sample_weight=1.0,
            )
        )
    return result


def build_offline_training_rows(boundaries: dict[str, dict[str, str]], sensitivities: dict[str, float]) -> list[TrainingRow]:
    path = WEEK4_RESULTS / "b2_tuning_recommendations_real_week4.csv"
    if not path.exists():
        return []
    rows = read_csv(path)
    result: list[TrainingRow] = []
    for _, row in rows.iterrows():
        parameter = row["parameter_name"]
        if parameter not in SAFE_AUTO_PARAMETERS or parameter not in boundaries:
            continue
        boundary = boundaries[parameter]
        old_value = to_float(boundary["current_value"])
        safe_min = to_float(boundary["safe_min"])
        safe_max = to_float(boundary["safe_max"], safe_min + 1.0)
        raw_new_value = to_float(row["recommended_value"], old_value)
        new_value = min(max(raw_new_value, safe_min), safe_max)
        span = max(safe_max - safe_min, 1.0)
        result.append(
            TrainingRow(
                source_type="offline_prior",
                workload_type=canonical_workload(row["workload_type"]),
                parameter_name=parameter,
                old_value=old_value,
                new_value=new_value,
                safe_min=safe_min,
                safe_max=safe_max,
                sensitivity_score=sensitivities.get(parameter, 0.5),
                qps_gain=to_float(row["estimated_throughput_gain"]),
                p95_reduction=to_float(row["estimated_p95_reduction"]),
                reward=to_float(row["estimated_reward"]),
                resource_cost_proxy=abs(new_value - old_value) / span * sensitivities.get(parameter, 0.5),
                sample_weight=0.25,
            )
        )
    return result


def fit_gp(rows: list[TrainingRow], objective: str) -> tuple[StandardScaler, GaussianProcessRegressor]:
    x = np.array([feature_vector(row) for row in rows], dtype=float)
    y = np.array([getattr(row, objective) for row in rows], dtype=float)
    weights = np.array([row.sample_weight for row in rows], dtype=float)
    repeated_x: list[np.ndarray] = []
    repeated_y: list[float] = []
    for features, target, weight in zip(x, y, weights):
        repeats = max(1, int(round(weight * 4)))
        repeated_x.extend([features] * repeats)
        repeated_y.extend([target] * repeats)
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(np.array(repeated_x, dtype=float))
    kernel = ConstantKernel(1.0, (0.01, 10.0)) * Matern(length_scale=1.0, nu=2.5) + WhiteKernel(noise_level=1e-3)
    model = GaussianProcessRegressor(kernel=kernel, alpha=1e-5, normalize_y=True, random_state=42)
    model.fit(x_scaled, np.array(repeated_y, dtype=float))
    return scaler, model


def reject_reason(trial: dict[str, str], boundaries: dict[str, dict[str, str]]) -> str:
    parameter = trial.get("parameter_name", "")
    if parameter not in SAFE_AUTO_PARAMETERS:
        return "not_in_bo_allowlist"
    boundary = boundaries.get(parameter)
    if not boundary:
        return "missing_boundary"
    if boundary.get("auto_execute_allowed") not in {"1", 1}:
        return "auto_execute_not_allowed"
    try:
        value = normalize_int(trial.get("new_value", ""))
    except Exception:
        return "non_integer_candidate"
    safe_min = to_float(trial.get("safe_min") or boundary.get("safe_min"))
    safe_max = to_float(trial.get("safe_max") or boundary.get("safe_max"), safe_min + 1.0)
    if not (safe_min <= value <= safe_max):
        return "outside_safe_boundary"
    if str(trial.get("requires_approval")) not in {"0", "False", "false"}:
        return "requires_approval"
    if trial.get("rollback_value") != boundary.get("rollback_value"):
        return "rollback_value_mismatch"
    return ""


def planned_candidates(boundaries: dict[str, dict[str, str]], sensitivities: dict[str, float]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows = read_csv(WEEK5_RESULTS / "real_parameter_trial_plan.csv")
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for _, row in rows.iterrows():
        if row.get("status") != "planned":
            continue
        trial = row.to_dict()
        reason = reject_reason(trial, boundaries)
        if reason:
            rejected.append(
                {
                    "trial_id": trial["trial_id"],
                    "parameter_name": trial["parameter_name"],
                    "new_value": trial["new_value"],
                    "reject_reason": reason,
                }
            )
            continue
        boundary = boundaries[trial["parameter_name"]]
        accepted.append(
            {
                "trial_id": trial["trial_id"],
                "workload_type": canonical_workload(trial["workload_type"]),
                "parameter_name": trial["parameter_name"],
                "old_value": to_float(boundary["current_value"]),
                "new_value": normalize_int(trial["new_value"]),
                "safe_min": to_float(boundary["safe_min"]),
                "safe_max": to_float(boundary["safe_max"]),
                "sensitivity_score": sensitivities.get(trial["parameter_name"], 0.5),
            }
        )
    return accepted, rejected


def predict_candidates(
    candidates: list[dict[str, Any]],
    models: dict[str, tuple[StandardScaler, GaussianProcessRegressor]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for candidate in candidates:
        features = np.array([feature_vector(candidate)], dtype=float)
        predictions: dict[str, float] = {}
        stds: dict[str, float] = {}
        for objective, (scaler, model) in models.items():
            mu, std = model.predict(scaler.transform(features), return_std=True)
            predictions[objective] = float(mu[0])
            stds[objective] = float(std[0])
        resource_cost = abs(candidate["new_value"] - candidate["old_value"]) / max(candidate["safe_max"] - candidate["safe_min"], 1.0)
        resource_cost *= candidate["sensitivity_score"]
        acquisition = (
            predictions["qps_gain"]
            + predictions["p95_reduction"]
            + predictions["reward"]
            + 0.20 * (stds["qps_gain"] + stds["p95_reduction"] + stds["reward"]) / 3.0
            - 0.15 * resource_cost
        )
        rows.append(
            {
                **candidate,
                "qps_gain_mu": round(predictions["qps_gain"], 6),
                "qps_gain_std": round(stds["qps_gain"], 6),
                "p95_reduction_mu": round(predictions["p95_reduction"], 6),
                "p95_reduction_std": round(stds["p95_reduction"], 6),
                "reward_mu": round(predictions["reward"], 6),
                "reward_std": round(stds["reward"], 6),
                "resource_cost_proxy": round(resource_cost, 6),
                "acquisition_score": round(acquisition, 6),
            }
        )
    return rows


def dominates(left: dict[str, Any], right: dict[str, Any]) -> bool:
    left_values = [
        float(left["qps_gain_mu"]),
        float(left["p95_reduction_mu"]),
        float(left["reward_mu"]),
        -float(left["resource_cost_proxy"]),
    ]
    right_values = [
        float(right["qps_gain_mu"]),
        float(right["p95_reduction_mu"]),
        float(right["reward_mu"]),
        -float(right["resource_cost_proxy"]),
    ]
    return all(l >= r for l, r in zip(left_values, right_values)) and any(l > r for l, r in zip(left_values, right_values))


def pareto_front(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    front: list[dict[str, Any]] = []
    for row in rows:
        if not any(dominates(other, row) for other in rows if other is not row):
            front.append(row)
    front.sort(key=lambda item: (-float(item["acquisition_score"]), str(item["trial_id"])))
    for idx, row in enumerate(front, start=1):
        row["pareto_rank"] = idx
    return front


def write_report(metrics: dict[str, Any], pareto_rows: list[dict[str, Any]], rejected: list[dict[str, Any]]) -> None:
    lines = [
        "# Week6 多目标贝叶斯优化 v1",
        "",
        "## 目标",
        "",
        "基于 Week5 真实 feedback 和 Week4 离线先验，使用 Gaussian Process surrogate 生成 QPS、P95 延迟、reward、资源代价 proxy 下的 Pareto 参数候选集。本脚本默认 dry-run，不执行 `ALTER SYSTEM`。",
        "",
        "## 数据",
        "",
        f"- 真实训练样本：{metrics['real_samples']} 条。",
        f"- 离线先验样本：{metrics['offline_samples']} 条，权重 0.25，仅作为 prior。",
        f"- 候选 planned trial：{metrics['accepted_candidates']} 条通过安全门控。",
        f"- 拒绝候选：{len(rejected)} 条，见 `b1_b2/results/week6/bo_rejections_v1.csv`。",
        "",
        "## 多目标定义",
        "",
        "- maximize `qps_gain_mu`。",
        "- maximize `p95_reduction_mu`。",
        "- maximize `reward_mu`。",
        "- minimize `resource_cost_proxy`，当前用参数变化幅度乘以 B1 sensitivity score 近似，属于估计指标，不是真实资源监控。",
        "",
        "## Pareto Top 候选",
        "",
        "| rank | trial_id | workload | parameter | new_value | qps_gain | p95_reduction | reward | cost_proxy | acquisition |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in pareto_rows[:10]:
        lines.append(
            f"| {row['pareto_rank']} | {row['trial_id']} | {row['workload_type']} | {row['parameter_name']} | "
            f"{row['new_value']} | {row['qps_gain_mu']} | {row['p95_reduction_mu']} | {row['reward_mu']} | "
            f"{row['resource_cost_proxy']} | {row['acquisition_score']} |"
        )
    lines.extend(
        [
            "",
            "## 解释边界",
            "",
            "- 这是小样本 BO v1，用 GP 的不确定性承认当前样本不足，不把预测写成真实结果。",
            "- Pareto 候选只说明下一轮推荐优先级；真实收益必须经过 B4/runner 执行验证。",
            "- 资源利用率当前没有真实监控输入，使用 resource_cost_proxy 作为占位估计，Week6 后续应接入 CPU/IO/memory 指标。",
        ]
    )
    BO_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ensure_dirs()
    boundaries = boundary_map()
    sensitivities = sensitivity_map()
    real_rows = build_real_training_rows(boundaries, sensitivities)
    offline_rows = build_offline_training_rows(boundaries, sensitivities)
    training_rows = offline_rows + real_rows
    if len(training_rows) < 3:
        raise RuntimeError("not enough training rows for BO")
    models = {
        "qps_gain": fit_gp(training_rows, "qps_gain"),
        "p95_reduction": fit_gp(training_rows, "p95_reduction"),
        "reward": fit_gp(training_rows, "reward"),
    }
    accepted, rejected = planned_candidates(boundaries, sensitivities)
    predicted = predict_candidates(accepted, models)
    front = pareto_front(predicted)
    metrics = {
        "trained_at": now(),
        "algorithm": "gaussian_process_multi_objective_bo_v1",
        "real_samples": len(real_rows),
        "offline_samples": len(offline_rows),
        "total_training_samples": len(training_rows),
        "accepted_candidates": len(accepted),
        "pareto_candidates": len(front),
        "objectives": "qps_gain,p95_reduction,reward,resource_cost_proxy",
        "dry_run": True,
    }

    candidate_fields = [
        "pareto_rank",
        "trial_id",
        "workload_type",
        "parameter_name",
        "old_value",
        "new_value",
        "safe_min",
        "safe_max",
        "sensitivity_score",
        "qps_gain_mu",
        "qps_gain_std",
        "p95_reduction_mu",
        "p95_reduction_std",
        "reward_mu",
        "reward_std",
        "resource_cost_proxy",
        "acquisition_score",
    ]
    write_csv(PARETO_CANDIDATES, front, candidate_fields)
    write_csv(BO_REJECTIONS, rejected, ["trial_id", "parameter_name", "new_value", "reject_reason"])
    write_csv(BO_METRICS, [metrics], list(metrics.keys()))
    BO_CHECKPOINT.write_text(
        json.dumps(
            {
                **metrics,
                "feature_count": len(feature_vector(training_rows[0])),
                "safe_auto_parameters": sorted(SAFE_AUTO_PARAMETERS),
                "note": "sklearn GP objects are not serialized; CSV outputs are the checkpoint artifact for this v1.",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    write_report(metrics, front, rejected)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
