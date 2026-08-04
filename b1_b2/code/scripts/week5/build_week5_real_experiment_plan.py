#!/usr/bin/env python3
"""Build Week5 real-trial plans and engineering interfaces for B1/B2.

This script does not modify OceanBase parameters. It prepares auditable inputs
for a later real experiment window:

- B1 parameter safety boundaries.
- B2 safe action space with action masks.
- A small real parameter trial plan for OLTP/OLAP/Mixed workloads.
- Feedback buffer and outbox templates for B4/A-group integration.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[3]
WEEK4_RESULTS = ROOT / "results" / "week4"
WEEK2_RESULTS = ROOT / "results" / "week2"
WEEK5_RESULTS = ROOT / "results" / "week5"
WEEK5_INTERFACES = ROOT / "interfaces" / "week5"
WEEK5_DOCS = ROOT / "docs" / "week5"

AUTO_TRIAL_LIMIT = 5
WORKLOADS = [
    ("OLTP", "BenchmarkSQL_TPC-C"),
    ("OLAP", "TPC-H-22-lightweight-real"),
    ("MIXED", "TPC-C+TPC-H"),
]

EXCLUDED_AUTO_PATTERNS = [
    "encryption",
    "compression",
    "retention",
    "archive",
    "standby",
    "data_dictionary",
]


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


def fmt(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return str(round(value, 6)).rstrip("0").rstrip(".")


def current_values() -> dict[str, str]:
    candidates = read_csv(WEEK2_RESULTS / "param_candidates_real.csv")
    return {
        row["parameter_name"]: row.get("current_value", "")
        for _, row in candidates.iterrows()
    }


def is_extra_safe(row: pd.Series) -> bool:
    name = row["parameter_name"].lower()
    if any(pattern in name for pattern in EXCLUDED_AUTO_PATTERNS):
        return False
    return row["risk_level"] == "LOW" and row["can_modify"] == "YES" and row["action_type"] == "numeric"


def safe_bounds(row: pd.Series, current_value: str) -> tuple[str, str, str, str]:
    min_value = to_float(row["min_value"])
    max_value = to_float(row["max_value"], min_value + 1.0)
    step = to_float(row["step"], max((max_value - min_value) / 4.0, 1.0))
    current = to_float(current_value, min_value + 0.5 * (max_value - min_value))

    span = max_value - min_value
    if span <= 0:
        span = max(abs(current) * 0.2, step, 1.0)
        min_value = current - span
        max_value = current + span

    safe_min = max(min_value, current - 0.20 * span)
    safe_max = min(max_value, current + 0.20 * span)
    if safe_max <= safe_min:
        safe_min = min_value
        safe_max = max_value
    return fmt(safe_min), fmt(safe_max), fmt(step), fmt(current)


def build_safety_boundary(action_space: pd.DataFrame) -> pd.DataFrame:
    values = current_values()
    rows: list[dict[str, Any]] = []
    for _, row in action_space.iterrows():
        current = values.get(row["parameter_name"], row.get("current_value", ""))
        safe_min, safe_max, step, rollback = safe_bounds(row, current)
        extra_safe = is_extra_safe(row)
        rows.append(
            {
                "experiment_id": "real_week5_safe_loop",
                "parameter_name": row["parameter_name"],
                "category": row["category"],
                "action_type": row["action_type"],
                "current_value": current,
                "hard_min": row["min_value"],
                "hard_max": row["max_value"],
                "safe_min": safe_min,
                "safe_max": safe_max,
                "step": step,
                "enum_values": row["enum_values"],
                "risk_level": row["risk_level"],
                "can_modify": row["can_modify"],
                "auto_execute_allowed": int(extra_safe),
                "requires_approval": int(not extra_safe),
                "rollback_value": rollback,
                "constraint_reason": "numeric_low_risk_small_window"
                if extra_safe
                else "manual_review_or_non_numeric_or_guarded_parameter",
            }
        )
    return pd.DataFrame(rows)


def build_trial_plan(boundary: pd.DataFrame) -> pd.DataFrame:
    safe = boundary[boundary["auto_execute_allowed"].astype(int) == 1].copy()
    safe["rank_key"] = range(1, len(safe) + 1)
    selected = safe.head(AUTO_TRIAL_LIMIT)
    rows: list[dict[str, Any]] = []
    trial_id = 1
    for _, param in selected.iterrows():
        safe_min = to_float(param["safe_min"])
        safe_max = to_float(param["safe_max"], safe_min)
        current = to_float(param["current_value"], safe_min + (safe_max - safe_min) / 2)
        candidates = [
            max(safe_min, current - 0.5 * to_float(param["step"], 1.0)),
            min(safe_max, current + 0.5 * to_float(param["step"], 1.0)),
        ]
        for workload_type, workload_name in WORKLOADS:
            for candidate_idx, candidate in enumerate(candidates, start=1):
                rows.append(
                    {
                        "trial_id": f"trial_{trial_id:03d}",
                        "experiment_id": "real_week5_safe_loop",
                        "round_id": 1,
                        "workload_type": workload_type,
                        "workload_name": workload_name,
                        "parameter_name": param["parameter_name"],
                        "old_value": param["current_value"],
                        "new_value": fmt(candidate),
                        "safe_min": param["safe_min"],
                        "safe_max": param["safe_max"],
                        "step": param["step"],
                        "risk_level": param["risk_level"],
                        "requires_approval": param["requires_approval"],
                        "rollback_value": param["rollback_value"],
                        "status": "planned",
                        "execution_owner": "B4",
                        "notes": "Run before workload, apply one parameter, run after workload, rollback, then write validation result.",
                    }
                )
                trial_id += 1
    return pd.DataFrame(rows)


def empty_feedback_buffer() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "trial_id",
            "experiment_id",
            "round_id",
            "workload_type",
            "parameter_name",
            "old_value",
            "new_value",
            "before_throughput",
            "after_throughput",
            "before_avg_latency_ms",
            "after_avg_latency_ms",
            "before_p95_latency_ms",
            "after_p95_latency_ms",
            "before_p99_latency_ms",
            "after_p99_latency_ms",
            "before_error_count",
            "after_error_count",
            "reward",
            "status",
            "rollback_status",
            "started_at",
            "ended_at",
            "source",
        ]
    )


def seed_outbox(trial_plan: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for _, row in trial_plan.head(10).iterrows():
        rows.append(
            {
                "event_id": f"evt_{row['trial_id']}",
                "event_type": "B2_TRIAL_PLANNED",
                "aggregate_id": row["trial_id"],
                "target_module": "B4",
                "payload_json": json.dumps(row.to_dict(), ensure_ascii=False),
                "status": "pending",
                "created_at": "",
                "published_at": "",
            }
        )
    return pd.DataFrame(rows)


def write_contract(boundary: pd.DataFrame, trial_plan: pd.DataFrame) -> None:
    contract = {
        "database_tables": [
            "ob_tuning_parameter_boundary",
            "ob_tuning_trial_plan",
            "ob_tuning_validation_feedback",
            "ob_tuning_event_outbox",
        ],
        "rest_api": {
            "GET /api/v1/b2/trials?status=planned": "B4 pulls planned trials.",
            "POST /api/v1/b4/validation-results": "B4 posts validation feedback.",
            "GET /api/v1/events?status=pending": "Consumers poll pending outbox events.",
            "POST /api/v1/events/{event_id}/ack": "Consumer acknowledges event delivery.",
        },
        "message_queue": {
            "week5_implementation": "Outbox table polling.",
            "future_target": "Kafka/RabbitMQ topic b2.trial.planned and b4.validation.completed.",
        },
        "counts": {
            "boundary_rows": int(len(boundary)),
            "trial_rows": int(len(trial_plan)),
        },
    }
    (WEEK5_INTERFACES / "cross_group_contract_week5.json").write_text(
        json.dumps(contract, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_doc(boundary: pd.DataFrame, trial_plan: pd.DataFrame) -> None:
    lines = [
        "# Week5 真实数据实验与工程化跨组传参方案",
        "",
        "## 目标",
        "",
        "本周从 Week4 离线推荐升级为真实参数实验闭环。B1/B2 不直接追求大规模自动调参，而是先构建小规模、可回滚、可审计的真实 trial 数据。",
        "",
        "## 真实数据怎么产生",
        "",
        "每一条 trial 只修改一个低风险 numeric 参数，流程为：before workload -> apply parameter -> after workload -> rollback -> 写入验证反馈。",
        "",
        f"- 安全边界参数数：{len(boundary)}",
        f"- 计划真实 trial 数：{len(trial_plan)}",
        f"- 自动执行候选数：{int(boundary['auto_execute_allowed'].sum())}",
        "",
        "## 工程化传参方式",
        "",
        "采用三层接口：",
        "",
        "1. 数据库表：OceanBase 表作为跨组事实数据源。",
        "2. REST API：各组通过 HTTP 读取 trial、提交反馈。",
        "3. 消息队列：Week5 先用 outbox 表轮询模拟，后续可替换为 Kafka/RabbitMQ。",
        "",
        "## B2 给 B4",
        "",
        "- `b1_b2/interfaces/week5/b2_safe_action_space.csv`",
        "- `b1_b2/results/week5/real_parameter_trial_plan.csv`",
        "",
        "## B4 回传 B2",
        "",
        "- `b1_b2/results/week5/b2_online_feedback_buffer.csv`",
        "- 或写入表 `ob_tuning_validation_feedback`",
        "",
        "## 安全边界",
        "",
        "只有 `risk_level=LOW`、`can_modify=YES`、`action_type=numeric` 且不命中加密、压缩、归档、保留期等保护关键词的参数进入自动 trial。其他参数全部要求人工审批。",
    ]
    (WEEK5_DOCS / "real_data_experiment_and_engineering_integration.md").write_text(
        "\n".join(lines) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    ensure_dirs()
    action_space = read_csv(WEEK4_RESULTS / "b2_action_space_real_week4.csv")
    boundary = build_safety_boundary(action_space)
    trial_plan = build_trial_plan(boundary)

    boundary.to_csv(WEEK5_INTERFACES / "b1_parameter_safety_boundary.csv", index=False)
    boundary.to_csv(WEEK5_INTERFACES / "b2_safe_action_space.csv", index=False)
    trial_plan.to_csv(WEEK5_RESULTS / "real_parameter_trial_plan.csv", index=False)
    empty_feedback_buffer().to_csv(WEEK5_RESULTS / "b2_online_feedback_buffer.csv", index=False)
    seed_outbox(trial_plan).to_csv(WEEK5_RESULTS / "message_outbox_seed.csv", index=False, quoting=csv.QUOTE_MINIMAL)
    write_contract(boundary, trial_plan)
    write_doc(boundary, trial_plan)

    print(json.dumps({
        "boundary_rows": len(boundary),
        "trial_rows": len(trial_plan),
        "auto_candidates": int(boundary["auto_execute_allowed"].sum()),
        "interfaces_dir": str(WEEK5_INTERFACES),
        "results_dir": str(WEEK5_RESULTS),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
