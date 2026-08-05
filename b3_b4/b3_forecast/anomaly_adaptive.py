# -*- coding: utf-8 -*-
"""
异常场景自适应机制
====================
在"最近观测窗口"检测到明显偏离（z-score 超阈值）时，认为当前处于异常
波动状态，预测模式从"训练好的周期模型递归外推"切换为"稳健兜底预测"：

  - 训练模型在异常还在输入窗口内时，容易把异常点当成新的正常水平继续
    递归外推，导致异常之后误差被放大（"越滚越偏"）。
  - 稳健兜底预测改用最近窗口中位数 -> 长期均值的指数回归，更快回到历史
    正常水平，代价是放弃对短期尖峰形态的拟合。
  - 同时把置信区间乘子从 1.96 放大到 3.0，如实反映此时预测不确定性更高，
    而不是继续给出一个"虚假自信"的窄置信区间。

两种模式孰优孰劣不是先验假设，而是在 run_b3.py 里用异常事件前后的真实
（本轮为 synthetic）观测值回测出来的，见 outputs 目录下的
anomaly_adaptive_eval_*.md。
"""
import numpy as np

ROBUST_BAND_MULTIPLIER = 3.0
NORMAL_BAND_MULTIPLIER = 1.96


def detect_recent_anomaly(series, lookback=30, recent=5, z_threshold=3.0):
    """用最近 recent 个点相对之前 lookback 个点的 z-score 判断是否处于异常状态。

    返回 (is_anomaly, score)。
    """
    series = np.asarray(series, dtype=float)
    if len(series) < lookback + recent:
        return False, 0.0
    hist = series[-(lookback + recent):-recent]
    tail = series[-recent:]
    sd = max(float(hist.std()), 1e-6)
    z = (tail - float(hist.mean())) / sd
    score = float(np.max(np.abs(z)))
    return score >= z_threshold, score


def robust_fallback_forecast(series, n_steps, lookback=60):
    """异常模式下的稳健预测：中位数 -> 长期均值的指数回归，比继续外推更保守。"""
    series = np.asarray(series, dtype=float)
    win = series[-lookback:] if len(series) >= lookback else series
    base = float(np.median(win))
    long_win = series[-lookback * 3:] if len(series) >= lookback * 3 else series
    long_mean = float(np.mean(long_win))
    steps = np.arange(1, n_steps + 1)
    revert = np.exp(-steps / max(1.0, lookback / 2.0))
    return base * revert + long_mean * (1.0 - revert)
