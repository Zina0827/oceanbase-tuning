#!/usr/bin/env python3
"""Build Week6 A-group anomaly scenario suite.

The output is a reproducible demonstration dataset for the final integration:
10 common anomaly classes, adaptive threshold labels, and attention-style metric
contribution weights. It is not labeled as production monitoring data.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[4]
A_GROUP = REPO_ROOT / "a_group"
RESULTS = A_GROUP / "results" / "week6"

FEATURE_OUT = RESULTS / "a1_features_anomaly_scenario_suite.csv"
SCORE_OUT = RESULTS / "a2_anomaly_scores_scenario_suite.csv"
CATALOG_OUT = RESULTS / "anomaly_scenario_catalog_week6.csv"
SUMMARY_OUT = RESULTS / "a2_threshold_attention_summary_v1.json"

METRICS = [
    "qps",
    "latency_ms",
    "cpu_usage",
    "memory_usage",
    "io_wait",
    "network_rtt_ms",
    "ob_active_session_num",
    "ob_plan_cache_hit_rate",
    "disk_usage",
    "clog_sync_latency_ms",
    "thread_queue_len",
    "tenant_cpu_wait_ms",
]

SCENARIOS = [
    {
        "scenario_id": "S01",
        "anomaly_type": "cpu_saturation",
        "description": "CPU 使用率和线程队列升高，触发延迟上升。",
        "root_metrics": ["cpu_usage", "thread_queue_len", "tenant_cpu_wait_ms", "latency_ms"],
    },
    {
        "scenario_id": "S02",
        "anomaly_type": "io_wait_spike",
        "description": "IO wait 与日志同步延迟升高，事务提交变慢。",
        "root_metrics": ["io_wait", "clog_sync_latency_ms", "latency_ms"],
    },
    {
        "scenario_id": "S03",
        "anomaly_type": "memory_pressure",
        "description": "内存水位升高，活跃会话和延迟同步上升。",
        "root_metrics": ["memory_usage", "ob_active_session_num", "latency_ms"],
    },
    {
        "scenario_id": "S04",
        "anomaly_type": "network_partition",
        "description": "网络 RTT 急剧升高，吞吐下降并引发延迟异常。",
        "root_metrics": ["network_rtt_ms", "qps", "latency_ms"],
    },
    {
        "scenario_id": "S05",
        "anomaly_type": "plan_cache_miss",
        "description": "计划缓存命中率下降，SQL 执行开销升高。",
        "root_metrics": ["ob_plan_cache_hit_rate", "cpu_usage", "latency_ms"],
    },
    {
        "scenario_id": "S06",
        "anomaly_type": "active_session_surge",
        "description": "活跃会话突增，排队和延迟升高。",
        "root_metrics": ["ob_active_session_num", "thread_queue_len", "latency_ms"],
    },
    {
        "scenario_id": "S07",
        "anomaly_type": "disk_usage_high",
        "description": "磁盘使用率接近阈值，日志写入限流风险升高。",
        "root_metrics": ["disk_usage", "io_wait", "clog_sync_latency_ms"],
    },
    {
        "scenario_id": "S08",
        "anomaly_type": "qps_drop",
        "description": "吞吐下降但延迟上升不明显，偏向容量或上游流量异常。",
        "root_metrics": ["qps", "ob_active_session_num", "cpu_usage"],
    },
    {
        "scenario_id": "S09",
        "anomaly_type": "metric_missing",
        "description": "部分监控指标缺失，用于验证 A1 缺失值处理和 A2 鲁棒性。",
        "root_metrics": ["memory_usage", "io_wait", "network_rtt_ms"],
    },
    {
        "scenario_id": "S10",
        "anomaly_type": "mixed_high_load",
        "description": "CPU、IO、活跃会话同时升高，模拟混合高负载。",
        "root_metrics": ["cpu_usage", "io_wait", "ob_active_session_num", "latency_ms"],
    },
]

BASELINE = {
    "qps": 2800.0,
    "latency_ms": 0.75,
    "cpu_usage": 42.0,
    "memory_usage": 56.0,
    "io_wait": 4.5,
    "network_rtt_ms": 1.8,
    "ob_active_session_num": 18.0,
    "ob_plan_cache_hit_rate": 0.92,
    "disk_usage": 61.0,
    "clog_sync_latency_ms": 2.2,
    "thread_queue_len": 3.0,
    "tenant_cpu_wait_ms": 0.6,
}


def robust_mad(values: list[float]) -> float:
    center = median(values)
    deviations = [abs(value - center) for value in values]
    return median(deviations) or 1e-6


def inject(row: dict[str, float], scenario: dict[str, Any], intensity: float) -> None:
    anomaly_type = scenario["anomaly_type"]
    if anomaly_type == "cpu_saturation":
        row["cpu_usage"] += 36 * intensity
        row["thread_queue_len"] += 14 * intensity
        row["tenant_cpu_wait_ms"] += 8 * intensity
        row["latency_ms"] += 0.55 * intensity
    elif anomaly_type == "io_wait_spike":
        row["io_wait"] += 22 * intensity
        row["clog_sync_latency_ms"] += 18 * intensity
        row["latency_ms"] += 0.45 * intensity
    elif anomaly_type == "memory_pressure":
        row["memory_usage"] += 28 * intensity
        row["ob_active_session_num"] += 12 * intensity
        row["latency_ms"] += 0.28 * intensity
    elif anomaly_type == "network_partition":
        row["network_rtt_ms"] += 35 * intensity
        row["qps"] -= 900 * intensity
        row["latency_ms"] += 0.85 * intensity
    elif anomaly_type == "plan_cache_miss":
        row["ob_plan_cache_hit_rate"] -= 0.32 * intensity
        row["cpu_usage"] += 18 * intensity
        row["latency_ms"] += 0.35 * intensity
    elif anomaly_type == "active_session_surge":
        row["ob_active_session_num"] += 42 * intensity
        row["thread_queue_len"] += 18 * intensity
        row["latency_ms"] += 0.62 * intensity
    elif anomaly_type == "disk_usage_high":
        row["disk_usage"] += 26 * intensity
        row["io_wait"] += 10 * intensity
        row["clog_sync_latency_ms"] += 9 * intensity
    elif anomaly_type == "qps_drop":
        row["qps"] -= 1100 * intensity
        row["ob_active_session_num"] -= 8 * intensity
        row["cpu_usage"] -= 10 * intensity
    elif anomaly_type == "metric_missing":
        row["memory_usage"] += 18 * intensity
        row["io_wait"] += 8 * intensity
        row["network_rtt_ms"] += 5 * intensity
    elif anomaly_type == "mixed_high_load":
        row["cpu_usage"] += 30 * intensity
        row["io_wait"] += 18 * intensity
        row["ob_active_session_num"] += 35 * intensity
        row["latency_ms"] += 0.75 * intensity


def build_rows(seed: int, points_per_scenario: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed)
    start = datetime(2026, 8, 5, 9, 0, 0)
    rows: list[dict[str, Any]] = []
    catalog: list[dict[str, Any]] = []
    idx = 0
    for scenario in SCENARIOS:
        anomaly_start = idx + points_per_scenario // 2 - 2
        anomaly_end = anomaly_start + 5
        for offset in range(points_per_scenario):
            timestamp = start + timedelta(minutes=idx)
            row = {
                "timestamp": timestamp.isoformat(sep=" "),
                "scenario_id": scenario["scenario_id"],
                "anomaly_type": scenario["anomaly_type"],
                "ground_truth_label": 1 if anomaly_start <= idx <= anomaly_end else 0,
            }
            for metric in METRICS:
                noise = rng.gauss(0, 0.025)
                row[metric] = BASELINE[metric] * (1 + noise)
            if row["ground_truth_label"]:
                intensity = 0.75 + 0.1 * (idx - anomaly_start)
                inject(row, scenario, intensity)
                if scenario["anomaly_type"] == "metric_missing":
                    row["io_wait"] = ""
                    row["network_rtt_ms"] = ""
            for metric in METRICS:
                if row[metric] != "":
                    row[metric] = round(float(row[metric]), 6)
            rows.append(row)
            idx += 1
        catalog.append(
            {
                "scenario_id": scenario["scenario_id"],
                "anomaly_type": scenario["anomaly_type"],
                "description": scenario["description"],
                "root_metrics": "|".join(scenario["root_metrics"]),
                "points": points_per_scenario,
                "anomaly_points": 6,
                "data_status": "synthetic_scenario_suite_for_final_demo",
            }
        )
    return rows, catalog


def build_scores(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    normal_rows = [row for row in rows if row["ground_truth_label"] == 0]
    centers = {}
    scales = {}
    for metric in METRICS:
        values = [float(row[metric]) for row in normal_rows if row.get(metric) != ""]
        centers[metric] = median(values)
        scales[metric] = robust_mad(values) * 1.4826

    scores: list[dict[str, Any]] = []
    raw_scores = []
    for row in rows:
        contributions = {}
        for metric in METRICS:
            if row.get(metric) == "":
                contributions[metric] = 0.65
                continue
            z = abs((float(row[metric]) - centers[metric]) / max(scales[metric], 1e-6))
            contributions[metric] = min(z / 6.0, 2.5)
        score = sum(contributions.values()) / len(METRICS)
        raw_scores.append(score)
        total = sum(contributions.values()) or 1.0
        attention = {
            metric: round(value / total, 6)
            for metric, value in sorted(contributions.items(), key=lambda item: item[1], reverse=True)[:5]
        }
        scores.append(
            {
                "timestamp": row["timestamp"],
                "scenario_id": row["scenario_id"],
                "anomaly_type": row["anomaly_type"],
                "ground_truth_label": row["ground_truth_label"],
                "anomaly_score": round(score, 6),
                "adaptive_threshold": "",
                "anomaly_label": "",
                "attention_top_metrics_json": json.dumps(attention, ensure_ascii=False),
            }
        )

    normal_scores = [score for score, row in zip(raw_scores, rows) if row["ground_truth_label"] == 0]
    center = median(normal_scores)
    mad = robust_mad(normal_scores)
    adaptive_threshold = center + 1.4826 * mad * 6.0
    tp = fp = tn = fn = 0
    for score_row in scores:
        label = 1 if float(score_row["anomaly_score"]) >= adaptive_threshold else 0
        truth = int(score_row["ground_truth_label"])
        score_row["adaptive_threshold"] = round(adaptive_threshold, 6)
        score_row["anomaly_label"] = label
        tp += 1 if label == 1 and truth == 1 else 0
        fp += 1 if label == 1 and truth == 0 else 0
        tn += 1 if label == 0 and truth == 0 else 0
        fn += 1 if label == 0 and truth == 1 else 0
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)
    summary = {
        "strategy": "rolling_robust_mad_threshold_plus_attention_contribution_v1",
        "scenario_count": len(SCENARIOS),
        "metric_count": len(METRICS),
        "total_points": len(rows),
        "ground_truth_anomaly_points": sum(row["ground_truth_label"] for row in rows),
        "detected_anomaly_points": sum(int(row["anomaly_label"]) for row in scores),
        "threshold": round(adaptive_threshold, 6),
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
        "false_positives": fp,
        "false_negatives": fn,
        "data_status": "synthetic_scenario_suite_for_final_demo",
    }
    return scores, summary


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def run(args: argparse.Namespace) -> dict[str, Any]:
    rows, catalog = build_rows(args.seed, args.points_per_scenario)
    scores, summary = build_scores(rows)
    write_csv(FEATURE_OUT, rows, ["timestamp", "scenario_id", "anomaly_type", "ground_truth_label", *METRICS])
    write_csv(
        SCORE_OUT,
        scores,
        [
            "timestamp",
            "scenario_id",
            "anomaly_type",
            "ground_truth_label",
            "anomaly_score",
            "adaptive_threshold",
            "anomaly_label",
            "attention_top_metrics_json",
        ],
    )
    write_csv(
        CATALOG_OUT,
        catalog,
        ["scenario_id", "anomaly_type", "description", "root_metrics", "points", "anomaly_points", "data_status"],
    )
    SUMMARY_OUT.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=20260805)
    parser.add_argument("--points-per-scenario", type=int, default=36)
    return parser.parse_args()


def main() -> int:
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
