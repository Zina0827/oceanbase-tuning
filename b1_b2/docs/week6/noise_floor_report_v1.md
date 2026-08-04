# Week6 噪声地板测试 v1

## 目的

重复执行少量配置，估计本机轻量 workload 下 reward 的自然波动。该结果用于解释 trial 差异是否显著，不作为新的调优收益样本写入主 feedback。

## 汇总

| config | runs | reward_mean | reward_std | 95pct_noise_band |
|---|---:|---:|---:|---:|
| baseline_noop_log_disk_throttling_percentage_60 | 3 | -0.036686 | 0.039761 | 0.077932 |
| candidate_log_disk_throttling_percentage_52 | 3 | -0.024702 | 0.025148 | 0.049291 |

## 执行说明

- baseline/noop 配置不执行参数修改，只运行 before/after workload，用来估计自然波动。
- candidate 配置执行真实 `ALTER SYSTEM`，after workload 后立即回滚并查询确认。
- 结果单独保存到 `b1_b2/results/week6/noise_floor_results_v1.csv`。

## 限制

- 当前仍是本机轻量 workload，噪声地板只适用于当前实验环境。
- 若迁移到 ECS 或 BenchmarkSQL/TPC-H，需要重新测噪声地板。
