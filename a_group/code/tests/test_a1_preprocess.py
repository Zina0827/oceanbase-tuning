import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.a1.preprocess import OceanBaseTimeSeriesPreprocessor

def test_preprocess_basic():
    df = pd.DataFrame({
        "timestamp": ["2026-07-10 00:00:00", "2026-07-10 00:00:00", "2026-07-10 00:01:00"],
        "metric_name": ["cpu", "mem", "cpu"],
        "metric_value": [1.0, 2.0, 3.0],
    })
    out = OceanBaseTimeSeriesPreprocessor(freq="60s").fit_transform(df)
    assert "timestamp" in out.columns
    assert "cpu" in out.columns
    assert "mem" in out.columns
