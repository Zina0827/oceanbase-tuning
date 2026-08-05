#!/usr/bin/env python3
"""Convert A3 root-cause ranking into B1/B2 anomaly event JSON.

This is the cross-group handoff layer:
A2 anomaly score + A3 root cause ranking -> B1/B2 anomaly robust tuning input.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_A2_SCORE = REPO_ROOT / "a_group/results/week4/a2_anomaly_detection/anomaly_scores_tpcc_10w_sample.csv"
DEFAULT_A3_RCA = REPO_ROOT / "a_group/results/week4/a3_root_cause/root_cause_ranking_tpcc_10w_sample.csv"
DEFAULT_OUTPUT = REPO_ROOT / "a_group/interfaces/week6/anomaly_event_tpcc_10w_sample.json"


METRIC_SCOPE = {
    "cpu_usage": "cpu_scheduling",
    "io_wait": "disk_io",
    "latency_ms": "sql_execution",
    "memory_usage": "memory",
    "ob_active_session_num": "concurrency",
    "ob_plan_cache_hit_rate": "sql_plan_cache",
    "qps": "throughput",
}

METRIC_DIRECTION = {
    "cpu_usage": "decrease_pressure",
    "io_wait": "decrease_io_wait",
    "latency_ms": "decrease_latency",
    "memory_usage": "decrease_memory_pressure",
    "ob_active_session_num": "decrease_session_pressure",
    "ob_plan_cache_hit_rate": "increase_hit_rate",
    "qps": "increase_throughput",
}


def read_csv(path: Path) -> List[Dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def parse_float(value: str, default: float = 0.0) -> float:
    if value in ("", "nan", "NaN", None):
        return default
    return float(value)


def classify_anomaly(metrics: List[str]) -> str:
    metric_set = set(metrics)
    if "latency_ms" in metric_set or "ob_active_session_num" in metric_set:
        return "high_latency"
    if "io_wait" in metric_set:
        return "high_io"
    if "memory_usage" in metric_set:
        return "memory_pressure"
    if "qps" in metric_set:
        return "low_qps"
    if "ob_plan_cache_hit_rate" in metric_set:
        return "plan_cache_pressure"
    if "cpu_usage" in metric_set:
        return "cpu_pressure"
    return "unknown_pressure"


def severity(score: float, all_scores: List[float]) -> str:
    if not all_scores:
        return "unknown"
    ordered = sorted(all_scores)
    p95 = ordered[int((len(ordered) - 1) * 0.95)]
    p99 = ordered[int((len(ordered) - 1) * 0.99)]
    if score >= p99:
        return "critical"
    if score >= p95:
        return "high"
    return "medium"


def build_event(score_csv: Path, root_cause_csv: Path, output_json: Path, top_k: int) -> Dict[str, object]:
    score_rows = read_csv(score_csv)
    root_rows = read_csv(root_cause_csv)
    if not score_rows:
        raise ValueError(f"empty score csv: {score_csv}")
    if not root_rows:
        raise ValueError(f"empty root cause csv: {root_cause_csv}")

    score_by_ts = {row["timestamp"]: row for row in score_rows}
    anomaly_rows = [row for row in score_rows if row.get("anomaly_label") == "1"]
    if anomaly_rows:
        selected = max(anomaly_rows, key=lambda row: parse_float(row.get("anomaly_score", "")))
    else:
        selected = max(score_rows, key=lambda row: parse_float(row.get("anomaly_score", "")))

    timestamp = selected["timestamp"]
    ranked = [
        row for row in root_rows
        if row.get("anomaly_time") == timestamp or row.get("timestamp") == timestamp
    ]
    if not ranked:
        ranked = root_rows
    ranked = sorted(ranked, key=lambda row: int(float(row.get("rank", "999999"))))[:top_k]

    total = sum(parse_float(row.get("root_cause_score", "")) for row in ranked) or 1.0
    root_metrics = []
    for row in ranked:
        metric = row.get("metric_name") or row.get("metric") or "unknown"
        root_score = parse_float(row.get("root_cause_score", "") or row.get("contribution_score", ""))
        root_metrics.append(
            {
                "metric": metric,
                "rank": int(float(row.get("rank", "0"))),
                "root_cause_score": round(root_score, 6),
                "confidence": round(root_score / total, 6),
                "affected_scope": METRIC_SCOPE.get(metric, "unknown"),
                "suggested_direction": METRIC_DIRECTION.get(metric, "manual_review"),
            }
        )

    scores = [parse_float(row.get("anomaly_score", "")) for row in score_rows if row.get("anomaly_score") not in ("", "nan", "NaN")]
    anomaly_score = parse_float(selected.get("anomaly_score", ""))
    metrics = [item["metric"] for item in root_metrics]
    event = {
        "anomaly_id": f"a_group_{timestamp.replace(' ', '_').replace(':', '').replace('-', '')}",
        "timestamp": timestamp,
        "workload_type": "oltp",
        "anomaly_type": classify_anomaly(metrics),
        "severity": severity(anomaly_score, scores),
        "anomaly_score": round(anomaly_score, 6),
        "root_cause_metrics": root_metrics,
        "affected_scope": sorted({item["affected_scope"] for item in root_metrics}),
        "suggested_direction": "trigger_b1_b2_safe_tuning",
        "status": "ready_for_b1_b2",
        "producer": "A3_root_cause_baseline",
        "consumer": "B1_B2_anomaly_robust_tuning",
        "data_status": "interface_validation_sample",
        "notes": "Generated from A group Week4 simulated sample; not final 24h real monitoring data.",
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(event, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return event


def main() -> None:
    parser = argparse.ArgumentParser(description="Build B1/B2 anomaly event from A2/A3 outputs.")
    parser.add_argument("--score", default=str(DEFAULT_A2_SCORE))
    parser.add_argument("--root-cause", default=str(DEFAULT_A3_RCA))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()

    event = build_event(Path(args.score), Path(args.root_cause), Path(args.output), args.top_k)
    print(json.dumps(event, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
