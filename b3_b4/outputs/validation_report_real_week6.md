# B4 参数调优效果自动化验证报告

- experiment_id: `real_week6`
- 执行人: Huang
- 执行时间: 2026-08-05 14:15:15
- 运行模式: `simulation`（simulation=基于 B2 预期收益+真实 baseline 推算；real=连独立测试租户实跑）
- 输入: B2 调优建议 `inputs/b2_tuning_recommendations_real_week4.csv`，baseline 性能 `inputs/baseline_perf/param_perf_dataset_real.csv`

## 1. baseline 基准
| workload | 吞吐指标 | baseline 吞吐 | p95(ms) | p99(ms) | avg(ms) |
| -- | -- | -- | -- | -- | -- |
| TPC-C | tps | 1.8260 | 716.0 | 726.0 | 312.3 |
| TPC-H | qps | 6.5269 | 192.6 | 285.9 | 153.2 |

## 2. 调优参数与取值（调度概况）
- 已批准并自动验证: **14** 条；requires_approval=1 转人工审核: **6** 条

## 3. baseline 与调优后关键指标对比
| workload | 参数 | 建议值 | 吞吐提升% | p95变化% | 错误 | 推广 |
| -- | -- | -- | -- | -- | -- | -- |
| TPC-C | log_disk_utilization_limit_threshold | 90 | +5.41 | -4.45 | 0 | ✅ |
| TPC-C | log_disk_utilization_threshold | 55 | +4.23 | -5.63 | 0 | ✅ |
| TPC-C | log_disk_throttling_maximum_duration | 2 | +3.81 | -5.57 | 0 | ✅ |
| TPC-C | enable_clog_encryption | True | +3.47 | -4.10 | 0 | ✅ |
| TPC-C | log_disk_throttling_percentage | 60 | +4.08 | -3.12 | 0 | ✅ |
| TPC-C | standby_db_preferred_upstream_log_region | 50 | +2.69 | -4.51 | 0 | ✅ |
| TPC-C | vector_index_memory_saving_mode | True | +2.79 | -4.21 | 0 | ✅ |
| TPC-H | log_disk_utilization_limit_threshold | 90 | +3.67 | -7.11 | 0 | ✅ |
| TPC-H | log_disk_utilization_threshold | 55 | +2.67 | -8.11 | 0 | ✅ |
| TPC-H | log_disk_throttling_maximum_duration | 2 | +2.80 | -7.46 | 0 | ✅ |
| TPC-H | enable_clog_encryption | True | +2.94 | -5.36 | 0 | ✅ |
| TPC-H | log_disk_throttling_percentage | 60 | +2.71 | -5.20 | 0 | ✅ |
| TPC-H | standby_db_preferred_upstream_log_region | 50 | +2.12 | -5.79 | 0 | ✅ |
| TPC-H | vector_index_memory_saving_mode | True | +3.04 | -4.65 | 0 | ✅ |

## 4. 待人工审核（未自动执行）
| workload | 参数 | 建议值 | 说明 |
| -- | -- | -- | -- |
| TPC-C | clog_io_isolation_mode | 2 | requires_approval=1，高风险，未自动执行，转人工审核 |
| TPC-C | memory_chunk_cache_size | 0.5 | requires_approval=1，高风险，未自动执行，转人工审核 |
| TPC-C | syslog_io_bandwidth_limit | 30 | requires_approval=1，高风险，未自动执行，转人工审核 |
| TPC-H | clog_io_isolation_mode | 2 | requires_approval=1，高风险，未自动执行，转人工审核 |
| TPC-H | memory_chunk_cache_size | 0.5 | requires_approval=1，高风险，未自动执行，转人工审核 |
| TPC-H | syslog_io_bandwidth_limit | 30 | requires_approval=1，高风险，未自动执行，转人工审核 |

## 5. 是否建议在生产环境推广的结论
建议优先在生产灰度验证以下 **14** 条通过自动化验证的参数：

> log_disk_utilization_limit_threshold(TPC-C), log_disk_utilization_threshold(TPC-C), log_disk_throttling_maximum_duration(TPC-C), enable_clog_encryption(TPC-C), log_disk_throttling_percentage(TPC-C), standby_db_preferred_upstream_log_region(TPC-C), vector_index_memory_saving_mode(TPC-C), log_disk_utilization_limit_threshold(TPC-H), log_disk_utilization_threshold(TPC-H), log_disk_throttling_maximum_duration(TPC-H), enable_clog_encryption(TPC-H), log_disk_throttling_percentage(TPC-H), standby_db_preferred_upstream_log_region(TPC-H), vector_index_memory_saving_mode(TPC-H)

> 所有变更均附带 `rollback_sql`，推广前需在独立测试租户复跑确认，并保留回滚路径。

## 6. 复现
```
python -m b4_validation.run_b4
```
