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


def test_template_provider_marks_fallback_source():
    items = [
        {
            "trial_id": "trial_x",
            "parameter_name": "log_disk_throttling_percentage",
            "current_value": "60",
            "candidate_value": "52",
            "risk_notice": "调低可能更早限流。",
            "noise_floor_notice": "收益需要重复验证。",
            "rollback_plan": "执行后必须回滚到 60，并通过 SHOW PARAMETERS 查询确认。",
        }
    ]

    enriched = advice.enrich_with_open_source_llm(items, provider="template", model="local", base_url="")

    assert enriched[0]["advice_source"] == "local_template_fallback"
    assert enriched[0]["llm_provider_status"] == "template_forced"
    assert "自然语言" not in enriched[0]["natural_language_advice"]
    assert "log_disk_throttling_percentage" in enriched[0]["natural_language_advice"]


def test_llm_prompt_contains_safety_requirements():
    prompt = advice.build_llm_prompt(
        {
            "parameter_name": "p",
            "candidate_value": "1",
            "noise_floor_notice": "noise",
            "rollback_plan": "rollback",
        }
    )

    assert "不能把 BO 预测或 simulation 结果说成真实收益" in prompt
    assert "回滚方案" in prompt


def test_safety_postprocess_adds_missing_rollback():
    text, changed = advice.apply_safety_postprocess(
        "建议小步调整，并观察延迟和吞吐变化。",
        {
            "rollback_plan": "执行后必须回滚到 60，并通过 SHOW PARAMETERS 查询确认。",
            "noise_floor_notice": "若单次收益小于噪声带，不应认定为稳定提升。",
        },
    )

    assert changed is True
    assert "回滚到 60" in text
    assert "噪声带" in text
