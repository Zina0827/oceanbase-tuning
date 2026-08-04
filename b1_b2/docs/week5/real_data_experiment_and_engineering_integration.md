# Week5 真实数据实验与工程化跨组传参方案

## 目标

本周从 Week4 离线推荐升级为真实参数实验闭环。B1/B2 不直接追求大规模自动调参，而是先构建小规模、可回滚、可审计的真实 trial 数据。

## 真实数据怎么产生

每一条 trial 只修改一个低风险 numeric 参数，流程为：before workload -> apply parameter -> after workload -> rollback -> 写入验证反馈。

- 安全边界参数数：30
- 计划真实 trial 数：30
- 自动执行候选数：14

## 本机真实 trial 执行结果

实验环境为本机 Docker OceanBase 单节点，业务租户为 `test`，实验库为 `obdemo`。本轮先执行已验证的低风险租户级动态参数 `log_disk_utilization_limit_threshold`，每次只改一个参数，并在 after workload 后立即回滚到 `95`。

| trial_id | 参数 | old_value | new_value | before_throughput | after_throughput | reward | rollback_status |
|---|---|---:|---:|---:|---:|---:|---|
| trial_001 | log_disk_utilization_limit_threshold | 95 | 92 | 2954.4 | 2963.3 | 0.004662 | success |
| trial_002 | log_disk_utilization_limit_threshold | 95 | 98 | 3011.4 | 2964.6 | -0.020541 | success |
| trial_003 | log_disk_utilization_limit_threshold | 95 | 92 | 2655.125 | 2674.9375 | 0.008562 | success |
| trial_004 | log_disk_utilization_limit_threshold | 95 | 98 | 2661.5 | 2649.625 | -0.005962 | success |
| trial_005 | log_disk_utilization_limit_threshold | 95 | 92 | 2730.0625 | 2691.375 | -0.023971 | success |
| trial_006 | log_disk_utilization_limit_threshold | 95 | 98 | 2669.3125 | 2555.5 | -0.073737 | success |
| trial_021 | log_disk_throttling_percentage | 60 | 52 | 2590.8125 | 2609.8125 | 0.013534 | success |
| trial_009 | log_disk_utilization_threshold | 80 | 69 | 2631.6875 | 2571.1875 | -0.030889 | success |

其中 `trial_001`、`trial_002` 是单条真实 trial 验证；`trial_003` 到 `trial_006` 由批量闭环脚本从数据库表拉取 planned trial 自动执行；`trial_021`、`trial_009` 由在线强化学习 v1 根据 replay buffer 和 contextual bandit 策略生成候选后执行。批量与在线执行阶段每条 trial 执行 2 轮 before workload 和 2 轮 after workload 后聚合指标。

结论：真实闭环已经跑通，B2 可以拿到正、负 reward 样本；当前数据量仍然偏小，只能证明链路可执行，并初步观察到把 `log_disk_utilization_limit_threshold` 调高到 `98` 在本机轻量 workload 下更容易带来负 reward。后续需要扩大 trial 次数，并替换为 BenchmarkSQL/TPC-H 的标准 workload。

## 工程化传参方式

采用三层接口：

1. 数据库表：OceanBase 表作为跨组事实数据源。
2. REST API：各组通过 HTTP 读取 trial、提交反馈。
3. 消息队列：Week5 先用 outbox 表轮询模拟，后续可替换为 Kafka/RabbitMQ。

本机已落库的接口表：

- `ob_tuning_parameter_boundary`：30 条 B1 参数安全边界。
- `ob_tuning_trial_plan`：30 条 B2 trial 计划，其中 8 条已标记为 `success`。
- `ob_tuning_validation_feedback`：8 条真实 trial 反馈。
- `ob_tuning_event_outbox`：10 条待发布事件，用于模拟消息队列。

## B2 给 B4

- `b1_b2/interfaces/week5/b2_safe_action_space.csv`
- `b1_b2/results/week5/real_parameter_trial_plan.csv`

## B4 回传 B2

- `b1_b2/results/week5/b2_online_feedback_buffer.csv`
- 或写入表 `ob_tuning_validation_feedback`

## 安全边界

只有 `risk_level=LOW`、`can_modify=YES`、`action_type=numeric` 且不命中加密、压缩、归档、保留期等保护关键词的参数进入自动 trial。其他参数全部要求人工审批。

当前真实 runner 进一步限制为只执行经过人工验证的参数名，避免把带单位的参数值或非整数候选值直接交给 `ALTER SYSTEM`。

## B1 动态参数影响分析

Week5 已补充 B1 动态化升级，入口为 `b1_b2/code/scripts/week5/build_b1_dynamic_analysis_week5.py`。该脚本不修改数据库参数，只消费 Week4 静态特征、Week5 安全边界和真实 feedback，输出 B2 可继续使用的动态影响因子。

- 滑动窗口实时更新：按同参数、同 workload 最近 3 条 feedback 聚合 avg_reward、avg_abs_reward、throughput_gain、P95 latency change 和 delta_norm。
- 差异化负载权重：分别输出 OLTP、OLAP、MIXED 的参数权重榜单，静态影响分来自 Week4，动态修正来自真实反馈窗口。
- 敏感度分级：30 个参数均输出 HIGH/MEDIUM/LOW，其中 `log_disk_utilization_limit_threshold`、`log_disk_utilization_threshold` 当前为 HIGH，`log_disk_throttling_percentage` 当前为 MEDIUM。
- 安全边界增强：在原 `b1_parameter_safety_boundary.csv` 基础上增加 sensitivity_level、sensitivity_score、real_evidence_count、dynamic_guard。

新增 B1 产出：

- `b1_b2/results/week5/b1_sliding_window_impact_week5.csv`
- `b1_b2/results/week5/b1_workload_specific_weights_week5.csv`
- `b1_b2/results/week5/b1_parameter_sensitivity_levels_week5.csv`
- `b1_b2/interfaces/week5/b1_dynamic_safety_boundary_week5.csv`
- `b1_b2/docs/week5/b1_dynamic_parameter_impact_week5.md`

## 批量闭环执行入口

- 单条验证脚本：`b1_b2/code/scripts/week5/run_local_real_trial.py`
- 批量闭环脚本：`b1_b2/code/scripts/week5/run_real_closed_loop.py`
- 接口表加载脚本：`b1_b2/code/scripts/week5/load_week5_tables.py`

推荐的中规模 v1 执行方式：

```bash
python3 b1_b2/code/scripts/week5/run_real_closed_loop.py --source db --limit 4 --seconds 8 --repeats 2
python3 b1_b2/code/scripts/week5/load_week5_tables.py
```

当前批量脚本默认只自动执行 allowlist 中的 INT 参数，包括 `log_disk_utilization_limit_threshold`、`log_disk_utilization_threshold`、`log_disk_throttling_percentage`。其他参数即使在 trial plan 中出现，也会跳过，防止单位型参数、布尔参数或范围不确定参数被误改。

## 在线强化学习训练 v1

在线学习入口为 `b1_b2/code/scripts/week5/online_rl_training_v1.py`。当前没有直接使用 SAC/DDPG，而是采用 weighted ridge contextual bandit：

- 真实数据：8 条真实 feedback，来自本机 OceanBase 改参闭环。
- 离线数据：6 条 Week4 离线评估样本，先投影到 Week5 安全边界，再以 0.25 权重进入 replay buffer。
- State：workload 类型、参数名、当前值、安全上下界、B1 importance、before throughput、before P95 latency。
- Action：单参数候选值、delta、delta_norm。
- Reward：沿用真实闭环 reward，综合吞吐变化、P95 延迟变化和错误数惩罚。
- 训练结果：14 条训练样本，训练 MSE 为 0.0002421。
- 新执行真实 trial：`trial_021` reward=0.013534，`trial_009` reward=-0.030889，均已查询实际参数值确认回滚成功。

在线学习产出：

- `b1_b2/results/week5/replay_buffer_online_rl_v1.csv`
- `b1_b2/results/week5/model_checkpoint_online_rl_v1.json`
- `b1_b2/results/week5/online_rl_training_metrics_v1.csv`
- `b1_b2/results/week5/online_rl_candidates_v1.csv`
- `b1_b2/results/week5/online_rl_rejections_v1.csv`
- `b1_b2/docs/week5/online_rl_round_report_v1.md`
