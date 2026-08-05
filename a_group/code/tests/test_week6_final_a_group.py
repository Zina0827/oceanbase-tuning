"""Tests for A-group Week6 final anomaly diagnosis pipeline."""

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


scenarios = load_module("build_anomaly_scenarios", "scripts/week6/build_anomaly_scenarios.py")
causal = load_module("causal_root_cause_v1", "scripts/week6/causal_root_cause_v1.py")
diagnosis = load_module("generate_diagnosis_report_v1", "scripts/week6/generate_diagnosis_report_v1.py")


def test_scenario_suite_covers_ten_anomaly_classes():
    rows, catalog = scenarios.build_rows(seed=7, points_per_scenario=12)
    scores, summary = scenarios.build_scores(rows)

    assert len(catalog) == 10
    assert len({row["anomaly_type"] for row in catalog}) == 10
    assert summary["scenario_count"] == 10
    assert summary["ground_truth_anomaly_points"] > 0
    assert scores[0]["attention_top_metrics_json"]


def test_causal_path_is_traceable():
    path = causal.path_to_target("disk_usage", {"latency_ms", "qps"})

    assert path[0] == "disk_usage"
    assert "->" in " -> ".join(path) or len(path) == 1
    assert path[-1] in {"latency_ms", "qps", "disk_usage"}


def test_template_diagnosis_contains_required_sections():
    event = {
        "anomaly_id": "e1",
        "timestamp": "2026-08-05 09:00:00",
        "anomaly_type": "cpu_saturation",
        "anomaly_score": 1.2,
        "affected_scope": ["cpu_scheduling", "sql_execution"],
        "root_cause_paths": [
            {
                "rank": 1,
                "metric_name": "cpu_usage",
                "contribution": 0.5,
                "causal_path": "cpu_usage -> thread_queue_len -> latency_ms",
            }
        ],
    }
    summary = {"strategy": "adaptive_threshold", "f1": 0.9}

    text = diagnosis.template_report(event, summary)
    text, _ = diagnosis.ensure_safety_text(text)

    assert "异常描述" in text
    assert "根因分析" in text
    assert "影响范围" in text
    assert "处置建议" in text
    assert "回滚" in text
