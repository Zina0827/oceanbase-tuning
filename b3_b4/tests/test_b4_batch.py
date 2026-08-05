# -*- coding: utf-8 -*-
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from b4_validation.benchmark_cases import BenchmarkCase
from b4_validation.real_trial_runner import _safety_check, _convergence_rounds, REQUIRED_OUTPUT_FIELDS


def test_safety_check_within_bounds():
    safety_df = pd.DataFrame([{"parameter_name": "p1", "safe_min": 10, "safe_max": 20}])
    ok, reason = _safety_check("p1", 15, safety_df)
    assert ok is True


def test_safety_check_out_of_bounds():
    safety_df = pd.DataFrame([{"parameter_name": "p1", "safe_min": 10, "safe_max": 20}])
    ok, reason = _safety_check("p1", 99, safety_df)
    assert ok is False
    assert "超出安全边界" in reason


def test_safety_check_missing_param_passes_through():
    safety_df = pd.DataFrame([{"parameter_name": "other", "safe_min": 10, "safe_max": 20}])
    ok, reason = _safety_check("p1", 999, safety_df)
    assert ok is True


def test_convergence_rounds_detects_early_stability():
    rewards = [0.10, 0.10, 0.10, 0.10, 0.10]
    rounds = _convergence_rounds(rewards, noise_band=0.01)
    assert rounds == 1


def test_convergence_rounds_needs_more_when_noisy():
    rewards = [0.30, -0.10, 0.25, 0.05, 0.10]
    rounds = _convergence_rounds(rewards, noise_band=0.02)
    assert rounds >= 3


def test_benchmark_case_repeat_index_changes_jitter():
    case = BenchmarkCase("t", "TPC-C", {
        "throughput_metric": "tps", "throughput": 100.0,
        "avg_latency_ms": 10.0, "p95_latency_ms": 20.0, "p99_latency_ms": 30.0,
    }, mode="simulation")
    policy = {"parameter_name": "x", "estimated_throughput_gain": 0.02, "estimated_p95_reduction": 0.01}
    r0 = case.run(policy, repeat_index=0)
    r1 = case.run(policy, repeat_index=1)
    assert r0["throughput"] != r1["throughput"]


def test_required_output_fields_match_wang_spec():
    expected = ["trial_id", "workload_type", "parameter_name", "old_value", "new_value",
                "before_throughput", "after_throughput",
                "before_p95_latency_ms", "after_p95_latency_ms",
                "before_p99_latency_ms", "after_p99_latency_ms",
                "before_error_count", "after_error_count",
                "reward", "status", "rollback_status", "rollback_verified", "source"]
    assert REQUIRED_OUTPUT_FIELDS == expected
