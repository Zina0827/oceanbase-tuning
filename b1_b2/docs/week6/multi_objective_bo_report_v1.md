# Week6 多目标贝叶斯优化 v1

## 目标

基于 Week5 真实 feedback 和 Week4 离线先验，使用 Gaussian Process surrogate 生成 QPS、P95 延迟、reward、资源代价 proxy 下的 Pareto 参数候选集。本脚本默认 dry-run，不执行 `ALTER SYSTEM`。

## 数据

- 真实训练样本：8 条。
- 离线先验样本：6 条，权重 0.25，仅作为 prior。
- 候选 planned trial：18 条通过安全门控。
- 拒绝候选：12 条，见 `b1_b2/results/week6/bo_rejections_v1.csv`。

## 多目标定义

- maximize `qps_gain_mu`。
- maximize `p95_reduction_mu`。
- maximize `reward_mu`。
- minimize `resource_cost_proxy`，当前用参数变化幅度乘以 B1 sensitivity score 近似，属于估计指标，不是真实资源监控。

## Pareto Top 候选

| rank | trial_id | workload | parameter | new_value | qps_gain | p95_reduction | reward | cost_proxy | acquisition |
|---:|---|---|---|---:|---:|---:|---:|---:|---:|
| 1 | trial_019 | OLTP | log_disk_throttling_percentage | 52 | 0.017356 | 0.014111 | 0.018593 | 0.210276 | 0.02491 |

## 解释边界

- 这是小样本 BO v1，用 GP 的不确定性承认当前样本不足，不把预测写成真实结果。
- Pareto 候选只说明下一轮推荐优先级；真实收益必须经过 B4/runner 执行验证。
- 资源利用率当前没有真实监控输入，使用 resource_cost_proxy 作为占位估计，Week6 后续应接入 CPU/IO/memory 指标。
