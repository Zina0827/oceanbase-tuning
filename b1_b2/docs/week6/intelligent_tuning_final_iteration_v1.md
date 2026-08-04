# Week6 智能参数调优系统终版迭代 v1

## 对照任务

本轮补齐“智能参数调优系统终版迭代”的缺口：多目标贝叶斯优化、离线/在线策略对比、异常场景鲁棒性设计和自然语言调优建议。

## 已完成

### 多目标贝叶斯优化

- 脚本：`b1_b2/code/scripts/week6/multi_objective_bo_v1.py`
- 算法：Gaussian Process surrogate + Pareto front。
- 训练数据：8 条真实 feedback + 6 条 Week4 离线先验。
- 目标：
  - maximize QPS gain。
  - maximize P95 latency reduction。
  - maximize reward。
  - minimize resource_cost_proxy。
- 产出：`b1_b2/results/week6/pareto_candidates_v1.csv`。

当前 Pareto 候选为 `trial_019`：`log_disk_throttling_percentage` 从 60 调到 52。该结果是 dry-run 预测，不是真实收益。

### 调优效率对比

- 脚本：`b1_b2/code/scripts/week6/tuning_efficiency_comparison_v1.py`
- 报告：`b1_b2/docs/week6/tuning_efficiency_comparison_report_v1.md`
- 对比策略：
  - random replay baseline。
  - contextual bandit replay。
  - multi-objective BO replay。

当前 8 条真实样本不足以支撑“收敛速度提升 30%”结论。离线回放结果显示 random baseline 在固定随机种子下更早碰到当前 best reward。因此终版表述应为：已建立调优效率对比框架，但真实 30% 提升需要独立 BenchmarkSQL/TPC-H 固定预算实验验证。

### 异常场景鲁棒性

- 文档：`b1_b2/docs/week6/anomaly_robust_tuning_design_v1.md`
- 当前完成接口级设计：
  - 异常事件输入字段。
  - anomaly_type 到参数类别映射。
  - allowlist、INT 类型、安全边界、rollback 和噪声地板门控。
  - B4 执行验证要求。

当前未伪造 Wu/A 组异常事件；真实异常联调需要 Wu 提供异常 JSON 样例。

### 自然语言调优建议

- 脚本：`b1_b2/code/scripts/week6/generate_tuning_advice_v1.py`
- 报告：`b1_b2/docs/week6/tuning_advice_report_v1.md`
- JSON：`b1_b2/results/week6/tuning_advice_v1.json`

当前采用本地模板生成 LLM-style 建议，输出参数含义、调整原因、预期效果、风险提示、噪声地板提示、回滚方案和执行建议。由于本机没有实际开源大模型服务，本轮不声称已经完成真实 LLM 推理集成。

### 噪声地板

- 脚本：`b1_b2/code/scripts/week6/run_noise_floor_test.py`
- 报告：`b1_b2/docs/week6/noise_floor_report_v1.md`
- 结果：
  - no-op reward 95% noise band：0.077932。
  - candidate `log_disk_throttling_percentage=52` reward 95% noise band：0.049291。

结论：当前本机轻量 workload 的 reward 波动较大，单次 trial 的小幅正收益不能直接作为稳定调优收益。

## 当前限制

- 真实 feedback 仍只有 8 条。
- workload 仍是本机轻量读写，不是完整 BenchmarkSQL/TPC-H。
- resource utilization 目前使用 resource_cost_proxy，不是真实 CPU/IO/memory 监控。
- 开源大模型建议当前是模板化 v1，等待本地 LLM runtime 或服务接口后替换。
- 异常场景鲁棒性是接口级方案，等待 Wu 的真实异常事件样例和 Huang/B4 的验证结果。

## 最终汇报建议表述

可以说：

> 已完成智能调优终版 v1：B1 动态影响分析提供安全边界和敏感度，B2 基于真实 feedback 建立在线学习闭环，并补充多目标 BO 生成 Pareto 候选；系统具备安全门控、回滚验证、噪声地板评估和自然语言调优建议输出。

不要说：

> 已证明调优收益稳定提升 30%。

更准确的说法是：

> 当前已建立调优效率对比框架；受限于本机轻量 workload 和 8 条真实样本，尚不能支撑 30% 真实在线提升结论，后续需要在 ECS + BenchmarkSQL/TPC-H 上做固定预算对照实验。
