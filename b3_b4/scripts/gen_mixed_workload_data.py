# -*- coding: utf-8 -*-
"""
生成 Week5 用的混合负载 + 异常标注模拟数据集
=================================================
背景：Wu(A组) 尚未提供真实的"混合负载数据集"与"异常场景标注数据"
（Week5 任务要求 B3 在混合负载数据集上验证 MAE、并做异常场景自适应）。
本脚本按跨组接口字段规范自造一份可复现的模拟数据，**明确标注为 synthetic**，
仅用于在真实数据到位前把 B3 的多尺度预测 / 异常自适应 / 瓶颈预警流程跑通、
算出可复现的评测数字；Wu 提供真实数据后应替换本数据集重新跑一遍评测。

生成内容：
  - synthetic_mixed_workload_week5.csv   OLTP/OLAP 交替的混合负载时序
    （叠加缓慢上升的 memory_usage 漂移，用于验证瓶颈预警功能）
  - synthetic_anomaly_labels_week5.csv   2 类异常事件（cpu_overload /
    io_bottleneck），每个事件切 baseline/injection/recovery 三段窗口，
    窗口定义对齐《第二次跨组联调测试计划》场景一
"""
import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)

METRICS = ["cpu_usage", "io_wait", "latency_ms", "memory_usage",
           "ob_active_session_num", "ob_plan_cache_hit_rate", "qps"]

EVENTS = [
    dict(event_id="EVT-01", anomaly_type="cpu_overload",
         start_hour=30.0, injection_minutes=40, pad_minutes=20,
         effect={"cpu_usage": 3.5, "latency_ms": 2.0, "io_wait": 0.8}),
    dict(event_id="EVT-02", anomaly_type="io_bottleneck",
         start_hour=55.0, injection_minutes=50, pad_minutes=20,
         effect={"io_wait": 3.8, "latency_ms": 2.5, "qps": -1.5}),
]


def _regime_params(hour_of_day):
    """OLTP（0-15 时）与 OLAP 批处理（16-23 时）两种负载的均值配置，模拟混合负载。"""
    is_oltp = 0 <= (hour_of_day % 24) < 16
    if is_oltp:
        return dict(cpu=0.0, io=-0.3, lat=-0.2, qps=1.0, sess=0.8)
    return dict(cpu=0.6, io=0.8, lat=0.5, qps=-0.5, sess=-0.3)


def generate(start_ts="2026-07-15 00:00:00", hours=72, granularity_seconds=60,
             mem_drift_per_step=0.00035):
    n = int(hours * 3600 / granularity_seconds)
    ts0 = datetime.strptime(start_ts, "%Y-%m-%d %H:%M:%S")
    rows = []
    for i in range(n):
        ts = ts0 + timedelta(seconds=i * granularity_seconds)
        hour = ts.hour + ts.minute / 60.0
        rp = _regime_params(hour)
        diurnal = 0.3 * np.sin(2 * np.pi * hour / 24.0)
        cpu = rp["cpu"] + diurnal + RNG.normal(0, 0.35)
        io = rp["io"] + RNG.normal(0, 0.35)
        lat = rp["lat"] + RNG.normal(0, 0.3)
        qps = rp["qps"] + RNG.normal(0, 0.3)
        sess = rp["sess"] + RNG.normal(0, 0.3)
        mem = -0.5 + mem_drift_per_step * i + RNG.normal(0, 0.25)
        hit = RNG.normal(0, 0.2)
        rows.append([ts, cpu, io, lat, mem, sess, hit, qps])

    df = pd.DataFrame(rows, columns=["timestamp"] + METRICS)

    label_rows = []
    for ev in EVENTS:
        t_start = ts0 + timedelta(hours=ev["start_hour"])
        pad = timedelta(minutes=ev["pad_minutes"])
        inj = timedelta(minutes=ev["injection_minutes"])
        windows = {
            "baseline": (t_start - pad, t_start),
            "injection": (t_start, t_start + inj),
            "recovery": (t_start + inj, t_start + inj + pad),
        }
        for phase, (ws, we) in windows.items():
            label_rows.append([ev["event_id"], ev["anomaly_type"], phase,
                                ws.strftime("%Y-%m-%d %H:%M:%S"),
                                we.strftime("%Y-%m-%d %H:%M:%S")])
            mask = (df["timestamp"] >= ws) & (df["timestamp"] < we)
            idx = df.index[mask]
            if len(idx) == 0:
                continue
            if phase == "injection":
                ramp = np.linspace(0, 1, len(idx))
                shape = np.minimum(1.0, ramp / 0.2)  # 前 20% 陡升，之后维持高位
                for metric, magnitude in ev["effect"].items():
                    df.loc[idx, metric] = df.loc[idx, metric] + magnitude * shape
            elif phase == "recovery":
                decay = np.linspace(1, 0, len(idx))
                for metric, magnitude in ev["effect"].items():
                    df.loc[idx, metric] = df.loc[idx, metric] + magnitude * 0.3 * decay

    labels_df = pd.DataFrame(label_rows, columns=[
        "event_id", "anomaly_type", "phase", "start_timestamp", "end_timestamp"])
    return df, labels_df


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.normpath(os.path.join(here, ".."))
    out_dir = os.path.join(root, "inputs")
    os.makedirs(out_dir, exist_ok=True)

    df, labels_df = generate()
    df_path = os.path.join(out_dir, "synthetic_mixed_workload_week5.csv")
    lb_path = os.path.join(out_dir, "synthetic_anomaly_labels_week5.csv")
    df.to_csv(df_path, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d %H:%M:%S")
    labels_df.to_csv(lb_path, index=False, encoding="utf-8-sig")

    print("已生成 (SYNTHETIC，非真实数据，Wu 提供真实数据后应替换重跑):")
    print("  %s  (%d 行)" % (os.path.relpath(df_path, root), len(df)))
    print("  %s  (%d 条事件窗口)" % (os.path.relpath(lb_path, root), len(labels_df)))


if __name__ == "__main__":
    main()
