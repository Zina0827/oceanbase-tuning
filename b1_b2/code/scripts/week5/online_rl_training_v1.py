#!/usr/bin/env python3
"""Week5 online RL training v1.

The implementation uses a small-sample contextual bandit instead of deep RL.
Offline Week4 estimates are used as low-weight pretraining data, and real
OceanBase feedback is used as high-weight online fine-tuning data.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pymysql


ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / "results" / "week5"
INTERFACES = ROOT / "interfaces" / "week5"
DOCS = ROOT / "docs" / "week5"
WEEK4_RESULTS = ROOT / "results" / "week4"
INTEGRATION_DB = os.getenv("OB_WEEK5_DB", "ob_tuning_week5")

REPLAY_BUFFER = RESULTS / "replay_buffer_online_rl_v1.csv"
CHECKPOINT = RESULTS / "model_checkpoint_online_rl_v1.json"
TRAINING_METRICS = RESULTS / "online_rl_training_metrics_v1.csv"
CANDIDATES = RESULTS / "online_rl_candidates_v1.csv"
REJECTIONS = RESULTS / "online_rl_rejections_v1.csv"
ROUND_REPORT = DOCS / "online_rl_round_report_v1.md"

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
    "current_norm",
    "new_norm",
    "delta_norm",
    "importance_score",
    "before_throughput_norm",
    "before_p95_norm",
    "is_limit_threshold",
    "is_utilization_threshold",
    "is_throttling_percentage",
]

CANDIDATE_FIELDS = [
    "rank",
    "trial_id",
    "workload_type",
    "parameter_name",
    "old_value",
    "new_value",
    "safe_min",
    "safe_max",
    "predicted_reward",
    "selection_reason",
]


@dataclass
class Transition:
    transition_id: str
    source_type: str
    trial_id: str
    workload_type: str
    parameter_name: str
    old_value: float
    new_value: float
    safe_min: float
    safe_max: float
    before_throughput: float
    before_p95_latency_ms: float
    reward: float
    sample_weight: float
    state_json: str
    action_json: str


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(db: str | None = None) -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("OB_HOST", "127.0.0.1"),
        port=int(os.getenv("OB_PORT", "2881")),
        user=os.getenv("OB_USER", "root@test"),
        password=os.getenv("OB_PASSWORD", "123456"),
        database=db,
        autocommit=True,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )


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


def load_feedback_from_db() -> list[dict[str, Any]]:
    try:
        with connect(INTEGRATION_DB) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT *
                FROM ob_tuning_validation_feedback
                WHERE status='success'
                  AND rollback_status='success'
                ORDER BY feedback_id
                """
            )
            return list(cur.fetchall())
    except Exception:
        return read_csv(RESULTS / "b2_online_feedback_buffer.csv")


def load_planned_trials_from_db() -> list[dict[str, Any]]:
    try:
        with connect(INTEGRATION_DB) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT *
                FROM ob_tuning_trial_plan
                WHERE status='planned'
                ORDER BY trial_id
                """
            )
            return list(cur.fetchall())
    except Exception:
        return [row for row in read_csv(RESULTS / "real_parameter_trial_plan.csv") if row.get("status") == "planned"]


def boundaries_by_parameter() -> dict[str, dict[str, str]]:
    return {row["parameter_name"]: row for row in read_csv(INTERFACES / "b1_parameter_safety_boundary.csv")}


def importance_by_parameter() -> dict[str, float]:
    rows = read_csv(WEEK4_RESULTS / "b1_top30_parameter_importance_real_week4.csv")
    return {row["parameter_name"]: to_float(row.get("importance_score")) for row in rows}


def offline_rows() -> list[dict[str, str]]:
    return read_csv(WEEK4_RESULTS / "b2_offline_eval_real_week4.csv")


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
    current_norm = (old_value - safe_min) / span
    new_norm = (new_value - safe_min) / span
    delta_norm = (new_value - old_value) / span
    workload = workload_vector(workload_type)
    return [
        1.0,
        *workload,
        current_norm,
        new_norm,
        delta_norm,
        importance_score,
        min(before_throughput / 3000.0, 5.0),
        min(before_p95_latency_ms / 1000.0, 5.0),
        1.0 if parameter_name == "log_disk_utilization_limit_threshold" else 0.0,
        1.0 if parameter_name == "log_disk_utilization_threshold" else 0.0,
        1.0 if parameter_name == "log_disk_throttling_percentage" else 0.0,
    ]


def transition_state_action(
    workload_type: str,
    parameter_name: str,
    old_value: float,
    new_value: float,
    safe_min: float,
    safe_max: float,
    importance_score: float,
    before_throughput: float,
    before_p95_latency_ms: float,
) -> tuple[str, str]:
    span = max(safe_max - safe_min, 1.0)
    state = {
        "workload_type": workload_type,
        "parameter_name": parameter_name,
        "current_value": old_value,
        "safe_min": safe_min,
        "safe_max": safe_max,
        "importance_score": importance_score,
        "before_throughput": before_throughput,
        "before_p95_latency_ms": before_p95_latency_ms,
    }
    action = {
        "parameter_name": parameter_name,
        "new_value": new_value,
        "delta": new_value - old_value,
        "delta_norm": (new_value - old_value) / span,
    }
    return json.dumps(state, ensure_ascii=False), json.dumps(action, ensure_ascii=False)


def build_replay_buffer(real_feedback: list[dict[str, Any]]) -> list[Transition]:
    boundaries = boundaries_by_parameter()
    importance = importance_by_parameter()
    transitions: list[Transition] = []

    for row in offline_rows():
        parameter = row.get("parameter_name", "")
        boundary = boundaries.get(parameter)
        if parameter not in SAFE_AUTO_PARAMETERS or not boundary:
            continue
        old_value = to_float(boundary.get("current_value"))
        raw_new_value = to_float(row.get("recommended_value"), old_value)
        safe_min = to_float(boundary.get("safe_min"))
        safe_max = to_float(boundary.get("safe_max"), safe_min + 1.0)
        new_value = min(max(raw_new_value, safe_min), safe_max)
        state_json, action_json = transition_state_action(
            row.get("workload_type", ""),
            parameter,
            old_value,
            new_value,
            safe_min,
            safe_max,
            importance.get(parameter, 0.0),
            to_float(row.get("baseline_throughput")),
            to_float(row.get("baseline_p95_latency_ms")),
        )
        transitions.append(
            Transition(
                transition_id=f"offline_{len(transitions) + 1:03d}",
                source_type="offline_pretrain",
                trial_id=row.get("policy_id", ""),
                workload_type=row.get("workload_type", ""),
                parameter_name=parameter,
                old_value=old_value,
                new_value=new_value,
                safe_min=safe_min,
                safe_max=safe_max,
                before_throughput=to_float(row.get("baseline_throughput")),
                before_p95_latency_ms=to_float(row.get("baseline_p95_latency_ms")),
                reward=to_float(row.get("estimated_reward")),
                sample_weight=0.25,
                state_json=state_json,
                action_json=json.dumps(
                    {
                        **json.loads(action_json),
                        "offline_raw_recommended_value": raw_new_value,
                        "clipped_to_safe_boundary": raw_new_value != new_value,
                    },
                    ensure_ascii=False,
                ),
            )
        )

    for row in real_feedback:
        parameter = str(row.get("parameter_name", ""))
        boundary = boundaries.get(parameter)
        if not boundary:
            continue
        old_value = to_float(row.get("old_value"))
        new_value = to_float(row.get("new_value"))
        safe_min = to_float(boundary.get("safe_min"))
        safe_max = to_float(boundary.get("safe_max"), safe_min + 1.0)
        state_json, action_json = transition_state_action(
            str(row.get("workload_type", "")),
            parameter,
            old_value,
            new_value,
            safe_min,
            safe_max,
            importance.get(parameter, 0.0),
            to_float(row.get("before_throughput")),
            to_float(row.get("before_p95_latency_ms")),
        )
        transitions.append(
            Transition(
                transition_id=f"real_{row.get('trial_id')}",
                source_type="real_feedback",
                trial_id=str(row.get("trial_id", "")),
                workload_type=str(row.get("workload_type", "")),
                parameter_name=parameter,
                old_value=old_value,
                new_value=new_value,
                safe_min=safe_min,
                safe_max=safe_max,
                before_throughput=to_float(row.get("before_throughput")),
                before_p95_latency_ms=to_float(row.get("before_p95_latency_ms")),
                reward=to_float(row.get("reward")),
                sample_weight=1.0,
                state_json=state_json,
                action_json=action_json,
            )
        )
    return transitions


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
        for row in range(n):
            if row == col:
                continue
            factor = aug[row][col]
            aug[row] = [aug[row][i] - factor * aug[col][i] for i in range(n + 1)]
    return [aug[i][-1] for i in range(n)]


def train_bandit(transitions: list[Transition], ridge: float = 1.0) -> dict[str, Any]:
    dim = len(FEATURE_NAMES)
    xtx = [[0.0 for _ in range(dim)] for _ in range(dim)]
    xty = [0.0 for _ in range(dim)]
    errors: list[float] = []
    for transition in transitions:
        features = feature_vector(
            transition.workload_type,
            transition.parameter_name,
            transition.old_value,
            transition.new_value,
            transition.safe_min,
            transition.safe_max,
            importance_by_parameter().get(transition.parameter_name, 0.0),
            transition.before_throughput,
            transition.before_p95_latency_ms,
        )
        weight = transition.sample_weight
        for i in range(dim):
            xty[i] += weight * features[i] * transition.reward
            for j in range(dim):
                xtx[i][j] += weight * features[i] * features[j]
    for i in range(dim):
        xtx[i][i] += ridge
    weights = solve_linear_system(xtx, xty)
    for transition in transitions:
        pred = predict_reward(weights, transition)
        errors.append((pred - transition.reward) ** 2)
    mse = sum(errors) / max(len(errors), 1)
    return {
        "algorithm": "weighted_ridge_contextual_bandit",
        "feature_names": FEATURE_NAMES,
        "weights": weights,
        "ridge": ridge,
        "train_samples": len(transitions),
        "mse": round(mse, 8),
        "trained_at": now(),
    }


def predict_with_features(model: dict[str, Any], features: list[float]) -> float:
    return float(sum(w * x for w, x in zip(model["weights"], features)))


def predict_reward(weights: list[float], transition: Transition) -> float:
    features = feature_vector(
        transition.workload_type,
        transition.parameter_name,
        transition.old_value,
        transition.new_value,
        transition.safe_min,
        transition.safe_max,
        importance_by_parameter().get(transition.parameter_name, 0.0),
        transition.before_throughput,
        transition.before_p95_latency_ms,
    )
    return float(sum(w * x for w, x in zip(weights, features)))


def current_parameter_metadata(parameter_names: set[str]) -> dict[str, dict[str, Any]]:
    metadata: dict[str, dict[str, Any]] = {}
    try:
        with connect() as conn, conn.cursor() as cur:
            for parameter in sorted(parameter_names):
                cur.execute(f"SHOW PARAMETERS LIKE '{parameter}'")
                rows = cur.fetchall()
                if rows:
                    metadata[parameter] = rows[0]
    except Exception:
        pass
    return metadata


def safety_check(trial: dict[str, Any], metadata: dict[str, dict[str, Any]]) -> tuple[bool, str, dict[str, Any]]:
    parameter = str(trial.get("parameter_name", ""))
    if parameter not in SAFE_AUTO_PARAMETERS:
        return False, "not_in_allowlist", {}
    if str(trial.get("risk_level")) != "LOW":
        return False, "risk_level_not_low", {}
    if str(trial.get("requires_approval")) not in {"0", "False", "false"}:
        return False, "requires_approval", {}
    meta = metadata.get(parameter)
    if not meta:
        return False, "parameter_not_found_in_live_db", {}
    if str(meta.get("data_type", "")).upper() != "INT":
        return False, f"non_int_live_type:{meta.get('data_type')}", meta
    try:
        new_value = normalize_int(trial.get("new_value"))
        rollback_value = normalize_int(trial.get("rollback_value"))
    except Exception as exc:
        return False, f"invalid_integer_value:{type(exc).__name__}", meta
    safe_min = to_float(trial.get("safe_min"))
    safe_max = to_float(trial.get("safe_max"), safe_min)
    if not (safe_min <= new_value <= safe_max):
        return False, "new_value_outside_safe_range", meta
    current = normalize_int(meta.get("value"))
    if rollback_value != current:
        return False, f"rollback_mismatch:live={current},plan={rollback_value}", meta
    return True, "accepted", meta


def generate_candidates(
    model: dict[str, Any],
    planned_trials: list[dict[str, Any]],
    real_feedback: list[dict[str, Any]],
    limit: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    boundaries = boundaries_by_parameter()
    importance = importance_by_parameter()
    metadata = current_parameter_metadata({str(row.get("parameter_name", "")) for row in planned_trials})
    recent_by_parameter: dict[str, dict[str, Any]] = {}
    for row in real_feedback:
        recent_by_parameter[str(row.get("parameter_name", ""))] = row

    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for trial in planned_trials:
        ok, reason, meta = safety_check(trial, metadata)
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

        parameter = str(trial["parameter_name"])
        boundary = boundaries[parameter]
        recent = recent_by_parameter.get(parameter, {})
        old_value = to_float(meta.get("value"))
        new_value = float(normalize_int(trial["new_value"]))
        safe_min = to_float(trial.get("safe_min") or boundary.get("safe_min"))
        safe_max = to_float(trial.get("safe_max") or boundary.get("safe_max"), safe_min + 1.0)
        before_throughput = to_float(recent.get("before_throughput"), 2600.0)
        before_p95 = to_float(recent.get("before_p95_latency_ms"), 0.8)
        features = feature_vector(
            str(trial["workload_type"]),
            parameter,
            old_value,
            new_value,
            safe_min,
            safe_max,
            importance.get(parameter, 0.0),
            before_throughput,
            before_p95,
        )
        predicted_reward = predict_with_features(model, features)
        accepted.append(
            {
                "rank": 0,
                "trial_id": trial["trial_id"],
                "workload_type": trial["workload_type"],
                "parameter_name": parameter,
                "old_value": old_value,
                "new_value": int(new_value),
                "safe_min": safe_min,
                "safe_max": safe_max,
                "predicted_reward": round(predicted_reward, 6),
                "selection_reason": "contextual_bandit_score_after_safety_gate",
            }
        )

    accepted.sort(key=lambda row: (-float(row["predicted_reward"]), str(row["trial_id"])))
    for rank, row in enumerate(accepted[:limit], start=1):
        row["rank"] = rank
    return accepted[:limit], rejected


def save_replay_buffer(transitions: list[Transition]) -> None:
    write_csv(
        REPLAY_BUFFER,
        [transition.__dict__ for transition in transitions],
        [
            "transition_id",
            "source_type",
            "trial_id",
            "workload_type",
            "parameter_name",
            "old_value",
            "new_value",
            "safe_min",
            "safe_max",
            "before_throughput",
            "before_p95_latency_ms",
            "reward",
            "sample_weight",
            "state_json",
            "action_json",
        ],
    )


def save_training_metrics(model: dict[str, Any], transitions: list[Transition], real_count: int, offline_count: int) -> None:
    write_csv(
        TRAINING_METRICS,
        [
            {
                "trained_at": model["trained_at"],
                "algorithm": model["algorithm"],
                "offline_samples": offline_count,
                "real_samples": real_count,
                "total_samples": len(transitions),
                "ridge": model["ridge"],
                "train_mse": model["mse"],
            }
        ],
        ["trained_at", "algorithm", "offline_samples", "real_samples", "total_samples", "ridge", "train_mse"],
    )
    CHECKPOINT.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")


def load_runner_module():
    path = ROOT / "code" / "scripts" / "week5" / "run_real_closed_loop.py"
    spec = importlib.util.spec_from_file_location("week5_runner", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import runner: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["week5_runner"] = module
    spec.loader.exec_module(module)
    return module


def load_table_loader_module():
    path = ROOT / "code" / "scripts" / "week5" / "load_week5_tables.py"
    spec = importlib.util.spec_from_file_location("week5_loader", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import loader: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["week5_loader"] = module
    spec.loader.exec_module(module)
    return module


def execute_candidates(candidates: list[dict[str, Any]], max_execute: int, seconds: int, repeats: int) -> list[dict[str, Any]]:
    if max_execute > 2:
        raise ValueError("max_execute must be <= 2")
    runner = load_runner_module()
    executed: list[dict[str, Any]] = []
    trials_by_id = {str(row.get("trial_id")): row for row in load_planned_trials_from_db()}
    conn = runner.connect()
    runner.setup_workload(conn)
    try:
        for candidate in candidates[:max_execute]:
            trial_id = str(candidate["trial_id"])
            trial = trials_by_id[trial_id]
            row = runner.execute_trial(conn, trial, seconds, repeats)
            current_meta = runner.get_parameter(conn, row["parameter_name"])
            rollback_verified = str(current_meta.get("value")) == str(row["old_value"])
            row["rollback_verified_value"] = current_meta.get("value")
            row["rollback_verified"] = rollback_verified
            runner.append_feedback(row)
            runner.update_trial_status(trial_id, str(row["status"]))
            executed.append(row)
            if row["rollback_status"] != "success" or not rollback_verified:
                raise RuntimeError(f"rollback verification failed for {trial_id}")
    finally:
        conn.close()
    load_table_loader_module().main()
    return executed


def write_round_report(
    real_count: int,
    offline_count: int,
    model: dict[str, Any],
    candidates: list[dict[str, Any]],
    rejections: list[dict[str, Any]],
    executed: list[dict[str, Any]],
    dry_run: bool,
) -> None:
    lines = [
        "# Week5 在线强化学习训练 v1",
        "",
        "## 数据来源",
        "",
        f"- 真实 feedback：{real_count} 条，来自本机 OceanBase 真实改参闭环。",
        f"- 离线预训练数据：{offline_count} 条，来自 Week4 离线评估结果，作为低权重冷启动样本。",
        "",
        "## 算法",
        "",
        "- 算法：weighted ridge contextual bandit。",
        "- 选择原因：真实样本很少，先用小样本稳定模型；SAC/DDPG 暂不作为主算法，避免深度模型在小样本下过拟合。",
        "- 训练方式：离线样本权重 0.25，真实样本权重 1.0。",
        "",
        "## State / Action / Reward",
        "",
        "- State：workload 类型、参数名、当前值、安全上下界、B1 importance、before throughput、before P95 latency。",
        "- Action：单参数候选值、delta、delta_norm。",
        "- Reward：沿用真实闭环 reward，综合吞吐变化、P95 延迟变化和错误数惩罚。",
        "",
        "## 训练结果",
        "",
        f"- 训练样本总数：{model['train_samples']}",
        f"- 训练 MSE：{model['mse']}",
        f"- checkpoint：`b1_b2/results/week5/model_checkpoint_online_rl_v1.json`",
        "",
        "## 生成的安全候选",
        "",
        "| rank | trial_id | workload | parameter | new_value | predicted_reward |",
        "|---:|---|---|---|---:|---:|",
    ]
    for row in candidates:
        lines.append(
            f"| {row['rank']} | {row['trial_id']} | {row['workload_type']} | "
            f"{row['parameter_name']} | {row['new_value']} | {row['predicted_reward']} |"
        )
    lines.extend(
        [
            "",
            "## 拒绝原因",
            "",
            f"- 被安全门控拒绝的 planned trial：{len(rejections)} 条。",
            "- 拒绝明细见 `b1_b2/results/week5/online_rl_rejections_v1.csv`。",
            "",
            "## 本轮真实执行",
            "",
        ]
    )
    if dry_run:
        lines.append("- 本轮为 dry-run，未执行 ALTER SYSTEM。")
    elif executed:
        lines.extend(
            [
                "| trial_id | parameter | new_value | reward | rollback_status | rollback_verified |",
                "|---|---|---:|---:|---|---|",
            ]
        )
        for row in executed:
            lines.append(
                f"| {row['trial_id']} | {row['parameter_name']} | {row['new_value']} | "
                f"{row['reward']} | {row['rollback_status']} | {row.get('rollback_verified')} |"
            )
    else:
        lines.append("- 本轮没有执行真实 trial。")
    lines.extend(
        [
            "",
            "## 当前限制",
            "",
            "- 本轮 workload 仍是本机轻量读写 workload，不等同于正式 BenchmarkSQL/TPC-H 结论。",
            "- 当前只自动执行 allowlist 中的 INT 参数，并要求 live value 与 rollback value 一致。",
            "- SAC/DDPG 会放到真实样本扩大后再接入，目前 checkpoint 是 contextual bandit。",
        ]
    )
    ROUND_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_online_round(args: argparse.Namespace) -> dict[str, Any]:
    if args.max_execute > 2:
        raise ValueError("--max-execute must be <= 2")
    real_feedback = load_feedback_from_db()
    transitions = build_replay_buffer(real_feedback)
    offline_count = sum(1 for item in transitions if item.source_type == "offline_pretrain")
    real_count = sum(1 for item in transitions if item.source_type == "real_feedback")
    model = train_bandit(transitions)
    planned_trials = load_planned_trials_from_db()
    candidates, rejections = generate_candidates(model, planned_trials, real_feedback, args.candidate_limit)

    save_replay_buffer(transitions)
    save_training_metrics(model, transitions, real_count, offline_count)
    write_csv(
        CANDIDATES,
        candidates,
        CANDIDATE_FIELDS,
    )
    write_csv(REJECTIONS, rejections, ["trial_id", "parameter_name", "new_value", "reject_reason"])

    executed: list[dict[str, Any]] = []
    if args.execute:
        executed = execute_candidates(candidates, args.max_execute, args.seconds, args.repeats)
        real_feedback_after = load_feedback_from_db()
        transitions_after = build_replay_buffer(real_feedback_after)
        model_after = train_bandit(transitions_after)
        candidates_after, rejections_after = generate_candidates(
            model_after,
            load_planned_trials_from_db(),
            real_feedback_after,
            args.candidate_limit,
        )
        save_replay_buffer(transitions_after)
        save_training_metrics(
            model_after,
            transitions_after,
            sum(1 for item in transitions_after if item.source_type == "real_feedback"),
            sum(1 for item in transitions_after if item.source_type == "offline_pretrain"),
        )
        write_csv(CANDIDATES, candidates_after, CANDIDATE_FIELDS)
        write_csv(REJECTIONS, rejections_after, ["trial_id", "parameter_name", "new_value", "reject_reason"])
        model = model_after
        candidates = candidates_after
        rejections = rejections_after
        real_count = sum(1 for item in transitions_after if item.source_type == "real_feedback")
        offline_count = sum(1 for item in transitions_after if item.source_type == "offline_pretrain")

    write_round_report(real_count, offline_count, model, candidates, rejections, executed, not args.execute)
    return {
        "real_feedback": real_count,
        "offline_samples": offline_count,
        "total_samples": model["train_samples"],
        "mse": model["mse"],
        "candidates": candidates,
        "rejections": rejections,
        "executed": executed,
        "dry_run": not args.execute,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate-limit", type=int, default=6)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--max-execute", type=int, default=0)
    parser.add_argument("--seconds", type=int, default=8)
    parser.add_argument("--repeats", type=int, default=2)
    return parser.parse_args()


def main() -> int:
    result = run_online_round(parse_args())
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
