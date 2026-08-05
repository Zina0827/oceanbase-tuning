"""Tests for Week6 conservative offline RL strategy v2."""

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


offline_rl = load_module("offline_rl_strategy_v2", "scripts/week6/offline_rl_strategy_v2.py")


def test_conservative_policy_uses_real_and_offline_samples():
    samples = offline_rl.build_training_samples(real_weight=1.0, offline_weight=0.15)

    assert any(sample.source_type == "real_feedback" for sample in samples)
    assert any(sample.source_type == "offline_prior" for sample in samples)
    assert all(sample.weight == 1.0 for sample in samples if sample.source_type == "real_feedback")
    assert all(sample.weight == 0.15 for sample in samples if sample.source_type == "offline_prior")


def test_policy_candidates_exclude_trials_with_real_feedback():
    samples = offline_rl.build_training_samples(real_weight=1.0, offline_weight=0.15)
    model = offline_rl.train_fitted_reward(samples, ridge=1.0)
    candidates, rejections = offline_rl.generate_policy_candidates(
        model,
        samples,
        limit=10,
        beta=1.25,
        min_conservative_score=-0.1,
    )

    rejected_by_id = {row["trial_id"]: row["reject_reason"] for row in rejections}
    assert rejected_by_id["trial_019"] == "already_has_real_feedback"
    assert all(row["trial_id"] != "trial_019" for row in candidates)


def test_policy_candidates_include_uncertainty_penalty():
    samples = offline_rl.build_training_samples(real_weight=1.0, offline_weight=0.15)
    model = offline_rl.train_fitted_reward(samples, ridge=1.0)
    candidates, _ = offline_rl.generate_policy_candidates(
        model,
        samples,
        limit=3,
        beta=1.25,
        min_conservative_score=-0.1,
    )

    assert candidates
    assert {"predicted_reward", "uncertainty_penalty", "conservative_score"} <= set(candidates[0])
    assert float(candidates[0]["uncertainty_penalty"]) >= 0
