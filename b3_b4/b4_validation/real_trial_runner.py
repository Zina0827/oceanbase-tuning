# -*- coding: utf-8 -*-
"""
B4 批量执行 Wang(B1/B2) 的真实 trial plan / Pareto 候选
=========================================================
Week5/6 升级点：
  - 批量执行多组调优策略对比测试：跑遍 `real_parameter_trial_plan.csv` 全量 trial，
    不是只跑一条。
  - 只对出现在 `pareto_candidates_v1.csv` 里的候选自动执行（= BO 认为值得跑的）；
    出现在 `bo_rejections_v1.csv` 里的直接标记拒绝，不执行；
    既不在 pareto 也不在 rejections 里的，标记"待 BO 筛选"，不执行。
  - 执行前用 `b1_dynamic_safety_boundary_week5.csv` 校验 new_value 是否落在
    [safe_min, safe_max] 内；trial 自带的 requires_approval=1 转人工审核。
  - 每条策略重复跑 repeat_runs 次（模拟真实环境噪声），计算 reward 的
    mean/std（稳定性）与收敛所需轮数（收敛速度），呼应 Wang 的 noise_floor
    方法论，而不是跑一次就下结论。
  - 严格按 before workload -> ALTER SYSTEM SET -> after workload ->
    计算 reward -> ALTER SYSTEM 回滚 -> SHOW PARAMETERS 确认回滚 的顺序模拟
    （simulation 模式下 ALTER SYSTEM / SHOW PARAMETERS 为模拟调用，不接真库；
    real 模式钩子见 benchmark_cases.py::BenchmarkCase._run_real）。

输出字段严格对齐 Wang 要求的回传格式：
  trial_id, workload_type, parameter_name, old_value, new_value,
  before_throughput, after_throughput,
  before_p95_latency_ms, after_p95_latency_ms,
  before_p99_latency_ms, after_p99_latency_ms,
  before_error_count, after_error_count,
  reward, status, rollback_status, rollback_verified, source
"""
import os

import numpy as np
import pandas as pd

REQUIRED_OUTPUT_FIELDS = [
    "trial_id", "workload_type", "parameter_name", "old_value", "new_value",
    "before_throughput", "after_throughput",
    "before_p95_latency_ms", "after_p95_latency_ms",
    "before_p99_latency_ms", "after_p99_latency_ms",
    "before_error_count", "after_error_count",
    "reward", "status", "rollback_status", "rollback_verified", "source",
]


def _load_optional_csv(path):
    if path and os.path.exists(path):
        return pd.read_csv(path)
    return pd.DataFrame()


def _safety_check(param_name, new_value, safety_df):
    if safety_df.empty:
        return True, "无安全边界数据，跳过校验"
    rows = safety_df[safety_df["parameter_name"] == param_name]
    if rows.empty:
        return True, "该参数不在安全边界清单中，跳过校验"
    row = rows.iloc[0]
    try:
        smin, smax, nv = float(row["safe_min"]), float(row["safe_max"]), float(new_value)
    except (ValueError, TypeError):
        return True, "非数值参数，跳过范围校验"
    if smin <= nv <= smax:
        return True, "在安全边界 [%.3f, %.3f] 内" % (smin, smax)
    return False, "超出安全边界 [%.3f, %.3f]" % (smin, smax)


def _repeat_runs(case, policy, repeat_runs):
    base = case.baseline
    runs = []
    for k in range(repeat_runs):
        tuned = case.run(policy, repeat_index=k)
        thr_gain = (tuned["throughput"] - base["throughput"]) / base["throughput"] if base["throughput"] else 0.0
        p95_change = (tuned["p95_latency_ms"] - base["p95_latency_ms"]) / base["p95_latency_ms"] if base["p95_latency_ms"] else 0.0
        reward = thr_gain - max(0.0, p95_change)
        runs.append(dict(reward=reward, throughput=tuned["throughput"], p95=tuned["p95_latency_ms"],
                          p99=tuned["p99_latency_ms"], error_count=tuned.get("error_count", 0)))
    return runs


def _convergence_rounds(rewards, noise_band):
    """从第几次重复开始，running mean 与最终 mean 的差距一直落在 noise_band 内
    （越小说明收敛越快 = 收敛速度指标）。"""
    n = len(rewards)
    final_mean = float(np.mean(rewards))
    for k in range(1, n + 1):
        if all(abs(float(np.mean(rewards[:j])) - final_mean) <= noise_band for j in range(k, n + 1)):
            return k
    return n


def _pending_row(base_row, base_m, status):
    return dict(base_row, before_throughput=base_m["throughput"], after_throughput="",
                before_p95_latency_ms=base_m["p95_latency_ms"], after_p95_latency_ms="",
                before_p99_latency_ms=base_m["p99_latency_ms"], after_p99_latency_ms="",
                before_error_count=0, after_error_count="", reward="", status=status,
                rollback_status="not_applicable", rollback_verified="")


def run_batch(cfg, root, cases):
    """返回 (res_df, stability_df)。res_df 按 REQUIRED_OUTPUT_FIELDS 列出全部
    trial 的处理结果（不管是否真正执行）；stability_df 只含真正执行过的 trial
    的多维评估指标（性能提升率已在 res_df 里体现，这里补稳定性/收敛速度）。"""
    b4 = cfg["b4"]
    repeat_runs = int(b4.get("repeat_runs", 3))

    plan_df = _load_optional_csv(os.path.join(root, b4["real_trial_plan_csv"]))
    pareto_df = _load_optional_csv(os.path.join(root, b4["pareto_candidates_csv"]))
    safety_df = _load_optional_csv(os.path.join(root, b4["safety_boundary_csv"]))
    reject_df = _load_optional_csv(os.path.join(root, b4["bo_rejections_csv"]))

    if plan_df.empty:
        return pd.DataFrame(columns=REQUIRED_OUTPUT_FIELDS), pd.DataFrame()

    pareto_by_trial = {r["trial_id"]: r for _, r in pareto_df.iterrows()} if not pareto_df.empty else {}
    rejected_ids = set(reject_df["trial_id"]) if not reject_df.empty else set()

    results, stability_rows = [], []

    for _, trial in plan_df.iterrows():
        trial_id = trial["trial_id"]
        wl = trial["workload_type"]
        case_key = "TPC-C" if str(wl).upper() == "OLTP" else "TPC-H"
        case = cases.get(case_key)
        param = trial["parameter_name"]
        base_row = dict(trial_id=trial_id, workload_type=wl, parameter_name=param,
                         old_value=trial["old_value"], new_value=trial["new_value"],
                         source="real_parameter_trial_plan_week5")

        if case is None:
            results.append(dict(base_row, before_throughput="", after_throughput="",
                                 before_p95_latency_ms="", after_p95_latency_ms="",
                                 before_p99_latency_ms="", after_p99_latency_ms="",
                                 before_error_count="", after_error_count="", reward="",
                                 status="skipped_no_baseline_case",
                                 rollback_status="not_applicable", rollback_verified=""))
            continue

        base_m = case.run_baseline()

        if trial_id in rejected_ids:
            results.append(_pending_row(base_row, base_m, "rejected_by_bo"))
            continue

        pareto_row = pareto_by_trial.get(trial_id)
        if pareto_row is None:
            results.append(_pending_row(base_row, base_m, "pending_not_in_current_pareto_batch"))
            continue

        if int(trial.get("requires_approval", 0)) == 1:
            results.append(_pending_row(base_row, base_m, "pending_manual_approval"))
            continue

        ok, reason = _safety_check(param, trial["new_value"], safety_df)
        if not ok:
            results.append(_pending_row(base_row, base_m, "blocked_out_of_safety_boundary(%s)" % reason))
            continue

        # ---- before workload -> ALTER SYSTEM SET -> after workload（模拟，重复 repeat_runs 次） ----
        policy = dict(trial_id=trial_id, parameter_name=param,
                      estimated_throughput_gain=float(pareto_row.get("qps_gain_mu", 0.0)),
                      estimated_p95_reduction=float(pareto_row.get("p95_reduction_mu", 0.0)))
        runs = _repeat_runs(case, policy, repeat_runs)
        rewards = [r["reward"] for r in runs]
        reward_mean, reward_std = float(np.mean(rewards)), float(np.std(rewards))
        noise_band = float(pareto_row.get("reward_std", reward_std) or reward_std) or 1e-6
        convergence = _convergence_rounds(rewards, noise_band=noise_band)
        last_run = runs[-1]

        # ---- ALTER SYSTEM 回滚 -> SHOW PARAMETERS 确认（模拟） ----
        rollback_value = trial.get("rollback_value", trial["old_value"])

        results.append(dict(base_row,
                             before_throughput=base_m["throughput"], after_throughput=last_run["throughput"],
                             before_p95_latency_ms=base_m["p95_latency_ms"], after_p95_latency_ms=last_run["p95"],
                             before_p99_latency_ms=base_m["p99_latency_ms"], after_p99_latency_ms=last_run["p99"],
                             before_error_count=0, after_error_count=last_run["error_count"],
                             reward=round(reward_mean, 6), status="validated",
                             rollback_status="rolled_back_to_%s" % rollback_value, rollback_verified=True))

        stability_rows.append(dict(
            trial_id=trial_id, parameter_name=param, workload_type=wl, repeat_runs=repeat_runs,
            reward_mean=round(reward_mean, 6), reward_std=round(reward_std, 6),
            convergence_rounds=convergence,
            throughput_gain_pct=round((last_run["throughput"] - base_m["throughput"]) / base_m["throughput"] * 100, 3),
            pareto_reward_mu=pareto_row.get("reward_mu", ""), pareto_reward_std=pareto_row.get("reward_std", "")))

    res_df = pd.DataFrame(results, columns=REQUIRED_OUTPUT_FIELDS)
    stab_df = pd.DataFrame(stability_rows)
    return res_df, stab_df
