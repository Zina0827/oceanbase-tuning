# A1/A2/A3 三子模块技术方案说明

## 1. A组整体目标
A组负责构建 OceanBase 智能运维中的异常检测与根因定位链路。整体目标是将 OceanBase 运行指标、系统表数据和基准测试负载数据转化为可用于异常检测和根因分析的标准化时间序列数据。

整体链路如下：

`Prometheus 指标 + 系统表数据 + BenchmarkSQL 日志 → A1 数据采集与预处理 → A2 多维时序异常检测 → A3 根因定位与解释 → B/C组联动`

## 2. A1 数据采集与预处理模块

### 2.1 输入
- Prometheus 监控指标；
- v$sysstat、v$session、v$sql、v$lock 等系统表；
- BenchmarkSQL/TPC-C 运行日志；
- 异常注入标签表。

### 2.2 核心处理流程
1. 多源数据抽取；
2. timestamp 统一；
3. 统一采样粒度；
4. 缺失值填充；
5. 异常值标记与截尾；
6. 标准化/归一化；
7. 输出模型可用的 wide-format 多维时间序列矩阵。

### 2.3 输出
- `normal_features.csv`；
- `system_table_features.csv`；
- `data_schema.yaml`。

### 2.4 技术难点
- Prometheus 指标和系统表时间粒度不一致；
- 部分指标存在缺失或采集不稳定；
- 计数类、状态类、使用率类指标需要不同聚合方式。

## 3. A2 多维时序异常检测模块

### 3.1 输入
A1 输出的多维标准化时间序列特征矩阵。

### 3.2 模型路线
A2 分三阶段推进：

1. 规则阈值 baseline：用于快速验证；
2. 传统模型 baseline：Isolation Forest / LOF；
3. 深度时序模型：Transformer AutoEncoder / AnomalyTransformer-inspired model。

### 3.3 当前推荐实现
短期先采用 Transformer AutoEncoder baseline：

- 输入：滑动窗口内的多维指标；
- 模型：Transformer Encoder；
- 输出：重构误差；
- 异常分数：窗口级 reconstruction error；
- 阈值：基于正常数据分位数设定。

### 3.4 输出
- `anomaly_scores.csv`；
- `anomaly_label`；
- 检测准确率、召回率、F1 等指标。

### 3.5 技术难点
- 异常样本较少；
- 阈值选择影响准确率；
- 多指标异常需要区分主因和伴随波动。

## 4. A3 根因定位与可解释性模块

### 4.1 输入
- A2 输出的异常时间点和异常分数；
- A1 输出的多维指标矩阵；
- SQL、Session、Wait Event 等系统表明细。

### 4.2 方法设计
短期采用指标贡献度排序：

1. 识别异常窗口；
2. 计算各指标相对正常窗口的偏离度；
3. 计算指标与异常分数的相关性；
4. 结合指标类别进行根因候选排序；
5. 输出 Top-K root cause metrics。

后续可扩展为指标因果图：

- 节点：CPU、Memory、QPS、Latency、Session、Wait Event、SQL 指标等；
- 边：指标相关性或因果方向；
- 输出：异常传播路径和根因排序。

### 4.3 输出
- `root_cause_ranking.csv`；
- 根因指标 Top-K；
- 可解释性摘要。

## 5. 跨组接口
A组主要向 B、C 组交付：

- A1 标准化时序特征，用于 B3 容量预测；
- A2 异常分数和标签，用于 B组参数调优效果反馈；
- A3 根因候选指标，用于 B组参数选择和 C组容量风险分析。

## 6. 当前落地计划
- Week 4：完成 A1/A2 baseline 和 A3 框架；
- Week 5：接入真实异常注入样本，评估准确率和召回率；
- Week 6：完善根因定位和跨组联调。
