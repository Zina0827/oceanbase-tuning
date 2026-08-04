# Week5 在线强化学习训练 v1

## 数据来源

- 真实 feedback：8 条，来自本机 OceanBase 真实改参闭环。
- 离线预训练数据：6 条，来自 Week4 离线评估结果，作为低权重冷启动样本。

## 算法

- 算法：weighted ridge contextual bandit。
- 选择原因：真实样本很少，先用小样本稳定模型；SAC/DDPG 暂不作为主算法，避免深度模型在小样本下过拟合。
- 训练方式：离线样本权重 0.25，真实样本权重 1.0。

## State / Action / Reward

- State：workload 类型、参数名、当前值、安全上下界、B1 importance、before throughput、before P95 latency。
- Action：单参数候选值、delta、delta_norm。
- Reward：沿用真实闭环 reward，综合吞吐变化、P95 延迟变化和错误数惩罚。

## 训练结果

- 训练样本总数：14
- 训练 MSE：0.0002421
- checkpoint：`b1_b2/results/week5/model_checkpoint_online_rl_v1.json`

## 生成的安全候选

| rank | trial_id | workload | parameter | new_value | predicted_reward |
|---:|---|---|---|---:|---:|
| 1 | trial_019 | OLTP | log_disk_throttling_percentage | 52 | 0.009393 |
| 2 | trial_022 | OLAP | log_disk_throttling_percentage | 68 | -0.008717 |
| 3 | trial_020 | OLTP | log_disk_throttling_percentage | 68 | -0.009256 |
| 4 | trial_007 | OLTP | log_disk_utilization_threshold | 69 | -0.009343 |
| 5 | trial_023 | MIXED | log_disk_throttling_percentage | 52 | -0.022433 |
| 6 | trial_010 | OLAP | log_disk_utilization_threshold | 91 | -0.025899 |

## 拒绝原因

- 被安全门控拒绝的 planned trial：12 条。
- 拒绝明细见 `b1_b2/results/week5/online_rl_rejections_v1.csv`。

## 本轮真实执行

| trial_id | parameter | new_value | reward | rollback_status | rollback_verified |
|---|---|---:|---:|---|---|
| trial_021 | log_disk_throttling_percentage | 52 | 0.013534 | success | True |
| trial_009 | log_disk_utilization_threshold | 69 | -0.030889 | success | True |

## 当前限制

- 本轮 workload 仍是本机轻量读写 workload，不等同于正式 BenchmarkSQL/TPC-H 结论。
- 当前只自动执行 allowlist 中的 INT 参数，并要求 live value 与 rollback value 一致。
- SAC/DDPG 会放到真实样本扩大后再接入，目前 checkpoint 是 contextual bandit。
