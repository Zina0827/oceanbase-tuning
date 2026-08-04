#!/usr/bin/env python3
"""Measure reward noise floor with repeated real workload trials.

Noise-floor records are saved separately and are not appended to the main B2
feedback buffer. This avoids treating measurement-noise probes as policy
learning feedback.
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
WEEK6_RESULTS = ROOT / "results" / "week6"
WEEK6_DOCS = ROOT / "docs" / "week6"
NOISE_RESULTS = WEEK6_RESULTS / "noise_floor_results_v1.csv"
NOISE_SUMMARY = WEEK6_RESULTS / "noise_floor_summary_v1.csv"
NOISE_REPORT = WEEK6_DOCS / "noise_floor_report_v1.md"


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def load_runner_module():
    path = ROOT / "code" / "scripts" / "week5" / "run_real_closed_loop.py"
    spec = importlib.util.spec_from_file_location("week5_runner", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import runner: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["week5_runner_for_noise"] = module
    spec.loader.exec_module(module)
    return module


def ensure_dirs() -> None:
    WEEK6_RESULTS.mkdir(parents=True, exist_ok=True)
    WEEK6_DOCS.mkdir(parents=True, exist_ok=True)


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def compute_reward(runner, before: dict[str, float | int], after: dict[str, float | int]) -> float:
    return runner.compute_reward(before, after)


def run_one_probe(runner, conn, config: dict[str, Any], seconds: int) -> dict[str, Any]:
    parameter = config["parameter_name"]
    target_value = str(config["target_value"])
    mode = config["mode"]
    metadata = runner.get_parameter(conn, parameter)
    old_value = str(metadata["value"])
    before = runner.run_workload(conn, seconds)
    rollback_status = "not_needed"
    rollback_verified = True
    applied_value = old_value
    try:
        if mode == "apply":
            runner.set_parameter(conn, parameter, target_value)
            applied_value = target_value
        after = runner.run_workload(conn, seconds)
    finally:
        if mode == "apply":
            try:
                runner.set_parameter(conn, parameter, old_value)
                rollback_status = "success"
            except Exception as exc:
                rollback_status = f"failed:{type(exc).__name__}"
            current = runner.get_parameter(conn, parameter)
            rollback_verified = str(current["value"]) == old_value
            if not rollback_verified:
                raise RuntimeError(f"rollback verification failed for noise probe {config['config_id']}")
    return {
        "config_id": config["config_id"],
        "mode": mode,
        "parameter_name": parameter,
        "old_value": old_value,
        "target_value": target_value,
        "applied_value": applied_value,
        "before_throughput": before["throughput"],
        "after_throughput": after["throughput"],
        "before_p95_latency_ms": before["p95_latency_ms"],
        "after_p95_latency_ms": after["p95_latency_ms"],
        "before_error_count": before["error_count"],
        "after_error_count": after["error_count"],
        "reward": compute_reward(runner, before, after),
        "rollback_status": rollback_status,
        "rollback_verified": rollback_verified,
        "started_at": config["started_at"],
        "ended_at": now(),
    }


def default_configs() -> list[dict[str, Any]]:
    return [
        {
            "config_id": "baseline_noop_log_disk_throttling_percentage_60",
            "mode": "noop",
            "parameter_name": "log_disk_throttling_percentage",
            "target_value": "60",
        },
        {
            "config_id": "candidate_log_disk_throttling_percentage_52",
            "mode": "apply",
            "parameter_name": "log_disk_throttling_percentage",
            "target_value": "52",
        },
    ]


def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["config_id"], []).append(row)
    summary: list[dict[str, Any]] = []
    for config_id, records in grouped.items():
        rewards = [float(row["reward"]) for row in records]
        throughputs = [float(row["after_throughput"]) for row in records]
        p95s = [float(row["after_p95_latency_ms"]) for row in records]
        reward_std = statistics.stdev(rewards) if len(rewards) > 1 else 0.0
        reward_mean = statistics.fmean(rewards)
        summary.append(
            {
                "config_id": config_id,
                "runs": len(records),
                "reward_mean": round(reward_mean, 6),
                "reward_std": round(reward_std, 6),
                "reward_min": round(min(rewards), 6),
                "reward_max": round(max(rewards), 6),
                "reward_noise_band_95pct": round(1.96 * reward_std, 6),
                "after_throughput_mean": round(statistics.fmean(throughputs), 6),
                "after_p95_latency_mean": round(statistics.fmean(p95s), 6),
            }
        )
    return summary


def write_report(rows: list[dict[str, Any]], summary: list[dict[str, Any]]) -> None:
    lines = [
        "# Week6 噪声地板测试 v1",
        "",
        "## 目的",
        "",
        "重复执行少量配置，估计本机轻量 workload 下 reward 的自然波动。该结果用于解释 trial 差异是否显著，不作为新的调优收益样本写入主 feedback。",
        "",
        "## 汇总",
        "",
        "| config | runs | reward_mean | reward_std | 95pct_noise_band |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in summary:
        lines.append(
            f"| {row['config_id']} | {row['runs']} | {row['reward_mean']} | {row['reward_std']} | {row['reward_noise_band_95pct']} |"
        )
    lines.extend(
        [
            "",
            "## 执行说明",
            "",
            "- baseline/noop 配置不执行参数修改，只运行 before/after workload，用来估计自然波动。",
            "- candidate 配置执行真实 `ALTER SYSTEM`，after workload 后立即回滚并查询确认。",
            "- 结果单独保存到 `b1_b2/results/week6/noise_floor_results_v1.csv`。",
            "",
            "## 限制",
            "",
            "- 当前仍是本机轻量 workload，噪声地板只适用于当前实验环境。",
            "- 若迁移到 ECS 或 BenchmarkSQL/TPC-H，需要重新测噪声地板。",
        ]
    )
    NOISE_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_noise_floor(repeats: int, seconds: int, config_limit: int) -> dict[str, Any]:
    if repeats < 2:
        raise ValueError("repeats must be >= 2")
    ensure_dirs()
    runner = load_runner_module()
    configs = default_configs()[:config_limit]
    rows: list[dict[str, Any]] = []
    conn = runner.connect()
    runner.setup_workload(conn)
    try:
        for config in configs:
            for run_idx in range(1, repeats + 1):
                probe = {**config, "started_at": now()}
                row = run_one_probe(runner, conn, probe, seconds)
                row["run_idx"] = run_idx
                rows.append(row)
                print(f"{config['config_id']} run={run_idx} reward={row['reward']} rollback={row['rollback_status']}")
    finally:
        conn.close()
    summary = summarize(rows)
    result_fields = [
        "config_id",
        "run_idx",
        "mode",
        "parameter_name",
        "old_value",
        "target_value",
        "applied_value",
        "before_throughput",
        "after_throughput",
        "before_p95_latency_ms",
        "after_p95_latency_ms",
        "before_error_count",
        "after_error_count",
        "reward",
        "rollback_status",
        "rollback_verified",
        "started_at",
        "ended_at",
    ]
    write_csv(NOISE_RESULTS, rows, result_fields)
    write_csv(
        NOISE_SUMMARY,
        summary,
        [
            "config_id",
            "runs",
            "reward_mean",
            "reward_std",
            "reward_min",
            "reward_max",
            "reward_noise_band_95pct",
            "after_throughput_mean",
            "after_p95_latency_mean",
        ],
    )
    write_report(rows, summary)
    return {
        "configs": len(configs),
        "runs": len(rows),
        "seconds": seconds,
        "summary": summary,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seconds", type=int, default=6)
    parser.add_argument("--config-limit", type=int, default=2)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    print(json.dumps(run_noise_floor(args.repeats, args.seconds, args.config_limit), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
