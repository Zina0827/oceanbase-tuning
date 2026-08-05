#!/usr/bin/env python3
"""Run a conservative batch closed-loop experiment on OceanBase.

This is the Week5 bridge between local proof-of-chain and larger real trials.
It can pull planned trials from CSV or the integration database, execute only
validated integer parameters, rollback after every trial, and append feedback
for B2/B4 consumption.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import statistics
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pymysql


ROOT = Path(__file__).resolve().parents[3]
TRIAL_PLAN = ROOT / "results" / "week5" / "real_parameter_trial_plan.csv"
FEEDBACK = ROOT / "results" / "week5" / "b2_online_feedback_buffer.csv"
INTEGRATION_DB = os.getenv("OB_WEEK5_DB", "ob_tuning_week5")
WORKLOAD_DB = os.getenv("OB_WORKLOAD_DB", "obdemo")

SAFE_AUTO_PARAMETERS = {
    "log_disk_utilization_limit_threshold",
    "log_disk_utilization_threshold",
    "log_disk_throttling_percentage",
}

IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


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


def validate_identifier(name: str) -> None:
    if not IDENTIFIER_RE.match(name):
        raise ValueError(f"unsafe parameter identifier: {name}")


def normalize_int(value: str) -> str:
    number = float(value)
    rounded = round(number)
    if abs(number - rounded) <= 0.5:
        return str(int(rounded))
    raise ValueError(f"unsafe non-integer value: {value}")


def load_csv_trials(limit: int, trial_id: str | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with TRIAL_PLAN.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if trial_id and row.get("trial_id") != trial_id:
                continue
            if row.get("status") == "planned":
                rows.append(row)
            if len(rows) >= limit:
                break
    return rows


def load_db_trials(limit: int, trial_id: str | None = None) -> list[dict[str, Any]]:
    with connect(INTEGRATION_DB) as conn, conn.cursor() as cur:
        extra_filter = "AND trial_id=%s" if trial_id else ""
        params: tuple[Any, ...] = (trial_id, limit) if trial_id else (limit,)
        cur.execute(
            f"""
            SELECT *
            FROM ob_tuning_trial_plan
            WHERE status='planned'
              AND risk_level='LOW'
              AND requires_approval=0
              {extra_filter}
            ORDER BY trial_id
            LIMIT %s
            """,
            params,
        )
        return list(cur.fetchall())


def setup_workload(conn: pymysql.connections.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(f"CREATE DATABASE IF NOT EXISTS `{WORKLOAD_DB}`")
        cur.execute(f"USE `{WORKLOAD_DB}`")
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
            [(i, f"k{i % 251}", i, "x" * 64) for i in range(1, 10001)],
        )


def run_workload(conn: pymysql.connections.Connection, seconds: int) -> dict[str, float | int]:
    latencies: list[float] = []
    errors = 0
    ops = 0
    end_at = time.perf_counter() + seconds
    with conn.cursor() as cur:
        cur.execute(f"USE `{WORKLOAD_DB}`")
        while time.perf_counter() < end_at:
            start = time.perf_counter()
            try:
                key = ops % 251
                cur.execute(
                    "SELECT COUNT(*), SUM(v) FROM b1_b2_real_trial_kv WHERE k=%s",
                    (f"k{key}",),
                )
                cur.fetchone()
                if ops % 8 == 0:
                    cur.execute(
                        "UPDATE b1_b2_real_trial_kv SET v=v+1 WHERE id=%s",
                        ((ops % 10000) + 1,),
                    )
                if ops % 31 == 0:
                    cur.execute(
                        "SELECT id, v FROM b1_b2_real_trial_kv WHERE id BETWEEN %s AND %s ORDER BY id",
                        ((ops % 9000) + 1, (ops % 9000) + 50),
                    )
                    cur.fetchall()
            except Exception:
                errors += 1
            finally:
                ops += 1
                latencies.append((time.perf_counter() - start) * 1000.0)
    if not latencies:
        latencies = [0.0]
    latencies.sort()
    return {
        "throughput": round(ops / max(seconds, 1), 4),
        "avg_latency_ms": round(statistics.fmean(latencies), 4),
        "p95_latency_ms": round(latencies[max(int(len(latencies) * 0.95) - 1, 0)], 4),
        "p99_latency_ms": round(latencies[max(int(len(latencies) * 0.99) - 1, 0)], 4),
        "error_count": errors,
    }


def average_metrics(samples: list[dict[str, float | int]]) -> dict[str, float | int]:
    if not samples:
        return {
            "throughput": 0,
            "avg_latency_ms": 0,
            "p95_latency_ms": 0,
            "p99_latency_ms": 0,
            "error_count": 1,
        }
    return {
        "throughput": round(statistics.fmean(float(s["throughput"]) for s in samples), 4),
        "avg_latency_ms": round(statistics.fmean(float(s["avg_latency_ms"]) for s in samples), 4),
        "p95_latency_ms": round(statistics.fmean(float(s["p95_latency_ms"]) for s in samples), 4),
        "p99_latency_ms": round(statistics.fmean(float(s["p99_latency_ms"]) for s in samples), 4),
        "error_count": int(sum(int(s["error_count"]) for s in samples)),
    }


def get_parameter(conn: pymysql.connections.Connection, name: str) -> dict[str, Any]:
    validate_identifier(name)
    with conn.cursor() as cur:
        cur.execute(f"SHOW PARAMETERS LIKE '{name}'")
        rows = cur.fetchall()
    if not rows:
        raise ValueError(f"parameter not found: {name}")
    return rows[0]


def set_parameter(conn: pymysql.connections.Connection, name: str, value: str) -> None:
    validate_identifier(name)
    with conn.cursor() as cur:
        cur.execute(f"ALTER SYSTEM SET {name} = '{value}'")


def compute_reward(before: dict[str, float | int], after: dict[str, float | int]) -> float:
    throughput_gain = (float(after["throughput"]) - float(before["throughput"])) / max(float(before["throughput"]), 1.0)
    latency_penalty = (float(after["p95_latency_ms"]) - float(before["p95_latency_ms"])) / max(float(before["p95_latency_ms"]), 1.0)
    error_penalty = float(after["error_count"]) - float(before["error_count"])
    return round(throughput_gain - 0.5 * latency_penalty - 0.1 * error_penalty, 6)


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
        "rollback_verified",
        "rollback_verified_value",
        "started_at",
        "ended_at",
        "source",
    ]
    with FEEDBACK.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists or FEEDBACK.stat().st_size == 0:
            writer.writeheader()
        writer.writerow({key: row.get(key, "") for key in fieldnames})


def update_trial_status(trial_id: str, status: str) -> None:
    try:
        with connect(INTEGRATION_DB) as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE ob_tuning_trial_plan SET status=%s WHERE trial_id=%s",
                (status, trial_id),
            )
    except Exception:
        pass


def execute_trial(conn: pymysql.connections.Connection, trial: dict[str, Any], seconds: int, repeats: int) -> dict[str, Any]:
    parameter = str(trial["parameter_name"])
    if parameter not in SAFE_AUTO_PARAMETERS:
        raise RuntimeError(f"parameter is not in local auto allowlist: {parameter}")
    if str(trial.get("risk_level")) != "LOW" or str(trial.get("requires_approval")) not in {"0", "False", "false"}:
        raise RuntimeError(f"refuse unsafe trial: {trial['trial_id']}")

    metadata = get_parameter(conn, parameter)
    if str(metadata.get("data_type", "")).upper() != "INT":
        raise RuntimeError(f"only INT parameters are auto-executed locally: {parameter}")

    started_at = now()
    new_value = normalize_int(str(trial["new_value"]))
    rollback_value = normalize_int(str(trial["rollback_value"]))
    old_value = str(metadata["value"])
    before_samples: list[dict[str, float | int]] = []
    after_samples: list[dict[str, float | int]] = []
    rollback_status = "not_started"
    status = "failed"

    try:
        for _ in range(repeats):
            before_samples.append(run_workload(conn, seconds))
        set_parameter(conn, parameter, new_value)
        for _ in range(repeats):
            after_samples.append(run_workload(conn, seconds))
        status = "success"
    finally:
        try:
            set_parameter(conn, parameter, old_value or rollback_value)
            rollback_status = "success"
        except Exception as exc:
            rollback_status = f"failed:{type(exc).__name__}"
    verified = get_parameter(conn, parameter)
    rollback_verified_value = str(verified.get("value", ""))
    rollback_verified = rollback_status == "success" and rollback_verified_value == old_value

    before = average_metrics(before_samples)
    after = average_metrics(after_samples)
    return {
        "trial_id": trial["trial_id"],
        "experiment_id": trial["experiment_id"],
        "round_id": trial["round_id"],
        "workload_type": trial["workload_type"],
        "parameter_name": parameter,
        "old_value": old_value,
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
        "reward": compute_reward(before, after),
        "status": status,
        "rollback_status": rollback_status,
        "rollback_verified": rollback_verified,
        "rollback_verified_value": rollback_verified_value,
        "started_at": started_at,
        "ended_at": now(),
        "source": "local_oceanbase_closed_loop_v1",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["csv", "db"], default="db")
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--trial-id")
    parser.add_argument("--seconds", type=int, default=10)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    trials = load_db_trials(args.limit, args.trial_id) if args.source == "db" else load_csv_trials(args.limit, args.trial_id)
    print(f"loaded_trials={len(trials)} source={args.source} dry_run={args.dry_run}")
    if args.dry_run:
        for trial in trials:
            print(
                f"{trial['trial_id']} {trial['parameter_name']} "
                f"{trial['old_value']}->{trial['new_value']} status={trial.get('status')}"
            )
        return 0

    conn = connect()
    setup_workload(conn)
    try:
        for trial in trials:
            trial_id = str(trial["trial_id"])
            try:
                row = execute_trial(conn, trial, args.seconds, args.repeats)
                append_feedback(row)
                update_trial_status(trial_id, str(row["status"]))
                if row["rollback_status"] != "success" or not row["rollback_verified"]:
                    raise RuntimeError(f"rollback verification failed for {trial_id}")
                print(f"{trial_id} status={row['status']} reward={row['reward']} rollback={row['rollback_status']}")
            except Exception as exc:
                update_trial_status(trial_id, f"skipped:{type(exc).__name__}")
                print(f"{trial_id} skipped {type(exc).__name__}: {exc}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
