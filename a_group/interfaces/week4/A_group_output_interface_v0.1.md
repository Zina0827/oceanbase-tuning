# A组输出接口说明 v0.1

## 1. A1 → B3 / A2

文件：

```text
normal_features_tpcc_10w_sample.csv
```

格式：

```text
timestamp,cpu_usage,memory_usage,io_wait,qps,latency_ms,ob_active_session_num,ob_plan_cache_hit_rate
```

说明：

- `timestamp`：统一采样时间点；
- 其他字段：标准化后的多维监控指标；
- 当前供 B3 做容量预测输入格式验证；
- 当前供 A2 做异常检测输入。

## 2. A2 → A3 / B组

文件：

```text
anomaly_scores_tpcc_10w_sample.csv
```

格式：

```text
timestamp,anomaly_score,anomaly_label
```

说明：

- `anomaly_score`：重构误差；
- `anomaly_label`：基于阈值自动生成；
- 当前阈值采用 0.995 分位数；
- 当前不是人工真实标签。

## 3. A3 → B1/B2 建议接口

当前文件：

```text
root_cause_ranking_tpcc_10w_sample.csv
```

当前格式：

```text
anomaly_time,metric_name,root_cause_score,rank
```

建议下一版扩展：

```text
event_id,timestamp,anomaly_score,severity,root_cause_metric,root_cause_score,confidence,affected_metrics,status
```

## 4. 当前对齐状态

- A1→B3：已有 v0.1 样本，可用于 B3 数据读取和时间窗口切分；
- A2→A3：已跑通；
- A3→B1/B2：当前仅有 root cause ranking，建议下一版扩展为 anomaly event；
- B3/B4 最终字段仍需联调后确认。
