# -*- coding: utf-8 -*-
import os
import sys

import numpy as np

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..")))

from b3_forecast.anomaly_adaptive import detect_recent_anomaly, robust_fallback_forecast


def test_detect_recent_anomaly_flags_spike():
    rng = np.random.default_rng(0)
    normal = rng.normal(0, 0.2, size=40)
    spike = np.array([5.0, 5.2, 5.1, 5.3, 5.0])
    series = np.concatenate([normal, spike])
    is_anom, score = detect_recent_anomaly(series, lookback=30, recent=5, z_threshold=3.0)
    assert is_anom is True
    assert score >= 3.0


def test_detect_recent_anomaly_no_false_positive_on_flat_series():
    rng = np.random.default_rng(1)
    series = rng.normal(0, 0.2, size=45)
    is_anom, score = detect_recent_anomaly(series, lookback=30, recent=5, z_threshold=3.0)
    assert is_anom is False


def test_robust_fallback_forecast_reverts_to_long_mean():
    series = np.concatenate([np.full(120, 1.0), np.full(10, 5.0)])
    fc = robust_fallback_forecast(series, n_steps=50, lookback=20)
    assert len(fc) == 50
    # 远期应该更接近长期均值而不是最近的尖峰值
    assert abs(fc[-1] - np.mean(series[-60:])) < abs(fc[0] - np.mean(series[-60:]))
