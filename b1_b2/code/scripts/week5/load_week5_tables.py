#!/usr/bin/env python3
"""Load Week5 B1/B2 interface CSV files into OceanBase tables."""

from __future__ import annotations

import csv
import os
from pathlib import Path

import pymysql


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "code" / "sql" / "week5" / "week5_integration_schema.sql"
WEEK5_RESULTS = ROOT / "results" / "week5"
WEEK5_INTERFACES = ROOT / "interfaces" / "week5"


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


def execute_schema(conn: pymysql.connections.Connection) -> None:
    sql_text = "\n".join(
        line for line in SCHEMA.read_text(encoding="utf-8").splitlines()
        if not line.strip().startswith("--")
    )
    statements = []
    for chunk in sql_text.split(";"):
        stmt = chunk.strip()
        if stmt and not stmt.startswith("--"):
            statements.append(stmt)
    with conn.cursor() as cur:
        for stmt in statements:
            cur.execute(stmt)


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def insert_rows(conn: pymysql.connections.Connection, table: str, rows: list[dict[str, str]]) -> int:
    if not rows:
        return 0
    columns = list(rows[0].keys())
    placeholders = ", ".join(["%s"] * len(columns))
    column_sql = ", ".join(f"`{column}`" for column in columns)
    update_sql = ", ".join(f"`{column}`=VALUES(`{column}`)" for column in columns)
    sql = f"INSERT INTO `{table}` ({column_sql}) VALUES ({placeholders}) ON DUPLICATE KEY UPDATE {update_sql}"
    values = [tuple(row.get(column, "") or None for column in columns) for row in rows]
    with conn.cursor() as cur:
        cur.executemany(sql, values)
    return len(rows)


def insert_feedback_rows(conn: pymysql.connections.Connection, rows: list[dict[str, str]]) -> int:
    if not rows:
        return 0
    columns = list(rows[0].keys())
    placeholders = ", ".join(["%s"] * len(columns))
    column_sql = ", ".join(f"`{column}`" for column in columns)
    sql = f"INSERT INTO `ob_tuning_validation_feedback` ({column_sql}) VALUES ({placeholders})"
    inserted = 0
    with conn.cursor() as cur:
        for row in rows:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM ob_tuning_validation_feedback
                WHERE trial_id=%s AND source=%s AND started_at=%s
                """,
                (row.get("trial_id"), row.get("source"), row.get("started_at")),
            )
            if cur.fetchone()[0]:
                cur.execute(
                    "UPDATE ob_tuning_trial_plan SET status=%s WHERE trial_id=%s",
                    (row.get("status") or "validated", row.get("trial_id")),
                )
                continue
            cur.execute(sql, tuple(row.get(column, "") or None for column in columns))
            inserted += 1
            cur.execute(
                "UPDATE ob_tuning_trial_plan SET status=%s WHERE trial_id=%s",
                (row.get("status") or "validated", row.get("trial_id")),
            )
    return inserted


def main() -> None:
    conn = connect()
    try:
        execute_schema(conn)
        conn.select_db("ob_tuning_week5")
        loaded = {
            "ob_tuning_parameter_boundary": insert_rows(
                conn,
                "ob_tuning_parameter_boundary",
                read_rows(WEEK5_INTERFACES / "b1_parameter_safety_boundary.csv"),
            ),
            "ob_tuning_trial_plan": insert_rows(
                conn,
                "ob_tuning_trial_plan",
                read_rows(WEEK5_RESULTS / "real_parameter_trial_plan.csv"),
            ),
            "ob_tuning_validation_feedback": insert_feedback_rows(
                conn,
                read_rows(WEEK5_RESULTS / "b2_online_feedback_buffer.csv"),
            ),
            "ob_tuning_event_outbox": insert_rows(
                conn,
                "ob_tuning_event_outbox",
                read_rows(WEEK5_RESULTS / "message_outbox_seed.csv"),
            ),
        }
    finally:
        conn.close()
    for table, count in loaded.items():
        print(f"{table}: {count}")


if __name__ == "__main__":
    main()
