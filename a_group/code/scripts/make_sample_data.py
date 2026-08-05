#!/usr/bin/env python3
from pathlib import Path
import numpy as np
import pandas as pd


def main():
    rng = np.random.default_rng(42)
    timestamps = pd.date_range("2026-07-10 00:00:00", periods=240, freq="60s")
    metrics = ["cpu_usage", "memory_usage", "io_wait", "qps", "latency_ms", "ob_active_session_num", "ob_plan_cache_hit_rate"]
    base = {"cpu_usage":50, "memory_usage":60, "io_wait":5, "qps":1000, "latency_ms":20, "ob_active_session_num":15, "ob_plan_cache_hit_rate":0.98}
    rows = []
    for ts in timestamps:
        for m in metrics:
            val = base[m] + rng.normal(0, 1)
            if pd.Timestamp("2026-07-10 02:00:00") <= ts <= pd.Timestamp("2026-07-10 02:20:00"):
                if m in ["cpu_usage", "latency_ms", "ob_active_session_num"]:
                    val += {"cpu_usage":30, "latency_ms":80, "ob_active_session_num":30}[m]
            rows.append({"timestamp":ts, "metric_name":m, "metric_value":val, "source":"sample", "cluster_name":"obstandalone", "tenant_name":"test"})
    out = pd.DataFrame(rows)
    Path("data/raw").mkdir(parents=True, exist_ok=True)
    out.to_csv("data/raw/sample_metrics.csv", index=False)
    print("Wrote data/raw/sample_metrics.csv")


if __name__ == "__main__":
    main()
