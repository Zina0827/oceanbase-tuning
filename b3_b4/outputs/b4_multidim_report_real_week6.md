# B4 多维评估报告（提升率 / 稳定性 / 收敛速度）

- experiment_id: `real_week6`

## 1. 批量调度概况

| 状态 | 数量 |
| -- | -- |
| pending_not_in_current_pareto_batch | 17 |
| rejected_by_bo | 12 |
| validated | 1 |

## 2. 多维评估指标（已执行的策略）

| trial_id | 参数 | workload | 提升率(吞吐%) | reward均值 | reward标准差(稳定性) | 收敛轮数 |
| -- | -- | -- | -- | -- | -- | -- |
| trial_019 | log_disk_throttling_percentage | OLTP | +1.24 | 0.0163 | 0.0050 | 1 |

> 稳定性=多轮重复的 reward 标准差，越小越稳定；收敛轮数=running mean 稳定进入噪声带所需的重复次数，越小=越快能判断出是不是真收益。
