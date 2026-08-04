"""Tests for Week6 efficiency comparison and advice generation."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pandas as pd


def load_module(name: str, relative_path: str):
    module_path = Path(__file__).parent.parent / relative_path
    spec = importlib.util.spec_from_file_location(name, module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


efficiency = load_module("tuning_efficiency_comparison_v1", "scripts/week6/tuning_efficiency_comparison_v1.py")
advice = load_module("generate_tuning_advice_v1", "scripts/week6/generate_tuning_advice_v1.py")


def test_efficiency_curve_tracks_best_reward():
    feedback = pd.DataFrame(
        [
            {"trial_id": "a", "reward": "0.1", "status": "success", "rollback_status": "success"},
            {"trial_id": "b", "reward": "-0.2", "status": "success", "rollback_status": "success"},
            {"trial_id": "c", "reward": "0.3", "status": "success", "rollback_status": "success"},
        ]
    )

    curve, summary = efficiency.build_curve(feedback)

    assert len(summary) == 3
    assert max(row["best_reward"] for row in summary) == 0.3
    assert all("step_reduction_vs_random" in row for row in summary)
    assert len(curve) == 9


def test_significance_hint_uses_matching_noise_floor():
    hint = advice.significance_hint(
        {"parameter_name": "log_disk_throttling_percentage", "new_value": "52"},
        {
            "candidate_log_disk_throttling_percentage_52": {
                "reward_mean": "-0.01",
                "reward_noise_band_95pct": "0.05",
            }
        },
    )

    assert "reward_mean=-0.010000" in hint
    assert "噪声带" in hint
