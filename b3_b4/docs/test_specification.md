# B3/B4 测试规范（Week5/6）

## 1. 测试范围

| 层 | 覆盖内容 | 对应代码/输出 |
| -- | -- | -- |
| B3 精度 | baseline vs 超参搜索后模型的 MAE/RMSE 对比 | `run_b3.py::process_metric` -> `b3_multiscale_metrics_*.csv` |
| B3 异常自适应 | 稳健兜底预测 vs 训练模型递归外推，在异常事件前后回测 | `run_b3.py::evaluate_anomaly_adaptive` -> `anomaly_adaptive_eval_*.csv/.md` |
| B3 瓶颈预警 | 按配置阈值检测预测越限并给出扩容建议 | `capacity_advisor.detect_bottlenecks` -> `bottleneck_warnings_*.csv` |
| B4 批量验证 | 批量执行真实 trial plan，含安全边界/BO拒绝/人工审核分支 | `real_trial_runner.py` -> `b4_trial_validation_results_*.csv` |
| B4 多维评估 | 提升率/稳定性(reward std)/收敛速度 | `real_trial_runner.py` -> `b4_trial_stability_*.csv` |
| B4 压力测试 | 框架在不同并发度下的吞吐/异常数 | `stress_test.py` -> `b4_stress_test_*.csv` |
| B4 兼容性测试 | 接口文件字段齐全性 + 多场景可跑通 | `perf_and_compat_test.py` -> `b4_compatibility_report_*.csv/.md` |
| B4 性能测试 | 框架各阶段耗时 | `b4_performance_report_*.md` |

## 2. 用例清单

| 用例 ID | 描述 | 输入 | 通过标准 |
| -- | -- | -- | -- |
| B3-T01 | primary 数据集能正常产出 4 档预测 | `normal_features_tpcc_10w_sample.csv` | `capacity_forecast_*.csv` 含 1h/6h/24h/7d 四种 `horizon_type` |
| B3-T02 | mixed_workload 数据集能正常产出 4 档预测 | `synthetic_mixed_workload_week5.csv` | 同上，且行数符合各尺度步数计算 |
| B3-T03 | 超参搜索得到的 MAE 不劣于 baseline | 两个数据集 x 5 指标 | 所有指标 `mae_improve_pct >= 0` |
| B3-T04 | 异常自适应回测跑通且有明确结论 | `synthetic_anomaly_labels_week5.csv` | `anomaly_adaptive_eval_*.csv` 非空，`adaptive_better` 有 True/False 分布 |
| B3-T05 | 瓶颈预警在有漂移的数据集上能触发 | mixed_workload（memory_usage 有漂移） | `bottleneck_warnings_*_mixed.csv` 非空 |
| B4-T01 | Week4 流程不被破坏（向后兼容） | `b2_tuning_recommendations_real_week4.csv` | `executed + skipped == 20`，`promote` 字段存在 |
| B4-T02 | 批量执行覆盖 trial plan 全量记录 | `real_parameter_trial_plan.csv` | `b4_trial_validation_results_*.csv` 行数 == trial plan 行数 |
| B4-T03 | trial_019 按 Wang 要求的流程和字段回传 | 同上 + `pareto_candidates_v1.csv` | 输出行 `status=validated`，`rollback_verified=True`，17 个必填字段齐全 |
| B4-T04 | 安全边界外的策略被拦截，不自动执行 | `b1_dynamic_safety_boundary_week5.csv` | 越界记录 `status` 以 `blocked_out_of_safety_boundary` 开头 |
| B4-T05 | BO 拒绝的候选不执行 | `bo_rejections_v1.csv` | 对应 `trial_id` 的 `status == rejected_by_bo` |
| B4-T06 | 压力测试在并发升高时无异常 | 内置 200 个模拟任务 | 各并发度 `error_count == 0` |
| B4-T07 | 兼容性测试全部接口文件字段齐全 | `b1_b2` 全部接口文件 | `b4_compatibility_report_*.csv` 里 `status` 全部 `PASS` |
| B4-T08 | 多场景（configs/test_scenarios.json）均可跑通 | 场景配置文件 | 对应行 `status == PASS` |

## 3. 回归测试方法

```bash
cd oceanbase-tuning-main/b3_b4
python run_all.py
```

跑完后检查 `outputs/` 下对应文件是否存在、非空、且 `b4_compatibility_report_*.md`
结论为"全部通过"；`pytest tests/` 跑单元测试（覆盖 anomaly_adaptive /
capacity_advisor / real_trial_runner 的核心函数，见 `tests/` 目录）。

## 4. 已知局限 / 不做的事

- 不做真实 OceanBase 集群下的性能/压力测试（没有独立测试租户），压力
  测试压的是框架调度吞吐。
- 不对"大模型生成自然语言报告"做人工评分（当前是本地模板规则，不是真实
  大模型输出，无需做输出质量评分）。
- 混合负载/异常数据是本地模拟数据，评测结论不能替代真实数据的评测结论。
