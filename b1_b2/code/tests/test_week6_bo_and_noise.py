"""Tests for Week6 BO and noise-floor utilities."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


def load_module(name: str, relative_path: str):
    module_path = Path(__file__).parent.parent / relative_path
    spec = importlib.util.spec_from_file_location(name, module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bo = load_module("multi_objective_bo_v1", "scripts/week6/multi_objective_bo_v1.py")
noise = load_module("run_noise_floor_test", "scripts/week6/run_noise_floor_test.py")


def test_pareto_front_keeps_non_dominated_rows():
    rows = [
        {
            "trial_id": "a",
            "qps_gain_mu": 0.10,
            "p95_reduction_mu": 0.10,
            "reward_mu": 0.10,
            "resource_cost_proxy": 0.10,
            "acquisition_score": 0.1,
        },
        {
            "trial_id": "b",
            "qps_gain_mu": 0.01,
            "p95_reduction_mu": 0.01,
            "reward_mu": 0.01,
            "resource_cost_proxy": 0.50,
            "acquisition_score": 0.01,
        },
        {
            "trial_id": "c",
            "qps_gain_mu": 0.20,
            "p95_reduction_mu": 0.00,
            "reward_mu": 0.00,
            "resource_cost_proxy": 0.05,
            "acquisition_score": 0.2,
        },
    ]

    front = bo.pareto_front(rows)
    ids = {row["trial_id"] for row in front}

    assert "b" not in ids
    assert ids == {"a", "c"}


def test_noise_summary_reports_reward_std_and_band():
    rows = [
        {"config_id": "cfg", "reward": 0.0, "after_throughput": 100.0, "after_p95_latency_ms": 1.0},
        {"config_id": "cfg", "reward": 0.1, "after_throughput": 110.0, "after_p95_latency_ms": 1.2},
        {"config_id": "cfg", "reward": -0.1, "after_throughput": 90.0, "after_p95_latency_ms": 0.8},
    ]

    summary = noise.summarize(rows)

    assert len(summary) == 1
    assert summary[0]["runs"] == 3
    assert summary[0]["reward_std"] > 0
    assert summary[0]["reward_noise_band_95pct"] > summary[0]["reward_std"]
