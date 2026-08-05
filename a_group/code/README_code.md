# OceanBase Week 4 - Wu A组 A1/A2/A3 开发框架

## 本周目标
- A1：数据采集与预处理模块
- A2：多维度时序异常检测模型
- A3：根因定位与可解释性分析框架

## 推荐执行顺序
```bash
pip install -r requirements.txt

python scripts/make_sample_data.py

python scripts/run_a1_preprocess.py \
  --input data/raw/sample_metrics.csv \
  --output data/processed/normal_features.csv

python scripts/run_a2_train.py \
  --input data/processed/normal_features.csv \
  --model-out data/models/a2_baseline.pt \
  --report-out data/reports/a2_train_report.json \
  --epochs 5

python scripts/run_a2_infer.py \
  --input data/processed/normal_features.csv \
  --model data/models/a2_baseline.pt \
  --output data/processed/anomaly_scores.csv

python scripts/run_a3_rca.py \
  --feature data/processed/normal_features.csv \
  --score data/processed/anomaly_scores.csv \
  --output data/reports/root_cause_ranking.csv
```

## 数据接口
A1 输入 long format：
`timestamp, metric_name, metric_value, source, cluster_name, tenant_name`

A1 输出 wide format：
`timestamp, metric_1, metric_2, ...`

A2 输出：
`timestamp, anomaly_score, anomaly_label`

A3 输出：
`anomaly_time, metric_name, root_cause_score, rank`
