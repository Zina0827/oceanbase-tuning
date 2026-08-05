# B3/B4 用户手册（容量预测 + 自动化验证）

- 负责人：Huang（B 组，B3/B4）
- 版本：Week5/6 终版（`experiment_id = real_week6`）

## 1. 这个模块做什么

- **B3**：消费 A1(Wu) 预处理后的时序数据，做 1h/6h/24h/7d 四档资源容量预测；
  遇到最近数据明显异常时自动切换到更保守的预测模式；预测越过阈值时给出
  资源瓶颈预警和建议扩容时间点；并生成一份自然语言容量规划报告。
- **B4**：消费 Wang(B1/B2) 的调优策略（Week4 样例 + Week5/6 真实 trial
  plan / Pareto 候选），批量跑"调优前 vs 调优后"对比，评估性能提升率、
  稳定性（多轮重复的方差）、收敛速度（判断出稳定收益要跑几轮），自动出
  可视化报告；同时支持自定义测试场景、高并发压力测试、兼容性测试。

## 2. 目录结构

```
b3_b4/
├── config.json                  统一配置：数据路径 / 预测尺度 / 阈值 / B4 场景等
├── inputs/                      上游输入（A1 数据 + 模拟数据 + Wang 的 baseline）
├── scripts/gen_mixed_workload_data.py   生成 Week5 用的模拟混合负载数据集
├── configs/test_scenarios.json  B4 测试用例（场景）配置
├── b3_forecast/                 B3：多尺度预测 + 异常自适应 + 瓶颈预警 + 容量报告
├── b4_validation/                B4：批量验证 + 多维评估 + 压力/兼容性测试
├── outputs/                      运行后生成的全部报告、CSV、图表
└── run_all.py                    一键跑 B3 + B4
```

## 3. 怎么看结果（outputs/ 目录）

| 文件 | 内容 |
| -- | -- |
| `capacity_forecast_real_week6.csv` / `_mixed.csv` | 多尺度预测明细（含 `forecast_mode` 是否触发异常自适应） |
| `b3_multiscale_metrics_real_week6*.csv` | 每个指标 baseline vs 优化后 MAE、提升百分比 |
| `bottleneck_warnings_real_week6*.csv` | 资源瓶颈预警明细 |
| `capacity_plan_report_real_week6*.md` | 自然语言容量规划报告（本地模板生成） |
| `anomaly_adaptive_eval_real_week6.md` | 异常自适应机制效果回测结论 |
| `b3_week5_week6_evaluation_report_real_week6.md` | B3 汇总评测报告 |
| `validation_report_real_week6.md` / `b4_validation_results_real_week6.csv` | Week4 流程（向后兼容） |
| `b4_trial_validation_results_real_week6.csv` | 批量 trial 结果，字段对齐 Wang 要求的回传格式 |
| `b4_trial_stability_real_week6.csv` / `b4_multidim_report_real_week6.md` | 多维评估：提升率/稳定性/收敛速度 |
| `b4_stress_test_real_week6.csv` / `b4_stress_test_report_real_week6.md` | 高并发压力测试 |
| `b4_compatibility_report_real_week6.csv` / `.md` | 兼容性测试（接口字段 + 多场景） |
| `b4_performance_report_real_week6.md` | 框架各阶段耗时 |
| `figures/*.png` | 预测曲线、调优前后对比、reward 稳定性、收敛速度图 |

## 4. 已知局限（如实说明，不夸大结论）

- `synthetic_mixed_workload_week5.csv`、`synthetic_anomaly_labels_week5.csv` 是
  **本地生成的模拟数据**（Wu 未提供真实混合负载/异常标注数据前的占位），
  所有基于它的评测结论（MAE 提升、异常自适应效果）在真实数据到位前不能
  当作最终结论，需要重跑。
- 容量规划报告的"大模型生成"目前是本地模板规则实现（同 Wang 的
  `generate_tuning_advice_v1.py` 思路），未接入真实开源大模型推理服务；
  `capacity_advisor.generate_capacity_report` 预留了 `llm_client` 接口。
- B4 的压力测试压的是框架本身的调度吞吐，不是真实 OceanBase 集群；`real`
  模式钩子在 `benchmark_cases.py::BenchmarkCase._run_real`，接入独立测试
  租户后才能跑真实压测。
- **数据一致性问题需要跟 Wang 确认**：`trial_019` 在
  `pareto_candidates_v1.csv` 里的 `new_value` 是 `52`，但在
  `real_parameter_trial_plan.csv` 里是 `52.5`。本模块执行时采用了
  trial plan 的 `52.5`（因为她说这份文件是"用 trial_id 对齐 workload、
  new_value、rollback_value"的执行计划），但两份文件对同一个 trial 给的
  目标值不一致，建议执行前跟 Wang 确认到底是 52 还是 52.5。
