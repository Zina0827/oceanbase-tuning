# A组 Week6 异常检测与根因定位系统终版迭代报告

## 1. 目标

本轮补齐 A 组终版能力：异常检测阈值优化、注意力式指标贡献度、基于因果图的根因传播路径、10 类常见异常场景覆盖、自然语言诊断报告，以及 A 组到 B1/B2 的异常触发接口。

## 2. 数据说明

本轮使用可复现 synthetic scenario suite，不冒充生产真实监控数据。

- 场景数：10 类常见异常。
- 时间点：360 个。
- 指标数：12 个。
- ground truth 异常点：60 个。
- 数据状态：`synthetic_scenario_suite_for_final_demo`。

生成脚本：

```bash
python3 a_group/code/scripts/week6/build_anomaly_scenarios.py
```

核心输出：

```text
a_group/results/week6/a1_features_anomaly_scenario_suite.csv
a_group/results/week6/a2_anomaly_scores_scenario_suite.csv
a_group/results/week6/anomaly_scenario_catalog_week6.csv
a_group/results/week6/a2_threshold_attention_summary_v1.json
```

## 3. 覆盖的 10 类异常场景

| scenario_id | anomaly_type | 主要根因指标 |
|---|---|---|
| S01 | cpu_saturation | cpu_usage / thread_queue_len / tenant_cpu_wait_ms |
| S02 | io_wait_spike | io_wait / clog_sync_latency_ms |
| S03 | memory_pressure | memory_usage / ob_active_session_num |
| S04 | network_partition | network_rtt_ms / qps |
| S05 | plan_cache_miss | ob_plan_cache_hit_rate / cpu_usage |
| S06 | active_session_surge | ob_active_session_num / thread_queue_len |
| S07 | disk_usage_high | disk_usage / io_wait |
| S08 | qps_drop | qps / ob_active_session_num |
| S09 | metric_missing | memory_usage / io_wait / network_rtt_ms |
| S10 | mixed_high_load | cpu_usage / io_wait / ob_active_session_num |

## 4. A2 异常检测优化

本轮补充了阈值策略和注意力式贡献度输出。

- 阈值策略：rolling robust MAD threshold。
- 检测分数：多指标 robust z-score 聚合。
- attention 输出：每个异常点输出 Top 指标贡献权重 JSON。
- 当前演示结果：Precision 1.0、Recall 1.0、F1 1.0。

注意：该 F1 来自可控场景生成数据，只能说明链路可复现，不代表生产泛化能力。

## 5. A3 因果图根因推理

脚本：

```bash
python3 a_group/code/scripts/week6/causal_root_cause_v1.py
```

核心输出：

```text
a_group/results/week6/a3_causal_root_cause_paths_v1.csv
a_group/interfaces/week6/anomaly_event_realistic_scenario_week6.json
```

方法：

- 使用预定义 OceanBase 运行状态因果图。
- 从 A2 attention Top 指标中选择根因候选。
- 对每个根因候选输出传播路径，例如：

```text
cpu_usage -> latency_ms
tenant_cpu_wait_ms -> latency_ms
thread_queue_len -> latency_ms
```

当前示例事件：

- anomaly_id：`a_group_20260805_092100`
- anomaly_type：`cpu_saturation`
- Top 根因：`cpu_usage`、`tenant_cpu_wait_ms`、`thread_queue_len`
- 影响范围：CPU 调度、租户 CPU 配额、线程调度、SQL 执行、吞吐

## 6. 自然语言诊断报告

脚本：

```bash
python3 a_group/code/scripts/week6/generate_diagnosis_report_v1.py --provider ollama --model qwen2.5:0.5b
```

输出：

```text
a_group/results/week6/a_group_diagnosis_report_v1.json
a_group/docs/week6/a_group_diagnosis_report_v1.md
```

当前已通过本机 Ollama 调用开源模型 `qwen2.5:0.5b`，并加入安全后处理。报告包含：

- 异常描述。
- 根因分析。
- 可追溯 causal_path。
- 影响范围。
- 处置建议。
- B1/B2 安全调优触发与回滚验证要求。

## 7. 当前限制

- 当前数据是 synthetic scenario suite，不是 24 小时真实 Prometheus/OBAgent 监控数据。
- 因果图是领域知识预定义 v1，不是从真实故障数据中自动学习得到。
- attention 是指标贡献权重，不等同于完整 Transformer 内部 attention 可解释性。
- 10 类异常可以覆盖演示与接口验证，但仍需要真实高负载、网络分区、节点故障注入验证生产可靠性。

