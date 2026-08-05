# B4 兼容性测试报告

- experiment_id: `real_week6`

## 1. 跨组接口文件字段兼容性

| 文件 | 存在 | 缺失字段 | 结果 |
| -- | -- | -- | -- |
| real_trial_plan | True | - | PASS |
| pareto_candidates | True | - | PASS |
| safety_boundary | True | - | PASS |
| bo_rejections | True | - | PASS |
| python_env | True | python=3.10.0 pandas=2.3.3 | INFO |

## 2. 多场景兼容性（test_case_manager 里的每个场景各跑一次）

| 场景 | workload | 结果 |
| -- | -- | -- |
| oltp_default | TPC-C | PASS |
| olap_default | TPC-H | PASS |
| oltp_conservative | TPC-C | PASS |

**结论**: 全部通过
