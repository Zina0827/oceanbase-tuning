#!/usr/bin/env python3
"""Minimal Week5 REST API for cross-group B1/B2/B4 integration.

This server intentionally uses Python stdlib HTTP handling plus PyMySQL so the
project does not need a new web dependency. It is enough for a local integration
demo; a later production version can move to FastAPI.
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import pymysql


DB_NAME = os.environ.get("OB_WEEK5_DB", "ob_tuning_week5")


def connect():
    return pymysql.connect(
        host=os.environ.get("OB_HOST", "127.0.0.1"),
        port=int(os.environ.get("OB_PORT", "2881")),
        user=os.environ.get("OB_USER", "root@test"),
        password=os.environ.get("OB_PASSWORD", ""),
        database=DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


class Handler(BaseHTTPRequestHandler):
    def respond(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        try:
            if parsed.path == "/api/v1/b2/trials":
                status = params.get("status", ["planned"])[0]
                with connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT * FROM ob_tuning_trial_plan WHERE status=%s ORDER BY trial_id LIMIT 100",
                        (status,),
                    )
                    self.respond(200, {"items": cur.fetchall()})
                return
            if parsed.path == "/api/v1/events":
                status = params.get("status", ["pending"])[0]
                with connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        "SELECT * FROM ob_tuning_event_outbox WHERE status=%s ORDER BY created_at LIMIT 100",
                        (status,),
                    )
                    self.respond(200, {"items": cur.fetchall()})
                return
            self.respond(404, {"error": "not_found"})
        except Exception as exc:
            self.respond(500, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/v1/b4/validation-results":
                payload = self.read_json()
                columns = [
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
                values = [payload.get(col) for col in columns]
                placeholders = ",".join(["%s"] * len(columns))
                with connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        f"INSERT INTO ob_tuning_validation_feedback ({','.join(columns)}) VALUES ({placeholders})",
                        values,
                    )
                    cur.execute(
                        "UPDATE ob_tuning_trial_plan SET status=%s WHERE trial_id=%s",
                        (payload.get("status", "validated"), payload.get("trial_id")),
                    )
                self.respond(201, {"ok": True})
                return
            if parsed.path.startswith("/api/v1/events/") and parsed.path.endswith("/ack"):
                event_id = parsed.path.split("/")[-2]
                with connect() as conn, conn.cursor() as cur:
                    cur.execute(
                        "UPDATE ob_tuning_event_outbox SET status='published', published_at=CURRENT_TIMESTAMP WHERE event_id=%s",
                        (event_id,),
                    )
                self.respond(200, {"ok": True, "event_id": event_id})
                return
            self.respond(404, {"error": "not_found"})
        except Exception as exc:
            self.respond(500, {"error": str(exc)})


def main() -> int:
    host = os.environ.get("WEEK5_API_HOST", "127.0.0.1")
    port = int(os.environ.get("WEEK5_API_PORT", "8085"))
    server = HTTPServer((host, port), Handler)
    print(f"Week5 integration API listening on http://{host}:{port}")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
