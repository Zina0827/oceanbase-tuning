"""Tests for Week5 B1 dynamic parameter-impact analysis."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pandas as pd


MODULE_PATH = Path(__file__).parent.parent / "scripts" / "week5" / "build_b1_dynamic_analysis_week5.py"
SPEC = importlib.util.spec_from_file_location("build_b1_dynamic_analysis_week5", MODULE_PATH)
assert SPEC and SPEC.loader
dynamic = importlib.util.module_from_spec(SPEC)
sys.modules["build_b1_dynamic_analysis_week5"] = dynamic
SPEC.loader.exec_module(dynamic)


def test_sliding_window_uses_recent_same_parameter_and_workload():
    feedback = pd.DataFrame(
        [
            {
                "trial_id": "t1",
                "workload_type": "OLTP",
                "parameter_name": "p",
                "reward": 0.1,
                "throughput_gain": 0.2,
                "p95_latency_change": -0.1,
                "delta_norm": -0.5,
                "ended_at": "2026-01-01T00:00:01",
            },
            {
                "trial_id": "t2",
                "workload_type": "OLTP",
                "parameter_name": "p",
                "reward": -0.2,
                "throughput_gain": -0.1,
                "p95_latency_change": 0.2,
                "delta_norm": 0.5,
                "ended_at": "2026-01-01T00:00:02",
            },
        ]
    )

    window = dynamic.build_sliding_window(feedback)

    assert len(window) == 2
    assert window.iloc[-1]["trial_ids"] == "t1|t2"
    assert round(float(window.iloc[-1]["avg_reward"]), 6) == -0.05


def test_workload_ranking_uses_real_feedback_window():
    feature_matrix = pd.DataFrame(
        [
            {
                "parameter_name": "p1",
                "category": "磁盘IO",
                "workload_type": "TPC-C",
                "impact_score": 0.8,
                "risk_level": "LOW",
                "can_modify": "YES",
                "action_type": "numeric",
                "interpretation": "x",
            },
            {
                "parameter_name": "p2",
                "category": "磁盘IO",
                "workload_type": "TPC-C",
                "impact_score": 0.7,
                "risk_level": "LOW",
                "can_modify": "YES",
                "action_type": "numeric",
                "interpretation": "y",
            },
        ]
    )
    sliding = pd.DataFrame(
        [
            {
                "parameter_name": "p2",
                "workload_type": "OLTP",
                "window_size": 3,
                "avg_reward": 0.1,
                "avg_abs_reward": 0.1,
                "avg_throughput_gain": 0.1,
                "avg_p95_latency_change": -0.1,
                "latest_ended_at": "2026-01-01T00:00:03",
            }
        ]
    )

    ranking = dynamic.build_workload_rankings(feature_matrix, sliding)

    top = ranking[ranking["workload_type"] == "OLTP"].iloc[0]
    assert top["parameter_name"] == "p2"
    assert top["evidence_type"] == "real_feedback_window"


def test_sensitivity_levels_are_assigned_from_scores():
    ranking = pd.DataFrame(
        [
            {
                "parameter_name": "p_high",
                "final_dynamic_weight": 0.95,
                "dynamic_abs_reward": 0.1,
                "dynamic_evidence_count": 3,
            },
            {
                "parameter_name": "p_low",
                "final_dynamic_weight": 0.1,
                "dynamic_abs_reward": 0.0,
                "dynamic_evidence_count": 0,
            },
        ]
    )
    boundary = pd.DataFrame(
        [
            {
                "parameter_name": "p_high",
                "category": "磁盘IO",
                "current_value": "1",
                "safe_min": "0",
                "safe_max": "2",
                "risk_level": "LOW",
                "can_modify": "YES",
                "auto_execute_allowed": "1",
                "requires_approval": "0",
                "rollback_value": "1",
                "constraint_reason": "safe",
            },
            {
                "parameter_name": "p_low",
                "category": "磁盘IO",
                "current_value": "1",
                "safe_min": "0",
                "safe_max": "2",
                "risk_level": "LOW",
                "can_modify": "YES",
                "auto_execute_allowed": "1",
                "requires_approval": "0",
                "rollback_value": "1",
                "constraint_reason": "safe",
            },
        ]
    )

    sensitivity = dynamic.build_sensitivity(ranking, boundary)
    levels = dict(zip(sensitivity["parameter_name"], sensitivity["sensitivity_level"]))

    assert levels["p_high"] == "HIGH"
    assert levels["p_low"] == "LOW"
