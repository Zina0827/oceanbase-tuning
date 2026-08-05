# -*- coding: utf-8 -*-
"""
B4 参数调优效果自动化验证 —— Week5/6 终版主入口
====================================================
在 Week4 基线（单条 B2 建议、跑一次 baseline vs tuned）基础上升级：

  1. 保留 Week4 流程（inputs/b2_tuning_recommendations_real_week4.csv），
     向后兼容，不破坏已有验收结果。
  2. 新增：批量执行 Wang(B1/B2) Week5/6 真实 trial plan / Pareto 候选
     （real_trial_runner.py），含 trial_019 等，按安全边界校验 + 多轮重复
     + reward 稳定性/收敛速度评估。
  3. 新增：测试用例管理模块（test_case_manager.py + configs/test_scenarios.json）。
  4. 新增：Week6 高并发压力测试（stress_test.py）+ 兼容性测试
     （perf_and_compat_test.py）。
  5. 新增：多维评估可视化（report_visuals.py）。

输出（outputs/）：
  - validation_report_{exp}.md / b4_validation_results_{exp}.csv        （Week4 流程，兼容保留）
  - b4_trial_validation_results_{exp}.csv                                （批量 trial 结果，字段对齐 Wang 要求）
  - b4_trial_stability_{exp}.csv                                         （多维评估：提升率/稳定性/收敛速度）
  - b4_multidim_report_{exp}.md
  - b4_stress_test_{exp}.csv / b4_stress_test_report_{exp}.md
  - b4_compatibility_report_{exp}.csv/.md
  - b4_performance_report_{exp}.md
  - figures/b4_before_after_*.png, b4_reward_stability*.png, b4_convergence_speed*.png

用法（在 b3_b4/ 目录下）：
  python -m b4_validation.run_b4
"""
import os
import json
import argparse
import warnings

warnings.filterwarnings("ignore", message="Glyph .* missing from font")

from b4_validation.validator import run_validation
from b4_validation.benchmark_cases import build_cases_from_baseline
from b4_validation import real_trial_runner
from b4_validation import report_visuals
from b4_validation import stress_test as st
from b4_validation import perf_and_compat_test as pc
from b4_validation.test_case_manager import TestCaseManager

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    args = ap.parse_args()
    with open(args.config, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    exp = cfg["experiment_id"]
    b4 = cfg["b4"]
    out_dir = os.path.join(ROOT, "outputs")
    fig_dir = os.path.join(out_dir, "figures")
    os.makedirs(fig_dir, exist_ok=True)

    timer = pc.Timer()

    print("=" * 68)
    print("B4 参数调优效果自动化验证 (Week5/6 终版)  experiment_id=%s  mode=%s"
          % (exp, b4["mode"]))
    print("=" * 68)

    # ---- 1) Week4 流程（向后兼容） ----
    res_df, res_path, rep_path, executed, skipped = timer.measure(
        "week4_legacy_validation", run_validation, cfg, ROOT)
    print("[Week4流程] 已批准自动验证: %d 条；转人工审核(高风险): %d 条" % (executed, skipped))

    # ---- 2) 批量执行 Wang Week5/6 真实 trial plan / Pareto 候选 ----
    cases = build_cases_from_baseline(os.path.join(ROOT, b4["baseline_perf_csv"]),
                                       b4["workloads"], mode=b4["mode"])
    batch_df, stab_df = timer.measure("week5_6_batch_trial_run", real_trial_runner.run_batch, cfg, ROOT, cases)
    batch_path = os.path.join(out_dir, "b4_trial_validation_results_%s.csv" % exp)
    batch_df.to_csv(batch_path, index=False, encoding="utf-8-sig")
    stab_path = os.path.join(out_dir, "b4_trial_stability_%s.csv" % exp)
    stab_df.to_csv(stab_path, index=False, encoding="utf-8-sig")
    print("-" * 68)
    print("[批量trial] 共 %d 条：%s" % (len(batch_df), batch_df["status"].value_counts().to_dict()))

    # trial_019 单独确认（Wang 消息里点名要看的那条）
    t019 = batch_df[batch_df["trial_id"] == "trial_019"]
    if not t019.empty:
        r = t019.iloc[0]
        print("[trial_019] status=%s reward=%s rollback=%s verified=%s" %
              (r["status"], r["reward"], r["rollback_status"], r["rollback_verified"]))

    fig_paths = report_visuals.plot_stability_and_convergence(stab_df, fig_dir)
    multidim_md = report_visuals.build_multidim_report(exp, stab_df, batch_df)
    multidim_path = os.path.join(out_dir, "b4_multidim_report_%s.md" % exp)
    with open(multidim_path, "w", encoding="utf-8") as f:
        f.write(multidim_md)

    # ---- 3) Week6 高并发压力测试（框架层面，非真实 OceanBase） ----
    probe_case = cases.get(b4["workloads"][0])
    if probe_case is not None:
        def _work(task_idx):
            policy = dict(parameter_name="_stress_probe", estimated_throughput_gain=0.02,
                          estimated_p95_reduction=0.01)
            return probe_case.run(policy, repeat_index=task_idx)

        tasks = list(range(200))
        stress_results = timer.measure(
            "week6_stress_test", st.run_stress_test, _work, tasks, b4["stress_concurrency_levels"])
        stress_df = __import__("pandas").DataFrame(stress_results)
        stress_csv = os.path.join(out_dir, "b4_stress_test_%s.csv" % exp)
        stress_df.to_csv(stress_csv, index=False, encoding="utf-8-sig")
        _write_stress_report(exp, stress_df, out_dir)
        print("-" * 68)
        print("[压力测试] %s" % stress_df.to_string(index=False))

    # ---- 4) Week6 兼容性测试 ----
    compat_df = pc.check_compatibility(ROOT, b4)
    scenario_mgr = TestCaseManager.from_file(os.path.join(ROOT, "configs", "test_scenarios.json"))
    scenario_compat_df = pc.run_scenario_compat_test(cases, scenario_mgr)
    compat_csv = os.path.join(out_dir, "b4_compatibility_report_%s.csv" % exp)
    combined_compat = __import__("pandas").concat(
        [compat_df.assign(check_type="interface_file"), scenario_compat_df.assign(check_type="scenario")],
        ignore_index=True)
    combined_compat.to_csv(compat_csv, index=False, encoding="utf-8-sig")
    _write_compat_report(exp, compat_df, scenario_compat_df, out_dir)

    # ---- 5) 性能测试报告（框架自身耗时） ----
    _write_perf_report(exp, timer.to_df(), out_dir)

    print("=" * 68)
    print("已输出全部 Week5/6 报告到 outputs/ 目录")
    print("=" * 68)


def _write_stress_report(exp, stress_df, out_dir):
    lines = ["# B4 压力测试报告（框架自身吞吐，非真实 OceanBase 集群）\n",
              "- experiment_id: `%s`\n" % exp,
              "| 并发度 | 任务数 | 耗时(s) | 吞吐(task/s) | 异常数 |",
              "| -- | -- | -- | -- | -- |"]
    for _, r in stress_df.iterrows():
        lines.append("| %d | %d | %.4f | %.2f | %d |" %
                     (r["concurrency"], r["task_count"], r["elapsed_seconds"],
                      r["throughput_per_sec"], r["error_count"]))
    lines.append("\n> 压的是 B4 验证框架本身的调度/计算吞吐（多线程调用 "
                 "`BenchmarkCase.run`），不是真实 OceanBase 集群；接入独立测试租户的 "
                 "`real` 模式后应在真实环境下重跑一遍。\n")
    with open(os.path.join(out_dir, "b4_stress_test_report_%s.md" % exp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _write_compat_report(exp, compat_df, scenario_df, out_dir):
    lines = ["# B4 兼容性测试报告\n", "- experiment_id: `%s`\n" % exp,
              "## 1. 跨组接口文件字段兼容性\n",
              "| 文件 | 存在 | 缺失字段 | 结果 |", "| -- | -- | -- | -- |"]
    for _, r in compat_df.iterrows():
        lines.append("| %s | %s | %s | %s |" % (r["file"], r["exists"], r["missing_columns"], r["status"]))
    lines.append("\n## 2. 多场景兼容性（test_case_manager 里的每个场景各跑一次）\n")
    lines.append("| 场景 | workload | 结果 |")
    lines.append("| -- | -- | -- |")
    for _, r in scenario_df.iterrows():
        lines.append("| %s | %s | %s |" % (r["scenario_id"], r["workload_type"], r["status"]))
    fail = (compat_df["status"] == "FAIL").sum() + scenario_df["status"].astype(str).str.startswith("FAIL").sum()
    lines.append("\n**结论**: %s\n" % ("全部通过" if fail == 0 else "有 %d 项不通过，见上表" % fail))
    with open(os.path.join(out_dir, "b4_compatibility_report_%s.md" % exp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _write_perf_report(exp, timer_df, out_dir):
    lines = ["# B4 性能测试报告（框架各阶段耗时）\n", "- experiment_id: `%s`\n" % exp,
              "| 阶段 | 耗时(s) |", "| -- | -- |"]
    for _, r in timer_df.iterrows():
        lines.append("| %s | %.4f |" % (r["step"], r["elapsed_seconds"]))
    lines.append("\n> 计时对象是本机 Python 框架代码本身的执行耗时（数据加载、批量调度、"
                 "压力测试等），不是真实 OceanBase SQL 执行时间；用于跟踪框架性能随规模"
                 "变化的趋势，不是数据库性能基准。\n")
    with open(os.path.join(out_dir, "b4_performance_report_%s.md" % exp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


if __name__ == "__main__":
    main()
