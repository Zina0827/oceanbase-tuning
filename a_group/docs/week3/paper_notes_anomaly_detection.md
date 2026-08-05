# A组 Week 3 论文精读笔记（三篇）

## 论文 1：Anomaly Transformer: Time Series Anomaly Detection with Association Discrepancy

### 1. 核心问题
传统时序异常检测模型通常只关注点级重构误差或预测误差，但在多维数据库监控场景中，异常往往不是单一指标突变，而是多个指标在时间依赖关系上的异常变化。例如 QPS、Session、Latency、Wait Event、MemStore 可能同时发生联动。

### 2. 核心创新
Anomaly Transformer 的核心思想是利用注意力机制学习时间点之间的关联关系，并通过 association discrepancy 区分正常点与异常点。正常点通常与历史上下文存在稳定关联，而异常点与上下文的关联模式会发生偏离。

### 3. 优点
- 适合多维时间序列异常检测；
- 不依赖大量人工规则；
- 能捕捉长距离时间依赖；
- 对数据库监控中“指标联动异常”有较强适配潜力。

### 4. 局限
- 模型复杂度较高，对数据量和训练稳定性有要求；
- 原始论文更偏通用时序数据，对数据库指标语义没有显式建模；
- 异常分数可解释性有限，需要与根因定位模块结合。

### 5. 适配 OceanBase 的思路
在 OceanBase 场景中，可将 Prometheus 指标和系统表指标组成多维时间序列特征矩阵，例如 CPU、Memory、IO、QPS、Latency、Session、Wait Event、Plan Cache、MemStore 等。A2 模块可以先使用 Transformer AutoEncoder 或 AnomalyTransformer-inspired baseline 作为初始检测器，后续再补充 association discrepancy 机制。A3 模块再基于异常时间窗口内的指标贡献度、SQL 执行状态和 Session 信息进行解释。

---

## 论文 2：OmniAnomaly: Robust Anomaly Detection for Multivariate Time Series through Stochastic Recurrent Neural Network

### 1. 核心问题
多维时序数据往往存在噪声、非线性关系和复杂时序依赖。仅用固定阈值或简单统计方法容易出现误报或漏报。

### 2. 核心创新
OmniAnomaly 使用随机循环神经网络和变分推断思想，对多维时间序列的潜在状态进行建模。模型通过学习正常状态下的隐变量分布，识别与正常模式偏离较大的时间点。

### 3. 优点
- 能处理高维、多指标时序数据；
- 对噪声具有一定鲁棒性；
- 可以学习复杂的非线性时序关系；
- 适合作为深度异常检测 baseline。

### 4. 局限
- 训练过程较复杂，调参成本较高；
- 模型输出对业务人员解释不够直观；
- 对异常类型的细分能力有限，需要额外标签或后处理。

### 5. 适配 OceanBase 的思路
OceanBase 监控指标既包括资源类指标，也包括 SQL、会话、等待事件等数据库内部指标。OmniAnomaly 的思路可用于学习正常负载下的多指标联合分布。当系统出现慢 SQL、锁等待、写入压力或 IO 瓶颈时，隐变量分布和重构误差会发生变化，从而形成异常分数。后续可结合指标分类，将异常结果映射到资源瓶颈、SQL瓶颈或事务瓶颈。

---

## 论文 3：TranAD: Deep Transformer Networks for Anomaly Detection in Multivariate Time Series Data

### 1. 核心问题
真实系统中的异常通常具有时间延迟和多指标传导效应，普通模型难以同时捕捉短期突变和长期趋势变化。

### 2. 核心创新
TranAD 基于 Transformer 结构进行多维时序异常检测，并引入自适应重构和对抗式训练思想，使模型能够更关注异常区域，提高异常分数的区分度。

### 3. 优点
- 能建模多指标之间的时间依赖；
- 对复杂异常模式有较强检测能力；
- 适合作为 Anomaly Transformer 之外的备选 baseline；
- 模型结构相对清晰，便于工程落地。

### 4. 局限
- 对训练数据质量依赖较高；
- 若异常样本较少，模型阈值选择仍然需要经验；
- 对根因解释支持有限，需要结合后续 RCA 模块。

### 5. 适配 OceanBase 的思路
可将 TranAD 用作 A2 模块的对比模型，与规则阈值、Isolation Forest、Transformer AutoEncoder、AnomalyTransformer baseline 进行效果对比。输入数据来自 A1 模块输出的标准化时序矩阵，输出 anomaly_score 和 anomaly_label。A3 模块再基于异常窗口内指标贡献度进行根因排序。

---

## 综合结论
三篇论文都强调多维时间序列建模能力，但在 OceanBase 场景中，仅有异常检测分数是不够的。A组的落地方案应采用“检测 + 定位 + 解释”的组合路线：A1 负责数据标准化，A2 负责多维异常检测，A3 负责结合指标语义、SQL、Session 和 Wait Event 做根因排序。短期先实现可运行 baseline，后续逐步增强深度模型和解释能力。
