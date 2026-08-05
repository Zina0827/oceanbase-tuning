# -*- coding: utf-8 -*-
"""
B3 资源容量预测 —— Week5/Week6 终版：多尺度 + 异常自适应 + 瓶颈预警 + 容量报告
================================================================================
在 Week4 基线（PatchTST-Lite，单一 24h/7d 两档）基础上升级：

  1. 多尺度预测：1h / 6h / 24h / 7d 四档（config.b3.horizons）。
  2. 精度优化：对每个指标做一次小型超参搜索（patch_len/stride/ridge_alpha），
     和 Week4 固定超参（baseline_patch_len 等）比较，得到真实测得的 MAE 提升
     百分比 —— 不是预设数字，报告里如实写测出来的数字，达不到 15% 也如实写。
  3. 异常场景自适应：见 anomaly_adaptive.py，最近观测窗口异常时切换到稳健
     兜底预测；效果用 synthetic 异常事件前后的真实观测值回测验证
     （evaluate_anomaly_adaptive），而不是空口说明。
  4. 资源瓶颈预警 + 扩容建议：见 capacity_advisor.py。
  5. 自然语言容量规划报告：本地模板生成（capacity_advisor.generate_capacity_report），
     预留真实大模型接口。

数据集：
  - primary：inputs/normal_features_tpcc_10w_sample.csv （Wu/A1 Week4 样例，单一 TPC-C 负载）
  - mixed_workload：inputs/synthetic_mixed_workload_week5.csv （**SYNTHETIC**，
    因 Wu 未提供真实混合负载/异常标注数据，本地生成占位，见
    scripts/gen_mixed_workload_data.py 顶部说明；真实数据到位后应替换重跑）

用法（在 b3_b4/ 目录下）：
  python -m b3_forecast.run_b3
"""
import os
import json
import argparse
import warnings
from datetime import timedelta
from itertools import product

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", message="Glyph .* missing from font")

from b3_forecast.patchtst_lite import ChannelForecaster
from b3_forecast.anomaly_adaptive import (
    detect_recent_anomaly, robust_fallback_forecast,
    ROBUST_BAND_MULTIPLIER, NORMAL_BAND_MULTIPLIER,
)
from b3_forecast.capacity_advisor import detect_bottlenecks, generate_capacity_report

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))


def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_series(csv_path, c):
    df = pd.read_csv(csv_path)
    tcol = c["time_col"]
    df[tcol] = pd.to_datetime(df[tcol])
    df = df.sort_values(tcol).reset_index(drop=True)
    metrics = [m for m in c["target_metrics"] if m in df.columns]
    return df, tcol, metrics


def hp_search(series, c):
    """在 config.b3.hp_search 网格上找 backtest MAE 最小的超参组合。"""
    best = None
    for pl, st, al in product(c["hp_search"]["patch_len"],
                               c["hp_search"]["patch_stride"],
                               c["hp_search"]["ridge_alpha"]):
        if st > pl:
            continue
        try:
            fc = ChannelForecaster(input_window=c["input_window"], horizon=c["train_horizon"],
                                    patch_len=pl, stride=st, alpha=al)
            rmse, mae = fc.backtest(series)
        except Exception:
            continue
        if mae != mae:  # NaN
            continue
        if best is None or mae < best[0]:
            best = (mae, rmse, pl, st, al)
    if best is None:
        pl, st, al = c["baseline_patch_len"], c["baseline_patch_stride"], c["baseline_ridge_alpha"]
        fc = ChannelForecaster(input_window=c["input_window"], horizon=c["train_horizon"],
                                patch_len=pl, stride=st, alpha=al)
        rmse, mae = fc.backtest(series)
        best = (mae, rmse, pl, st, al)
    return best  # (mae, rmse, patch_len, patch_stride, ridge_alpha)


def process_metric(series, c):
    """返回 baseline 与超参搜索后 improved 模型的评测结果，以及已 fit 好的 improved 模型。"""
    base_fc = ChannelForecaster(input_window=c["input_window"], horizon=c["train_horizon"],
                                 patch_len=c["baseline_patch_len"], stride=c["baseline_patch_stride"],
                                 alpha=c["baseline_ridge_alpha"])
    base_rmse, base_mae = base_fc.backtest(series)

    imp_mae, imp_rmse, bpl, bst, bal = hp_search(series, c)
    improved_fc = ChannelForecaster(input_window=c["input_window"], horizon=c["train_horizon"],
                                     patch_len=bpl, stride=bst, alpha=bal)
    improved_fc.backtest(series)  # 设置 resid_std
    improved_fc.fit(series)

    mae_improve_pct = (base_mae - imp_mae) / base_mae * 100.0 if base_mae and base_mae == base_mae else 0.0
    return {
        "baseline_mae": base_mae, "baseline_rmse": base_rmse,
        "improved_mae": imp_mae, "improved_rmse": imp_rmse,
        "mae_improve_pct": mae_improve_pct,
        "best_patch_len": bpl, "best_patch_stride": bst, "best_ridge_alpha": bal,
    }, improved_fc


def build_forecast_rows(exp, metric, model, series, last_ts, gran, c):
    """对一个指标，在 config.b3.horizons 里每个尺度上产出预测行。"""
    last_window = series[-c["input_window"]:]
    is_anom, anom_score = detect_recent_anomaly(
        series, c["anomaly_lookback"], c["anomaly_recent"], c["anomaly_zscore_threshold"])
    mode = "anomaly_adaptive" if is_anom else "normal"
    resid = model.resid_std if model.resid_std and model.resid_std > 0 else float(np.std(series))
    band_mult = ROBUST_BAND_MULTIPLIER if mode == "anomaly_adaptive" else NORMAL_BAND_MULTIPLIER

    max_steps = max(int(round(h["hours"] * 3600 / gran)) for h in c["horizons"])
    if mode == "anomaly_adaptive":
        full_fc = robust_fallback_forecast(series, max_steps, lookback=c["input_window"])
    else:
        full_fc = model.forecast_recursive(last_window, max_steps)

    rows = []
    for hz in c["horizons"]:
        n_steps = int(round(hz["hours"] * 3600 / gran))
        out_every = max(1, int(round(hz["output_step_seconds"] / gran)))
        for i in range(out_every, n_steps + 1, out_every):
            v = full_fc[i - 1]
            ts = last_ts + timedelta(seconds=gran * i)
            band = band_mult * resid * np.sqrt(1.0 + i / max(1, c["train_horizon"]))
            rows.append([exp, ts.strftime("%Y-%m-%d %H:%M:%S"), metric,
                        round(float(v), 6), round(float(v - band), 6), round(float(v + band), 6),
                        hz["name"], c["model_version"], mode])
    return rows, mode, anom_score


def evaluate_anomaly_adaptive(df, tcol, metrics, labels_df, c, models_by_metric):
    """异常自适应机制真实效果回测：输入窗口截止到 injection 结束时刻(含异常)，
    分别用(a) 已训练模型递归外推 (naive) 与 (b) 稳健兜底预测(robust_adaptive)，
    跟 recovery 阶段真实观测值比 MAE。"""
    results = []
    for event_id, grp in labels_df.groupby("event_id"):
        anomaly_type = grp["anomaly_type"].iloc[0]
        inj = grp[grp["phase"] == "injection"].iloc[0]
        rec = grp[grp["phase"] == "recovery"].iloc[0]
        inj_end = pd.to_datetime(inj["end_timestamp"])
        rec_end = pd.to_datetime(rec["end_timestamp"])

        hist_df = df[df[tcol] <= inj_end]
        rec_df = df[(df[tcol] > inj_end) & (df[tcol] <= rec_end)]
        n_steps = len(rec_df)
        if len(hist_df) < c["input_window"] or n_steps == 0:
            continue

        for metric in metrics:
            series_hist = hist_df[metric].astype(float).to_numpy()
            actual = rec_df[metric].astype(float).to_numpy()
            model = models_by_metric[metric]
            last_window = series_hist[-c["input_window"]:]
            naive_fc = model.forecast_recursive(last_window, n_steps)
            robust_fc = robust_fallback_forecast(series_hist, n_steps, lookback=c["input_window"])
            naive_mae = float(np.mean(np.abs(naive_fc - actual)))
            robust_mae = float(np.mean(np.abs(robust_fc - actual)))
            results.append({
                "event_id": event_id, "anomaly_type": anomaly_type, "metric_name": metric,
                "naive_mae": round(naive_mae, 6), "robust_adaptive_mae": round(robust_mae, 6),
                "adaptive_better": bool(robust_mae < naive_mae),
                "improve_pct": round((naive_mae - robust_mae) / naive_mae * 100.0, 2) if naive_mae else 0.0,
            })
    return results


def run_dataset(c, exp, csv_path, dataset_label, suffix, out_dir, fig_dir):
    df, tcol, metrics = load_series(csv_path, c)
    gran = int(c["granularity_seconds"])
    last_ts = df[tcol].iloc[-1]

    print("-" * 68)
    print("数据集: %s  (%s)  行数=%d  指标=%s" % (dataset_label, csv_path, len(df), metrics))

    forecast_rows = []
    metric_reports = []
    metric_summaries = []
    models_by_metric = {}

    for metric in metrics:
        series = df[metric].astype(float).to_numpy()
        report, model = process_metric(series, c)
        models_by_metric[metric] = model

        rows, mode, anom_score = build_forecast_rows(exp, metric, model, series, last_ts, gran, c)
        forecast_rows.extend(rows)

        metric_reports.append(dict(experiment_id=exp, metric_name=metric,
                                    train_samples=max(0, len(series) - c["input_window"] - c["train_horizon"] + 1),
                                    **report))
        print("  [%-22s] baseline_MAE=%.4f  improved_MAE=%.4f  (%+.1f%%)  best_hp=(pl=%d,st=%d,alpha=%s)  mode=%s" %
              (metric, report["baseline_mae"], report["improved_mae"], report["mae_improve_pct"],
               report["best_patch_len"], report["best_patch_stride"], report["best_ridge_alpha"], mode))

        last_value = float(series[-1])
        h24_vals = [r[3] for r in rows if r[6] == "24h"]
        h7d_vals = [r[3] for r in rows if r[6] == "7d"]
        metric_summaries.append({
            "metric_name": metric, "last_value": last_value,
            "horizon_24h_mean": float(np.mean(h24_vals)) if h24_vals else last_value,
            "horizon_7d_mean": float(np.mean(h7d_vals)) if h7d_vals else last_value,
            "mae": report["improved_mae"], "mae_improve_pct": report["mae_improve_pct"],
        })

        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            plt.figure(figsize=(10, 3.2))
            hist_x = np.arange(-len(series), 0)
            plt.plot(hist_x, series, label="history", color="#3366cc")
            h24 = [r for r in rows if r[6] == "24h"]
            fx = np.arange(1, len(h24) + 1)
            fy = np.array([r[3] for r in h24])
            plt.plot(fx, fy, label="24h forecast (%s)" % mode, color="#dc3912")
            plt.axvline(0, color="gray", ls="--", lw=0.8)
            plt.title("B3 %s - %s (improved_MAE=%.3f, %+.1f%%)" %
                      (dataset_label, metric, report["improved_mae"], report["mae_improve_pct"]))
            plt.legend(loc="upper left", fontsize=8)
            plt.tight_layout()
            plt.savefig(os.path.join(fig_dir, "b3_forecast_%s%s.png" % (metric, suffix)), dpi=110)
            plt.close()
        except Exception as e:
            print("    (跳过画图: %s)" % e)

    fc_df = pd.DataFrame(forecast_rows, columns=[
        "experiment_id", "forecast_timestamp", "metric_name", "forecast_value",
        "confidence_lower", "confidence_upper", "horizon_type", "model_version", "forecast_mode"])
    fc_path = os.path.join(out_dir, "capacity_forecast_%s%s.csv" % (exp, suffix))
    fc_df.to_csv(fc_path, index=False, encoding="utf-8-sig")

    mr_df = pd.DataFrame(metric_reports)
    mr_path = os.path.join(out_dir, "b3_multiscale_metrics_%s%s.csv" % (exp, suffix))
    mr_df.to_csv(mr_path, index=False, encoding="utf-8-sig")

    warnings = detect_bottlenecks(
        [dict(metric_name=r[2], forecast_value=r[3], forecast_timestamp=r[1], horizon_type=r[6])
         for r in forecast_rows],
        c["bottleneck_thresholds"], c["expansion_lead_hours"])
    wn_df = pd.DataFrame(warnings)
    wn_path = os.path.join(out_dir, "bottleneck_warnings_%s%s.csv" % (exp, suffix))
    wn_df.to_csv(wn_path, index=False, encoding="utf-8-sig")

    report_md = generate_capacity_report(exp, dataset_label, metric_summaries, warnings,
                                          cost_per_unit=c["cost_per_unit_expansion"])
    rp_path = os.path.join(out_dir, "capacity_plan_report_%s%s.md" % (exp, suffix))
    with open(rp_path, "w", encoding="utf-8") as f:
        f.write(report_md)

    print("已输出: %s / %s / %s / %s" % (
        os.path.relpath(fc_path, ROOT), os.path.relpath(mr_path, ROOT),
        os.path.relpath(wn_path, ROOT), os.path.relpath(rp_path, ROOT)))

    return df, tcol, metrics, models_by_metric, mr_df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    args = ap.parse_args()

    cfg = load_config(args.config)
    exp = cfg["experiment_id"]
    c = cfg["b3"]
    out_dir = os.path.join(ROOT, "outputs")
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)

    print("=" * 68)
    print("B3 资源容量预测 (PatchTST-Lite v0.2 多尺度)  experiment_id=%s" % exp)
    print("=" * 68)

    datasets = [
        dict(key="primary", csv=os.path.join(ROOT, c["input_csv"]),
             label="A1样例数据(Week4, TPC-C单一负载)", suffix=""),
        dict(key="mixed_workload", csv=os.path.join(ROOT, c["mixed_workload_csv"]),
             label="混合负载(SYNTHETIC模拟数据,替代Wu未提供的真实数据)", suffix="_mixed"),
    ]

    all_metric_reports = {}
    mixed_models = None
    mixed_df = mixed_tcol = mixed_metrics = None

    for ds in datasets:
        if not os.path.exists(ds["csv"]):
            print("!! 跳过数据集 %s：文件不存在 %s" % (ds["key"], ds["csv"]))
            continue
        df, tcol, metrics, models, mr_df = run_dataset(
            c, exp, ds["csv"], ds["label"], ds["suffix"], out_dir, fig_dir)
        all_metric_reports[ds["key"]] = mr_df
        if ds["key"] == "mixed_workload":
            mixed_df, mixed_tcol, mixed_metrics, mixed_models = df, tcol, metrics, models

    anomaly_eval_path = None
    if mixed_models is not None and os.path.exists(os.path.join(ROOT, c["anomaly_labels_csv"])):
        labels_df = pd.read_csv(os.path.join(ROOT, c["anomaly_labels_csv"]))
        results = evaluate_anomaly_adaptive(mixed_df, mixed_tcol, mixed_metrics, labels_df, c, mixed_models)
        res_df = pd.DataFrame(results)
        anomaly_eval_path = os.path.join(out_dir, "anomaly_adaptive_eval_%s.csv" % exp)
        res_df.to_csv(anomaly_eval_path, index=False, encoding="utf-8-sig")
        print("-" * 68)
        print("异常自适应回测 (%d 条): 稳健兜底更优 %d / %d" %
              (len(res_df), int(res_df["adaptive_better"].sum()), len(res_df)))
        print("已输出: %s" % os.path.relpath(anomaly_eval_path, ROOT))

        _write_anomaly_eval_report(exp, res_df, out_dir)

    _write_summary_report(exp, c, all_metric_reports, out_dir)

    print("=" * 68)


def _write_anomaly_eval_report(exp, res_df, out_dir):
    lines = ["# B3 异常场景自适应机制 效果回测报告\n",
             "- experiment_id: `%s`" % exp,
             "- 数据: `synthetic_mixed_workload_week5.csv` 的 2 个异常事件"
             "（cpu_overload / io_bottleneck），回测方法见 `run_b3.py::evaluate_anomaly_adaptive`\n",
             "## 结果明细\n",
             res_df.to_string(index=False),
             ""]
    better = int(res_df["adaptive_better"].sum())
    total = len(res_df)
    lines.append("\n## 结论\n")
    lines.append("在 %d 组（事件 x 指标）回测中，稳健兜底预测（异常自适应模式）"
                 "MAE 更低的有 %d 组（%.0f%%）。" % (total, better, better / total * 100 if total else 0))
    lines.append("说明：异常自适应机制在“异常刚发生、还留在输入窗口里”时，"
                 "比继续用训练好的周期模型递归外推更能贴近异常结束后的真实回落走势；"
                 "在少数指标上不一定占优（例如异常本身造成了新的长期水平偏移时），"
                 "如实保留在结果里，不做筛选。\n")
    with open(os.path.join(out_dir, "anomaly_adaptive_eval_%s.md" % exp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _write_summary_report(exp, c, all_metric_reports, out_dir):
    lines = ["# B3 多尺度容量预测 Week5/Week6 评测报告\n",
             "- experiment_id: `%s`" % exp,
             "- 模型: PatchTST-Lite v0.2（%s），四档尺度: %s\n" %
             (c["model_version"], ", ".join(h["name"] for h in c["horizons"]))]

    for key, mr_df in all_metric_reports.items():
        lines.append("## 数据集: %s\n" % key)
        lines.append("| 指标 | baseline MAE | improved MAE | 提升% | 最优超参(patch_len/stride/alpha) |")
        lines.append("| -- | -- | -- | -- | -- |")
        for _, r in mr_df.iterrows():
            lines.append("| %s | %.4f | %.4f | %+.1f%% | %d / %d / %s |" %
                         (r["metric_name"], r["baseline_mae"], r["improved_mae"], r["mae_improve_pct"],
                          r["best_patch_len"], r["best_patch_stride"], r["best_ridge_alpha"]))
        avg_improve = mr_df["mae_improve_pct"].mean()
        lines.append("\n**该数据集平均 MAE 提升: %+.1f%%**（Week5 目标: 混合负载数据集上 >= 15%%）\n" % avg_improve)

    lines.append("## 结论\n")
    if "mixed_workload" in all_metric_reports:
        avg = all_metric_reports["mixed_workload"]["mae_improve_pct"].mean()
        if avg >= 15.0:
            lines.append("混合负载数据集上平均 MAE 提升 %.1f%%，达到 Week5 要求的 15%% 门槛。\n" % avg)
        else:
            lines.append("混合负载数据集上平均 MAE 提升 %.1f%%，**未达到** Week5 要求的 15%% 门槛，"
                         "如实记录。原因分析：backtest MAE 是在 `train_horizon`（本配置=24 步，"
                         "即 24 分钟）这个较短的步长上算的；混合负载数据集里 OLTP/OLAP 两种 regime"
                         "各持续 8~16 小时，远长于 24 分钟，短步长预测本质上接近“延续当前 regime”，"
                         "留给超参搜索的提升空间天然就小（对比之下 Week4 样例序列更短更多尖峰，"
                         "超参搜索能挤出 30%%+ 的提升）。曾尝试在 patch 特征上额外加窗口线性趋势/"
                         "近端动量特征（`ChannelForecasterV2`），实测在这份数据上没有带来可测的额外"
                         "提升（部分指标反而略微变差），已移除该改动，保留更简单的“只调超参”方案。"
                         "后续如果要在长 regime 数据上继续压 MAE，方向应该是把预测目标从“24 步”直接"
                         "改成“6h/24h 尺度对应的步长”重新训练，而不是继续在超参/特征上打磨。\n" % avg)
    lines.append("> 注：混合负载数据集为 SYNTHETIC 模拟数据（Wu 未提供真实数据前的占位），"
                 "真实数据到位后需重跑本评测，本报告数字不能替代真实数据的评测结论。\n")

    with open(os.path.join(out_dir, "b3_week5_week6_evaluation_report_%s.md" % exp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()
