# A Group Week4 Handover v0.1

## 1. 交付范围

本交付包整理 A组 Wu 目前已有的 Week4 baseline 产物，覆盖：

- A1 数据预处理脚本与预处理后样本数据；
- A2 异常检测训练 / 推理脚本、模型权重和检测结果；
- A3 根因定位脚本与根因排序结果；
- 当前接口说明、字段说明、限制说明。

## 2. 当前数据来源说明

当前 `normal_features_tpcc_10w_sample.csv` 是 **接口联调用模拟数据**，由 `scripts/make_sample_data.py` 生成后经过 A1 预处理得到。

它不是最终 24 小时真实 OceanBase 实验数据。

当前样本主要用于验证：

1. A1 输出格式是否能被 B3 容量预测模块读取；
2. A2 是否能消费 A1 输出并生成 `anomaly_score`；
3. A3 是否能消费 A2 输出并生成 Top-K 根因排序；
4. A 组内部 A1→A2→A3 数据链路是否跑通。

最终正式数据应替换为：

- OceanBase + BenchmarkSQL/TPC-C 正常负载；
- Prometheus/OBAgent 监控指标；
- OceanBase 系统表，如 v$sysstat、v$session、v$sql、v$lock；
- BenchmarkSQL 测试日志。

## 3. 当前结果摘要

### A1

A1 已完成：long format → wide format、时间粒度对齐、缺失值填充、异常值截尾、z-score 标准化。

输出文件：

```text
deliverables/a1_preprocessed/normal_features_tpcc_10w_sample.csv
```

### A2

A2 当前 baseline 为 Transformer AutoEncoder，使用 reconstruction error 作为 anomaly_score，使用分位数阈值生成 anomaly_label。

注意：loss 下降表示模型训练链路正常收敛，但不等同于最终异常检测准确率。

输出文件：

```text
deliverables/a2_anomaly_detection/anomaly_scores_tpcc_10w_sample.csv
deliverables/a2_anomaly_detection/a2_baseline.pt
deliverables/a2_anomaly_detection/a2_train_report.json
```

### A3

A3 当前 baseline 接收 A2 的异常时间点，计算各指标相对正常分布的偏离度，并结合指标与 anomaly_score 的相关性输出 Top-K root cause metrics。

输出文件：

```text
deliverables/a3_root_cause/root_cause_ranking_tpcc_10w_sample.csv
```

## 4. 当前限制

1. 当前数据是模拟数据，不是正式 OceanBase 真实监控数据；
2. 当前 A2 使用的是 Transformer AutoEncoder baseline，不是完整 AnomalyTransformer；
3. 当前 anomaly_label 是按 anomaly_score 分位数阈值自动生成，不是真实人工标注；
4. 当前 A3 是基于偏离度与相关性的根因排序 baseline，还没有完整因果图推断；
5. 当前缺少正式 Precision / Recall / F1 评估；
6. 监控链路截图、Grafana Dashboard JSON、Prometheus targets 截图还未整理进本交付包。
