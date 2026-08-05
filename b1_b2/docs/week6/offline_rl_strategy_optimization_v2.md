# Week6 离线强化学习策略优化 v2

## 优化目标

Week5 的在线训练 v1 已经打通 replay buffer -> 小样本 bandit -> 安全候选 -> 真实闭环，但排序主要依赖预测 reward。v2 在不重写闭环执行器的前提下，增加保守离线策略层，避免小样本下把离线估计或单次噪声误当成稳定收益。

## 数据量

- 真实 feedback：9 条，来自本机 OceanBase 真实改参、回滚后的反馈表。
- 离线先验样本：6 条，来自 Week4 离线评估，只以低权重参与训练。
- 总训练样本：15 条。

## 算法

- 算法名称：conservative offline fitted reward policy。
- 模型：weighted ridge fitted reward model。
- 策略：`conservative_score = predicted_reward - uncertainty_penalty`。
- 不确定性系数 beta：1.25。
- 最低保守分阈值：-0.04。
- 离线样本只作为 prior，真实 feedback 权重更高；候选若缺少真实支持、远离已观测动作、落在噪声带内，会被额外扣分。

## State / Action / Reward

- State：workload 类型、参数名、当前值、安全上下界、B1 importance、before throughput、before P95 latency。
- Action：单参数候选值、delta、delta_norm。
- Reward：沿用真实闭环 reward，综合吞吐变化、P95 延迟变化和错误数惩罚；离线样本使用 Week4 estimated_reward 且低权重。

## 训练结果

- train MSE：0.00037217
- residual std：0.01929179
- checkpoint：`b1_b2/results/week6/offline_rl_policy_v2_checkpoint.json`

## v2 安全候选

| rank | trial_id | workload | parameter | new_value | predicted_reward | uncertainty_penalty | conservative_score |
|---:|---|---|---|---:|---:|---:|---:|
| 1 | trial_022 | OLAP | log_disk_throttling_percentage | 68 | -0.014698 | 0.020251 | -0.034949 |
| 2 | trial_007 | OLTP | log_disk_utilization_threshold | 69 | -0.018642 | 0.01969 | -0.038332 |

## 拒绝与约束

- 拒绝候选：28 条，明细见 `b1_b2/results/week6/offline_rl_policy_v2_rejections.csv`。
- 已有真实 feedback 的 trial 不重复推荐。
- 只允许 allowlist 中 LOW risk、无需审批、可转为 INT、在 safe_min/safe_max 内且 rollback_value 等于 old_value 的候选。
- 本脚本只生成离线策略候选，不执行 ALTER SYSTEM；真实执行仍由 `run_real_closed_loop.py` 限制每轮最多 2 条。

## 当前限制

- 真实 feedback 仍只有个位数，v2 只能形成保守候选排序，不能证明策略已收敛。
- 离线 estimated_reward 来自 surrogate，不等同真实收益。
- 噪声地板目前只覆盖少数配置，因此没有噪声记录的候选仍需重复实验确认。
