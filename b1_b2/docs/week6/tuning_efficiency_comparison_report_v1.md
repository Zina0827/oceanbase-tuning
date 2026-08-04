# Week6 调优效率对比报告 v1

## 目的

对比 random search、contextual bandit 和多目标 BO 在已有真实 feedback 上的离线回放效率。该报告用于支撑“策略优化”说明，不把离线回放写成真实在线 30% 提升。

## 对比方法

- 数据：Week5 已完成并回滚成功的真实 feedback。
- 指标：前 k 次选择中的 best_reward_so_far、steps_to_best、top3 平均 reward。
- random baseline：固定随机种子 42 的随机 trial 顺序。
- contextual bandit：使用 `online_rl_candidates_v1.csv` 的候选排序，剩余真实 trial 按已有顺序补齐。
- multi-objective BO：使用 `pareto_candidates_v1.csv` 的 Pareto/acquisition 排序，剩余真实 trial 按已有顺序补齐。

## 结果

| policy | real_trials | best_reward | steps_to_best | top3_mean_reward | step_reduction_vs_random |
|---|---:|---:|---:|---:|---:|
| random_replay_baseline | 8 | 0.013534 | 3 | -0.005466 | 0.0 |
| contextual_bandit_replay | 8 | 0.013534 | 7 | -0.002439 | -1.333333 |
| multi_objective_bo_replay | 8 | 0.013534 | 7 | -0.002439 | -1.333333 |

## 解释边界

- 当前样本只有 8 条，结论只能说明离线回放排序趋势。
- 若要声称真实在线收敛速度提升 30% 以上，需要在独立 BenchmarkSQL/TPC-H 环境中跑固定预算对照实验。
- 本报告的价值是把“有没有优化策略”讲清楚，并明确还不能夸大为稳定线上收益。
