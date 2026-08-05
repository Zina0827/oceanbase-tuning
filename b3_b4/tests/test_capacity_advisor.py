# -*- coding: utf-8 -*-
import os
import sys

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from b3_forecast.capacity_advisor import detect_bottlenecks, generate_capacity_report


def test_detect_bottlenecks_finds_first_breach():
    rows = [
        dict(metric_name="cpu_usage", forecast_value=1.0, forecast_timestamp="2026-01-01 00:01:00", horizon_type="1h"),
        dict(metric_name="cpu_usage", forecast_value=2.0, forecast_timestamp="2026-01-01 00:02:00", horizon_type="1h"),
        dict(metric_name="cpu_usage", forecast_value=3.0, forecast_timestamp="2026-01-01 00:03:00", horizon_type="1h"),
    ]
    warnings = detect_bottlenecks(rows, {"cpu_usage": 2.0}, expansion_lead_hours=1)
    assert len(warnings) == 1
    assert warnings[0]["predicted_breach_timestamp"] == "2026-01-01 00:02:00"
    assert warnings[0]["suggested_expansion_timestamp"] == "2025-12-31 23:02:00"


def test_detect_bottlenecks_none_when_no_threshold():
    rows = [dict(metric_name="qps", forecast_value=100.0,
                  forecast_timestamp="2026-01-01 00:01:00", horizon_type="1h")]
    warnings = detect_bottlenecks(rows, {"qps": None})
    assert warnings == []


def test_generate_capacity_report_runs_without_llm():
    summaries = [dict(metric_name="cpu_usage", last_value=0.5, horizon_24h_mean=0.6,
                      horizon_7d_mean=0.7, mae=0.1, mae_improve_pct=10.0)]
    report = generate_capacity_report("exp1", "test_dataset", summaries, [])
    assert "容量规划报告" in report
    assert "cpu_usage" not in report  # 报告用中文名，不应该原样出现英文列名
