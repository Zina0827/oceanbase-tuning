# Week5 B1 动态参数影响分析补充报告

## 目标

补齐 Week5 对 B1 的动态化要求：滑动窗口实时更新、按 OLTP/OLAP/MIXED 输出差异化参数权重榜单、参数敏感度高/中/低分级，并把结果回写为 B2 可消费的安全边界增强文件。

## 数据来源

- 静态先验：`b1_b2/results/week4/b1_feature_matrix_real_week4.csv`。
- 安全边界：`b1_b2/interfaces/week5/b1_parameter_safety_boundary.csv`。
- 真实反馈：`b1_b2/results/week5/b2_online_feedback_buffer.csv`，当前 8 条真实闭环 feedback。

## 方法

- 滑动窗口大小：最近 3 条同参数、同负载反馈。
- 动态指标：avg_reward、avg_abs_reward、avg_throughput_gain、avg_p95_latency_change、avg_delta_norm。
- 差异化权重：以 Week4 impact_score 为静态先验，按真实窗口证据对权重进行修正。
- 敏感度分级：综合 workload 最大动态权重和真实 reward 振幅，划分 HIGH/MEDIUM/LOW。

## 结果概览

- 滑动窗口记录：8 条。
- HIGH 敏感参数：2 个。
- MEDIUM 敏感参数：27 个。
- LOW 敏感参数：1 个。

## 各负载 Top5 参数

### OLTP

| rank | parameter | weight | evidence | sensitivity_hint |
|---:|---|---:|---|---|
| 1 | log_disk_utilization_threshold | 0.932 | week4_static_prior | HIGH |
| 2 | log_disk_throttling_maximum_duration | 0.912 | week4_static_prior | MEDIUM |
| 3 | enable_clog_encryption | 0.836667 | week4_static_prior | MEDIUM |
| 4 | log_disk_utilization_limit_threshold | 0.82967 | real_feedback_window | HIGH |
| 5 | log_disk_throttling_percentage | 0.821333 | week4_static_prior | MEDIUM |

### OLAP

| rank | parameter | weight | evidence | sensitivity_hint |
|---:|---|---:|---|---|
| 1 | log_disk_throttling_maximum_duration | 0.876 | week4_static_prior | MEDIUM |
| 2 | log_disk_utilization_threshold | 0.842593 | real_feedback_window | HIGH |
| 3 | log_disk_utilization_limit_threshold | 0.808202 | real_feedback_window | HIGH |
| 4 | vector_index_memory_saving_mode | 0.805733 | week4_static_prior | MEDIUM |
| 5 | memory_chunk_cache_size | 0.804635 | week4_static_prior | MEDIUM |

### MIXED

| rank | parameter | weight | evidence | sensitivity_hint |
|---:|---|---:|---|---|
| 1 | log_disk_utilization_threshold | 0.8744 | week4_static_prior | HIGH |
| 2 | log_disk_throttling_maximum_duration | 0.8544 | week4_static_prior | MEDIUM |
| 3 | enable_clog_encryption | 0.779067 | week4_static_prior | MEDIUM |
| 4 | log_disk_utilization_limit_threshold | 0.764241 | real_feedback_window | HIGH |
| 5 | log_disk_throttling_percentage | 0.763733 | week4_static_prior | MEDIUM |

## 产出文件

- `b1_b2/results/week5/b1_sliding_window_impact_week5.csv`
- `b1_b2/results/week5/b1_workload_specific_weights_week5.csv`
- `b1_b2/results/week5/b1_parameter_sensitivity_levels_week5.csv`
- `b1_b2/interfaces/week5/b1_dynamic_safety_boundary_week5.csv`

## 限制

- 当前真实 feedback 只有 8 条，滑动窗口是可持续更新机制的 v1，不代表统计上稳定的最终结论。
- OLTP/OLAP/MIXED 的负载标签来自 trial plan；底层 workload 仍是本机轻量读写 runner，尚未替换为完整 BenchmarkSQL/TPC-H。
- 未命中真实 feedback 的参数仍主要依赖 Week4 静态先验，报告中用 `week4_static_prior` 标注。
