# A3 -> B1/B2 异常事件接口 v0.1

## 目标

将 A2 异常检测分数与 A3 根因排序结果转换为 B1/B2 可消费的异常触发调优事件。

## 生成脚本

```bash
python3 a_group/code/scripts/convert_a3_to_b1_b2_event.py
```

## 输入

```text
a_group/results/week4/a2_anomaly_detection/anomaly_scores_tpcc_10w_sample.csv
a_group/results/week4/a3_root_cause/root_cause_ranking_tpcc_10w_sample.csv
```

## 输出

```text
a_group/interfaces/week6/anomaly_event_tpcc_10w_sample.json
```

## 字段

| 字段 | 含义 |
|---|---|
| `anomaly_id` | A 组生成的异常事件 ID |
| `timestamp` | 异常发生时间 |
| `workload_type` | 负载类型，当前样例为 `oltp` |
| `anomaly_type` | 根据 Top root cause 映射的异常类型 |
| `severity` | 根据 anomaly_score 分位数得到的异常等级 |
| `anomaly_score` | A2 reconstruction error |
| `root_cause_metrics` | A3 Top-K 根因指标、得分、置信度、影响范围 |
| `affected_scope` | 影响范围集合 |
| `suggested_direction` | 建议 B1/B2 触发安全调优 |
| `data_status` | 当前数据状态 |

## 当前限制

当前事件来自 A 组 Week4 模拟样例，主要用于跨组接口验证。它不是 24 小时真实 OceanBase 监控数据，也没有人工异常标签支撑正式 Precision/Recall/F1。
