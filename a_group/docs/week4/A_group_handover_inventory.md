# A组当前已有产物交接说明 v0.1

## 1. A 组代码目录

代码目录位于：

```text
code/
```

主要模块：

```text
code/src/a1/preprocess.py
code/src/a2/model.py
code/src/a2/train_infer.py
code/src/a2/dataset.py
code/src/a3/root_cause.py
code/scripts/run_a1_preprocess.py
code/scripts/run_a2_train.py
code/scripts/run_a2_infer.py
code/scripts/run_a3_rca.py
code/scripts/make_sample_data.py
```

| 模块 | 文件 | 说明 |
|---|---|---|
| A1 | `src/a1/preprocess.py` | 数据预处理工具类 |
| A1 | `scripts/run_a1_preprocess.py` | A1 执行入口 |
| A2 | `src/a2/model.py` | Transformer AutoEncoder baseline |
| A2 | `src/a2/train_infer.py` | 训练与推理逻辑 |
| A2 | `scripts/run_a2_train.py` | A2 训练入口 |
| A2 | `scripts/run_a2_infer.py` | A2 推理入口 |
| A3 | `src/a3/root_cause.py` | 根因排序算法 |
| A3 | `scripts/run_a3_rca.py` | A3 执行入口 |

## 2. A1 预处理后的数据

文件：

```text
deliverables/a1_preprocessed/normal_features_tpcc_10w_sample.csv
docs/data_schema.yaml
README_dataset.md
```

字段：

```text
timestamp
cpu_usage
memory_usage
io_wait
qps
latency_ms
ob_active_session_num
ob_plan_cache_hit_rate
```

数据来源说明：当前这一版是 **模拟数据**，不是 Prometheus、OceanBase 系统表或 BenchmarkSQL 真实采集结果。

具体来源：

```text
scripts/make_sample_data.py
→ data/raw/sample_metrics.csv
→ scripts/run_a1_preprocess.py
→ normal_features_tpcc_10w_sample.csv
```

用途：给 Huang 的 B3 容量预测模块验证 A1 输出格式；给 A2 异常检测模块作为输入；用于 A1→A2→A3 最小闭环联调。

## 3. A2 异常检测结果

文件：

```text
deliverables/a2_anomaly_detection/anomaly_scores_tpcc_10w_sample.csv
deliverables/a2_anomaly_detection/a2_baseline.pt
deliverables/a2_anomaly_detection/a2_train_report.json
```

A2 当前算法：Transformer AutoEncoder baseline。

异常分数：

```text
anomaly_score = reconstruction error
```

异常阈值：

```text
threshold = anomaly_score 的 0.995 分位数
```

`anomaly_label` 说明：

```text
anomaly_label = 1 表示 anomaly_score >= threshold
anomaly_label = 0 表示 anomaly_score < threshold
```

注意：当前 `anomaly_label` 是规则生成，不是真实人工标注。

## 4. A3 根因定位结果

文件：

```text
deliverables/a3_root_cause/root_cause_ranking_tpcc_10w_sample.csv
```

A3 当前算法：

```text
root_cause_score = 指标偏离度 × (1 + 指标与 anomaly_score 的相关性)
```

排序逻辑：

1. 取 A2 中 `anomaly_label = 1` 的异常时间点；
2. 对每个指标计算该时间点相对整体均值/标准差的偏离程度；
3. 计算每个指标与 `anomaly_score` 的相关性；
4. 综合打分并输出 Top-K root cause metrics。

字段含义：

| 字段 | 说明 |
|---|---|
| `anomaly_time` | 异常时间点 |
| `metric_name` | 候选根因指标 |
| `root_cause_score` | 根因得分 |
| `rank` | 当前异常时间点下的排序 |

## 5. 监控链路配置

当前交付包中 **没有完整整理监控链路配置文件和截图**。

已有环境事实：已搭建 OceanBase Docker 单机环境；已配置 OBAgent；已接入 Prometheus；已接入 Grafana；Prometheus targets 曾验证 UP；Grafana 能看到 OceanBase 指标。

但以下材料还需要补充整理：

```text
Prometheus 配置文件
Grafana dashboard JSON 或截图
OBAgent 配置说明
Docker compose 文件
Prometheus targets UP 截图或日志
Grafana 指标截图
```

## 6. 接口对齐材料

当前已有的 A3 输出格式：

```text
anomaly_time,metric_name,root_cause_score,rank
```

建议后续扩展为 B1/B2 可消费的 anomaly event 格式：

```text
event_id
timestamp
anomaly_type
severity
anomaly_score
root_cause_metric
root_cause_rank
confidence
affected_metrics
status
```

当前字段状态：

| 字段 | 当前是否已有 | 说明 |
|---|---|---|
| `timestamp` / `anomaly_time` | 有 | A2/A3 输出中已有 |
| `metric` / `metric_name` | 有 | A3 输出中已有 |
| `root_cause` | 部分有 | 当前通过 `metric_name` 表示候选根因指标 |
| `confidence` | 暂无 | 可由 root_cause_score 归一化得到 |
| `severity` | 暂无 | 可由 anomaly_score 分位数分层得到 |
| `anomaly_score` | 有 | A2 输出中已有 |
| `anomaly_label` | 有 | A2 输出中已有 |

与 B3/B4 对齐情况：A1 输出字段已可供 B3 做读取、窗口切分和特征输入测试；A2/A3 输出目前还只是 A 组内部 baseline，尚未正式与 B1/B2/B4 完成最终字段对齐；跨组接口文档已有 v0.1 初稿，后续需要根据联调结果修订。

## 7. 当前结论和限制

### 已完成

1. A1 预处理代码初版；
2. A1 输出样本数据；
3. A2 Transformer AutoEncoder baseline；
4. A2 训练/推理链路；
5. A3 根因排序 baseline；
6. A1→A2→A3 最小闭环；
7. 初版字段说明和交付文档。

### 当前还不是正式完成的部分

1. 当前样本不是 24h 真实 OceanBase 实验数据；
2. 尚未接入真实 Prometheus/OceanBase 系统表采集数据；
3. 尚未基于真实异常注入样本计算 Precision / Recall / F1；
4. A2 尚未替换为完整 AnomalyTransformer；
5. A3 尚未实现完整因果图构建与因果推断；
6. 监控链路配置和截图尚未整理进交付包；
7. 与 B1/B2/B3/B4 的最终接口字段仍需联调确认。
