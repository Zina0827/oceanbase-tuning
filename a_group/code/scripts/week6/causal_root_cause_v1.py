#!/usr/bin/env python3
"""Week6 causal graph based root-cause reasoning v1."""

from __future__ import annotations

import argparse
import csv
import json
from collections import deque
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[4]
A_GROUP = REPO_ROOT / "a_group"
RESULTS = A_GROUP / "results" / "week6"
INTERFACES = A_GROUP / "interfaces" / "week6"

SCORE_CSV = RESULTS / "a2_anomaly_scores_scenario_suite.csv"
FEATURE_CSV = RESULTS / "a1_features_anomaly_scenario_suite.csv"
PATHS_CSV = RESULTS / "a3_causal_root_cause_paths_v1.csv"
EVENT_JSON = INTERFACES / "anomaly_event_realistic_scenario_week6.json"

CAUSAL_GRAPH: dict[str, list[str]] = {
    "cpu_usage": ["thread_queue_len", "tenant_cpu_wait_ms", "latency_ms"],
    "thread_queue_len": ["ob_active_session_num", "latency_ms"],
    "tenant_cpu_wait_ms": ["latency_ms"],
    "io_wait": ["clog_sync_latency_ms", "latency_ms"],
    "clog_sync_latency_ms": ["latency_ms"],
    "memory_usage": ["ob_active_session_num", "latency_ms"],
    "network_rtt_ms": ["latency_ms", "qps"],
    "ob_plan_cache_hit_rate": ["cpu_usage", "latency_ms"],
    "ob_active_session_num": ["thread_queue_len", "latency_ms"],
    "disk_usage": ["io_wait", "clog_sync_latency_ms"],
    "qps": ["latency_ms"],
}

METRIC_SCOPE = {
    "cpu_usage": "cpu_scheduling",
    "io_wait": "disk_io",
    "latency_ms": "sql_execution",
    "memory_usage": "memory",
    "network_rtt_ms": "network",
    "ob_active_session_num": "concurrency",
    "ob_plan_cache_hit_rate": "sql_plan_cache",
    "qps": "throughput",
    "disk_usage": "disk_capacity",
    "clog_sync_latency_ms": "commit_log",
    "thread_queue_len": "thread_scheduling",
    "tenant_cpu_wait_ms": "tenant_cpu_quota",
}

ACTION_HINT = {
    "cpu_usage": "检查 CPU 配额、线程池排队和高消耗 SQL。",
    "io_wait": "检查日志盘与数据盘 IO wait，避免扩大写入压力。",
    "memory_usage": "检查租户内存水位、缓存和活跃会话。",
    "network_rtt_ms": "检查节点间网络连通性、RTT 和丢包。",
    "ob_plan_cache_hit_rate": "检查计划缓存命中率和 SQL plan 抖动。",
    "ob_active_session_num": "检查并发连接、长事务和排队。",
    "disk_usage": "检查磁盘水位和日志盘限流风险。",
    "qps": "检查上游流量、连接池和吞吐下降原因。",
    "clog_sync_latency_ms": "检查提交日志同步耗时与日志盘性能。",
    "thread_queue_len": "检查线程队列积压和调度瓶颈。",
    "tenant_cpu_wait_ms": "检查租户 CPU 等待和资源隔离配置。",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def parse_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in ("", None):
            return default
        return float(value)
    except Exception:
        return default


def path_to_target(source: str, targets: set[str]) -> list[str]:
    queue: deque[list[str]] = deque([[source]])
    seen = {source}
    while queue:
        path = queue.popleft()
        node = path[-1]
        if node in targets and len(path) > 1:
            return path
        for nxt in CAUSAL_GRAPH.get(node, []):
            if nxt not in seen:
                seen.add(nxt)
                queue.append([*path, nxt])
    return [source]


def classify_scope(top_metrics: list[str]) -> str:
    scopes = {METRIC_SCOPE.get(metric, "unknown") for metric in top_metrics}
    if "network" in scopes:
        return "network_partition_or_network_latency"
    if "disk_io" in scopes or "commit_log" in scopes:
        return "storage_and_commit_log"
    if "cpu_scheduling" in scopes or "thread_scheduling" in scopes:
        return "cpu_and_thread_scheduling"
    if "memory" in scopes:
        return "memory_pressure"
    if "sql_plan_cache" in scopes:
        return "sql_plan_cache"
    return "mixed_system_pressure"


def build_paths(score_csv: Path, top_n: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    score_rows = read_csv(score_csv)
    anomalies = [row for row in score_rows if str(row.get("anomaly_label")) == "1"]
    if not anomalies:
        anomalies = sorted(score_rows, key=lambda row: parse_float(row.get("anomaly_score")), reverse=True)[:3]
    targets = {"latency_ms", "qps"}
    path_rows: list[dict[str, Any]] = []
    event_candidates: list[dict[str, Any]] = []
    for row in anomalies:
        attention = json.loads(row.get("attention_top_metrics_json") or "{}")
        ranked_metrics = sorted(
            attention.items(),
            key=lambda item: (item[0] in targets, -float(item[1]), item[0]),
        )
        top_metrics = ranked_metrics[:top_n]
        total = sum(float(weight) for _, weight in top_metrics) or 1.0
        for rank, (metric, weight) in enumerate(top_metrics, start=1):
            path = path_to_target(metric, targets)
            contribution = float(weight) / total
            path_rows.append(
                {
                    "anomaly_id": f"a3_{row['timestamp'].replace(' ', '_').replace(':', '').replace('-', '')}",
                    "timestamp": row["timestamp"],
                    "scenario_id": row.get("scenario_id", ""),
                    "anomaly_type": row.get("anomaly_type", ""),
                    "metric_name": metric,
                    "rank": rank,
                    "attention_weight": round(float(weight), 6),
                    "contribution": round(contribution, 6),
                    "causal_path": " -> ".join(path),
                    "affected_scope": METRIC_SCOPE.get(metric, "unknown"),
                    "action_hint": ACTION_HINT.get(metric, "人工复核该指标。"),
                }
            )
        event_candidates.append(row)
    selected = max(event_candidates, key=lambda row: parse_float(row.get("anomaly_score")))
    selected_paths = [path for path in path_rows if path["timestamp"] == selected["timestamp"]][:top_n]
    event = {
        "anomaly_id": f"a_group_{selected['timestamp'].replace(' ', '_').replace(':', '').replace('-', '')}",
        "timestamp": selected["timestamp"],
        "workload_type": "oltp",
        "anomaly_type": selected.get("anomaly_type", "unknown"),
        "severity": "high",
        "anomaly_score": parse_float(selected.get("anomaly_score")),
        "root_cause_paths": selected_paths,
        "root_cause_metrics": [
            {
                "metric": path["metric_name"],
                "rank": path["rank"],
                "contribution": path["contribution"],
                "causal_path": path["causal_path"],
                "affected_scope": path["affected_scope"],
            }
            for path in selected_paths
        ],
        "affected_scope": sorted({path["affected_scope"] for path in selected_paths}),
        "scope_classification": classify_scope([path["metric_name"] for path in selected_paths]),
        "suggested_direction": "trigger_b1_b2_safe_tuning",
        "status": "ready_for_b1_b2",
        "producer": "A3_causal_root_cause_v1",
        "consumer": "B1_B2_anomaly_robust_tuning",
        "data_status": "synthetic_scenario_suite_for_final_demo",
        "notes": "Generated from reproducible Week6 scenario suite; not real production monitoring.",
    }
    return path_rows, event


def run(args: argparse.Namespace) -> dict[str, Any]:
    paths, event = build_paths(Path(args.score), args.top_n)
    write_csv(
        PATHS_CSV,
        paths,
        [
            "anomaly_id",
            "timestamp",
            "scenario_id",
            "anomaly_type",
            "metric_name",
            "rank",
            "attention_weight",
            "contribution",
            "causal_path",
            "affected_scope",
            "action_hint",
        ],
    )
    EVENT_JSON.parent.mkdir(parents=True, exist_ok=True)
    EVENT_JSON.write_text(json.dumps(event, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path_rows": len(paths), "event": event}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--score", default=str(SCORE_CSV))
    parser.add_argument("--top-n", type=int, default=5)
    return parser.parse_args()


def main() -> int:
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
