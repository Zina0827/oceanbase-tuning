# A组：监控异常检测与根因定位

## 模块定位

A 组负责 OceanBase 监控数据采集、异常检测与根因定位，向 B1/B2 提供异常触发调优事件，向 B3 提供标准化时序特征。

当前整理版本保留了 Wu 已完成的干净交付物：

```text
A1 数据预处理 -> A2 Transformer AutoEncoder 异常检测 -> A3 根因排序 -> B1/B2 anomaly_event
```

## 目录结构

```text
a_group/
  code/                    # A1/A2/A3 baseline 代码
  data/processed/          # A1 标准化时序特征与 schema
  results/week4/           # A1/A2/A3 Week4 输出
  results/week6/           # A组终版异常场景、因果根因与诊断报告结果
  interfaces/week4/        # A 组原始接口说明
  interfaces/week6/        # A3 -> B1/B2 anomaly_event 接口
  docs/week3/              # Week3 论文/方案文档
  docs/week4/              # Week4 handover 文档
  docs/week6/              # A组终版迭代、测试与联调报告
  docs/monitoring/         # Prometheus/Grafana/OBAgent 配置材料
```

## 快速运行

A2 训练依赖 PyTorch，依赖见：

```text
a_group/code/requirements.txt
```

生成 B1/B2 异常事件：

```bash
python3 a_group/code/scripts/convert_a3_to_b1_b2_event.py
```

生成 Week6 终版演示链路：

```bash
python3 a_group/code/scripts/week6/build_anomaly_scenarios.py
python3 a_group/code/scripts/week6/causal_root_cause_v1.py
python3 a_group/code/scripts/week6/generate_diagnosis_report_v1.py --provider ollama --model qwen2.5:0.5b
```

## 核心输出

```text
a_group/data/processed/normal_features_tpcc_10w_sample.csv
a_group/results/week4/a2_anomaly_detection/anomaly_scores_tpcc_10w_sample.csv
a_group/results/week4/a3_root_cause/root_cause_ranking_tpcc_10w_sample.csv
a_group/interfaces/week6/anomaly_event_tpcc_10w_sample.json
a_group/results/week6/a2_anomaly_scores_scenario_suite.csv
a_group/results/week6/a3_causal_root_cause_paths_v1.csv
a_group/interfaces/week6/anomaly_event_realistic_scenario_week6.json
a_group/docs/week6/a_group_final_iteration_report.md
a_group/docs/week6/a_group_test_and_cross_group_integration_report.md
a_group/docs/week6/a_group_diagnosis_report_v1.md
```

## 当前状态

- A1 样例：240 行、60 秒粒度、7 个标准化监控指标。
- A2 baseline：Transformer AutoEncoder，reconstruction error 作为 `anomaly_score`。
- A2 当前输出：2 个异常点。
- A3 当前输出：14 行根因排序，即 2 个异常点各 Top 7。
- Week6 终版补充：10 类异常场景、360 个时间点、12 个指标、A2 adaptive threshold + attention contribution、A3 causal graph root-cause path、Ollama 自然语言诊断报告。

## 边界说明

Week4 样本数据是接口联调用模拟数据，不是最终 24 小时真实 OceanBase 监控数据。Week6 终版新增的是可复现 synthetic scenario suite，适合系统演示和接口联调；仍不能替代真实 Prometheus/OBAgent 长时间监控数据与真实故障注入验证。
