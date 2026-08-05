# -*- coding: utf-8 -*-
"""
资源瓶颈预警 + 自然语言容量规划报告生成
==========================================
瓶颈预警：给定预测结果与每个指标的阈值，找到预测序列中第一次越过阈值的
时间点，输出建议的扩容时间点（提前 expansion_lead_hours 小时）。

容量规划报告：**本地模板/规则生成**，不依赖外部大模型调用（做法与
`b1_b2/code/scripts/week6/generate_tuning_advice_v1.py` 一致：本地模板
生成、结果可复现、可安全提交）。预留 `llm_client` 接口：后续要接入真实
开源大模型（如本地 Ollama / HuggingFace pipeline）时，只需实现
`llm_client.generate(...)` 并传入，不需要改这里的报告结构和调用方代码。
"""
from datetime import datetime

METRIC_NAME_CN = {
    "cpu_usage": "CPU 使用率", "memory_usage": "内存使用率", "io_wait": "IO 等待",
    "latency_ms": "平均延迟", "qps": "QPS", "ob_active_session_num": "活跃会话数",
    "ob_plan_cache_hit_rate": "执行计划缓存命中率",
}


def detect_bottlenecks(forecast_rows, thresholds, expansion_lead_hours=2):
    """forecast_rows: list[dict]，每个 dict 至少含
    metric_name / forecast_value / forecast_timestamp / horizon_type。
    thresholds: {metric_name: threshold_or_None}。
    返回按指标分组、每个指标预测序列里第一次越限的记录列表。
    """
    warnings = []
    by_metric = {}
    for r in forecast_rows:
        by_metric.setdefault(r["metric_name"], []).append(r)
    for metric, rows in by_metric.items():
        th = thresholds.get(metric)
        if th is None:
            continue
        rows_sorted = sorted(rows, key=lambda r: r["forecast_timestamp"])
        breach = next((r for r in rows_sorted if r["forecast_value"] >= th), None)
        if breach is None:
            continue
        breach_ts = datetime.strptime(breach["forecast_timestamp"], "%Y-%m-%d %H:%M:%S")
        suggested_ts = datetime.fromtimestamp(breach_ts.timestamp() - expansion_lead_hours * 3600)
        warnings.append({
            "metric_name": metric,
            "threshold": th,
            "predicted_breach_timestamp": breach["forecast_timestamp"],
            "predicted_breach_value": breach["forecast_value"],
            "horizon_type": breach["horizon_type"],
            "suggested_expansion_timestamp": suggested_ts.strftime("%Y-%m-%d %H:%M:%S"),
        })
    return warnings


def _trend_word(delta):
    if delta > 0.15:
        return "明显上升"
    if delta > 0.03:
        return "小幅上升"
    if delta < -0.15:
        return "明显下降"
    if delta < -0.03:
        return "小幅下降"
    return "基本平稳"


def generate_capacity_report(exp_id, dataset_label, metric_summaries, warnings,
                              cost_per_unit=1200.0, llm_client=None):
    """metric_summaries: list[dict(metric_name, last_value, horizon_24h_mean,
    horizon_7d_mean, mae, rmse, mae_improve_pct)]"""
    if llm_client is not None:
        return llm_client.generate(exp_id, dataset_label, metric_summaries, warnings)

    lines = []
    lines.append("# 容量规划报告（本地模板生成，非真实大模型推理）\n")
    lines.append("- experiment_id: `%s`　数据集: %s　生成时间: %s\n" %
                  (exp_id, dataset_label, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    lines.append("> 说明：本报告由本地模板规则生成（做法与 `b1_b2` 的 "
                  "`generate_tuning_advice_v1.py` 一致），用于在接入真实开源大模型推理"
                  "服务前，先把“资源趋势 + 扩容建议 + 成本估算”的报告结构和数据链路跑通；"
                  "接入真实 LLM 时只需实现 `llm_client.generate(...)` 并传入，替换本模板即可。\n")

    lines.append("## 1. 资源趋势总结\n")
    for m in metric_summaries:
        delta = m["horizon_24h_mean"] - m["last_value"]
        lines.append("- **%s**：当前水平 %.3f，未来 24h 均值预测 %.3f（%s），"
                      "未来 7d 均值预测 %.3f；回测 MAE=%.4f（较基线 %+.1f%%）。" %
                      (METRIC_NAME_CN.get(m["metric_name"], m["metric_name"]),
                       m["last_value"], m["horizon_24h_mean"], _trend_word(delta),
                       m["horizon_7d_mean"], m["mae"], m.get("mae_improve_pct", 0.0)))
    lines.append("")

    lines.append("## 2. 资源瓶颈预警与扩容建议\n")
    if not warnings:
        lines.append("本轮预测未发现指标越过配置阈值，暂无扩容预警。\n")
    else:
        lines.append("| 指标 | 阈值 | 预计越限时间 | 越限时预测值 | 预测尺度 | 建议扩容时间点 | 预估成本(相对单位) |")
        lines.append("| -- | -- | -- | -- | -- | -- | -- |")
        for w in warnings:
            cost = cost_per_unit * max(0.0, w["predicted_breach_value"] - w["threshold"] + 1.0)
            lines.append("| %s | %.2f | %s | %.3f | %s | %s | %.0f |" %
                          (METRIC_NAME_CN.get(w["metric_name"], w["metric_name"]),
                           w["threshold"], w["predicted_breach_timestamp"],
                           w["predicted_breach_value"], w["horizon_type"],
                           w["suggested_expansion_timestamp"], cost))
        lines.append("\n> 成本估算为线性占位公式（`cost_per_unit x 超限幅度`），"
                      "非真实资源报价；接入真实成本模型后替换该公式即可。\n")

    lines.append("## 3. 结论\n")
    if warnings:
        names = "、".join(METRIC_NAME_CN.get(w["metric_name"], w["metric_name"]) for w in warnings)
        lines.append("建议优先关注并在预警时间点前完成扩容评估：%s。\n" % names)
    else:
        lines.append("当前预测窗口内资源水位稳定，建议保持常规巡检节奏。\n")

    return "\n".join(lines)
