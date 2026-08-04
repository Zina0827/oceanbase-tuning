#!/usr/bin/env python3
"""Run one local OceanBase real parameter trial.

The runner is intentionally conservative:
- it only executes trials marked as low-risk and approval-free;
- it validates the selected parameter against SHOW PARAMETERS;
- it records before/after workload metrics and always attempts rollback.
"""

from __future__ import annotations

import argparse
import csv
import os
import statistics
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pymysql


ROOT = Path(__file__).resolve().parents[3]
TRIAL_PLAN = ROOT / "results" / "week5" / "real_parameter_trial_plan.csv"
FEEDBACK = ROOT / "results" / "week5" / "b2_online_feedback_buffer.csv"


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load_trial(trial_id: str) -> dict[str, str]:
    with TRIAL_PLAN.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["trial_id"] == trial_id:
                return row
    raise ValueError(f"trial_id not found: {trial_id}")


def connect(db: str | None = None) -> pymysql.connections.Connection:
    return pymysql.connect(
        host=os.getenv("OB_HOST", "127.0.0.1"),
        port=int(os.getenv("OB_PORT", "2881")),
        user=os.getenv("OB_USER", "root@test"),
        password=os.getenv("OB_PASSWORD", "123456"),
        database=db,
        autocommit=True,
        charset="utf8mb4",
    )


def scalar(conn: pymysql.connections.Connection, sql: str, args: tuple[Any, ...] = ()) -> Any:
    with conn.cursor() as cur:
        cur.execute(sql, args)
        row = cur.fetchone()
        return row[0] if row else None


def setup_workload(conn: pymysql.connections.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute("CREATE DATABASE IF NOT EXISTS obdemo")
        cur.execute("USE obdemo")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS b1_b2_real_trial_kv (
              id BIGINT PRIMARY KEY,
              k VARCHAR(64),
              v BIGINT,
              pad VARCHAR(128),
              KEY idx_k(k)
            )
            """
        )
        cur.executemany(
            "INSERT IGNORE INTO b1_b2_real_trial_kv(id, k, v, pad) VALUES(%s, %s, %s, %s)",
            [(i, f"k{i % 97}", i, "x" * 32) for i in range(1, 3001)],
        )


def run_workload(conn: pymysql.connections.Connection, seconds: int) -> dict[str, float | int]:
    latencies: list[float] = []
    errors = 0
    ops = 0
    end_at = time.perf_counter() + seconds
    with conn.cursor() as cur:
        while time.perf_counter() < end_at:
            start = time.perf_counter()
            try:
                key = ops % 97
                cur.execute(
                    "SELECT COUNT(*), SUM(v) FROM b1_b2_real_trial_kv WHERE k=%s",
                    (f"k{key}",),
                )
                cur.fetchone()
                if ops % 10 == 0:
                    cur.execute(
                        "UPDATE b1_b2_real_trial_kv SET v=v+1 WHERE id=%s",
                        ((ops % 3000) + 1,),
                    )
            except Exception:
                errors += 1
            finally:
                ops += 1
                latencies.append((time.perf_counter() - start) * 1000.0)
    latencies.sort()
    elapsed = max(seconds, 1)
    return {
        "throughput": round(ops / elapsed, 4),
        "avg_latency_ms": round(statistics.fmean(latencies), 4),
        "p95_latency_ms": round(latencies[int(len(latencies) * 0.95) - 1], 4),
        "p99_latency_ms": round(latencies[int(len(latencies) * 0.99) - 1], 4),
        "error_count": errors,
    }


def normalize_numeric(value: str) -> str:
    number = float(value)
    if abs(number - round(number)) <= 0.5:
        return str(int(round(number)))
    raise ValueError(f"non-integer numeric candidate is unsafe for this local runner: {value}")


def get_parameter_value(conn: pymysql.connections.Connection, name: str) -> str:
    with conn.cursor() as cur:
        cur.execute(f"SHOW PARAMETERS LIKE '{name}'")
        rows = cur.fetchall()
    if not rows:
        raise ValueError(f"parameter not found: {name}")
    columns = [desc[0] for desc in cur.description]
    value_idx = columns.index("value")
    return str(rows[0][value_idx])


def set_parameter(conn: pymysql.connections.Connection, name: str, value: str) -> None:
    with conn.cursor() as cur:
        cur.execute(f"ALTER SYSTEM SET {name} = '{value}'")


def append_feedback(row: dict[str, Any]) -> None:
    FEEDBACK.parent.mkdir(parents=True, exist_ok=True)
    exists = FEEDBACK.exists()
    fieldnames = [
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
    with FEEDBACK.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists or FEEDBACK.stat().st_size == 0:
            writer.writeheader()
        writer.writerow({key: row.get(key, "") for key in fieldnames})


def reward(before: dict[str, float | int], after: dict[str, float | int]) -> float:
    throughput_gain = (float(after["throughput"]) - float(before["throughput"])) / max(float(before["throughput"]), 1.0)
    latency_penalty = (float(after["p95_latency_ms"]) - float(before["p95_latency_ms"])) / max(float(before["p95_latency_ms"]), 1.0)
    error_penalty = float(after["error_count"]) - float(before["error_count"])
    return round(throughput_gain - 0.5 * latency_penalty - 0.1 * error_penalty, 6)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial-id", default="trial_001")
    parser.add_argument("--seconds", type=int, default=20)
    args = parser.parse_args()

    trial = load_trial(args.trial_id)
    if trial["risk_level"] != "LOW" or trial["requires_approval"] != "0":
        raise RuntimeError(f"refuse unsafe trial: {args.trial_id}")
    if trial["parameter_name"] != "log_disk_utilization_limit_threshold":
        raise RuntimeError("this local runner currently only executes the validated log disk threshold trial")

    started_at = now()
    status = "failed"
    rollback_status = "not_started"
    before = after = {
        "throughput": 0,
        "avg_latency_ms": 0,
        "p95_latency_ms": 0,
        "p99_latency_ms": 0,
        "error_count": 1,
    }

    conn = connect()
    setup_workload(conn)
    parameter = trial["parameter_name"]
    new_value = normalize_numeric(trial["new_value"])
    rollback_value = normalize_numeric(trial["rollback_value"])
    actual_old_value = get_parameter_value(conn, parameter)

    try:
        before = run_workload(conn, args.seconds)
        set_parameter(conn, parameter, new_value)
        after = run_workload(conn, args.seconds)
        status = "success"
    finally:
        try:
            set_parameter(conn, parameter, rollback_value)
            rollback_status = "success"
        except Exception as exc:
            rollback_status = f"failed:{type(exc).__name__}"
        conn.close()

    append_feedback(
        {
            "trial_id": trial["trial_id"],
            "experiment_id": trial["experiment_id"],
            "round_id": trial["round_id"],
            "workload_type": trial["workload_type"],
            "parameter_name": parameter,
            "old_value": actual_old_value,
            "new_value": new_value,
            "before_throughput": before["throughput"],
            "after_throughput": after["throughput"],
            "before_avg_latency_ms": before["avg_latency_ms"],
            "after_avg_latency_ms": after["avg_latency_ms"],
            "before_p95_latency_ms": before["p95_latency_ms"],
            "after_p95_latency_ms": after["p95_latency_ms"],
            "before_p99_latency_ms": before["p99_latency_ms"],
            "after_p99_latency_ms": after["p99_latency_ms"],
            "before_error_count": before["error_count"],
            "after_error_count": after["error_count"],
            "reward": reward(before, after),
            "status": status,
            "rollback_status": rollback_status,
            "started_at": started_at,
            "ended_at": now(),
            "source": "local_oceanbase_real_trial",
        }
    )
    print(f"trial={trial['trial_id']} status={status} rollback={rollback_status}")
    print(f"before={before}")
    print(f"after={after}")
    print(f"feedback={FEEDBACK}")


if __name__ == "__main__":
    main()
