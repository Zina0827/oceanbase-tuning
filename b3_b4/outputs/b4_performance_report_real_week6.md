# B4 性能测试报告（框架各阶段耗时）

- experiment_id: `real_week6`

| 阶段 | 耗时(s) |
| -- | -- |
| week4_legacy_validation | 0.3165 |
| week5_6_batch_trial_run | 0.0212 |
| week6_stress_test | 0.1073 |

> 计时对象是本机 Python 框架代码本身的执行耗时（数据加载、批量调度、压力测试等），不是真实 OceanBase SQL 执行时间；用于跟踪框架性能随规模变化的趋势，不是数据库性能基准。
