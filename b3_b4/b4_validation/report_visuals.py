# -*- coding: utf-8 -*-
"""
B4 多维评估可视化
==================
Week5/6 新增：reward 稳定性（均值+误差条）、收敛速度（收敛所需重复轮数）
两张图，配合 real_trial_runner 产出的 stability_df 一起看。
"""
import os


def plot_stability_and_convergence(stab_df, fig_dir, suffix=""):
    if stab_df is None or stab_df.empty:
        return []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return []

    paths = []
    d = stab_df.head(12)
    labels = [str(p)[:16] for p in d["trial_id"]]
    x = range(len(d))

    plt.figure(figsize=(10, 3.5))
    plt.bar(x, d["reward_mean"], yerr=d["reward_std"], capsize=3, color="#3366cc")
    plt.axhline(0, color="gray", ls="--", lw=0.8)
    plt.xticks(list(x), labels, rotation=30, ha="right", fontsize=7)
    plt.ylabel("reward (mean +/- std)")
    plt.title("B4 reward 稳定性（误差条=多轮重复的标准差）")
    plt.tight_layout()
    p1 = os.path.join(fig_dir, "b4_reward_stability%s.png" % suffix)
    plt.savefig(p1, dpi=110)
    plt.close()
    paths.append(p1)

    plt.figure(figsize=(10, 3.5))
    plt.bar(x, d["convergence_rounds"], color="#dc3912")
    plt.xticks(list(x), labels, rotation=30, ha="right", fontsize=7)
    plt.ylabel("收敛所需重复轮数")
    plt.title("B4 调优收益收敛速度（越低=越快判断出稳定收益）")
    plt.tight_layout()
    p2 = os.path.join(fig_dir, "b4_convergence_speed%s.png" % suffix)
    plt.savefig(p2, dpi=110)
    plt.close()
    paths.append(p2)

    return paths


def build_multidim_report(exp, stab_df, batch_res_df):
    lines = ["# B4 多维评估报告（提升率 / 稳定性 / 收敛速度）\n",
              "- experiment_id: `%s`\n" % exp]

    status_counts = batch_res_df["status"].value_counts()
    lines.append("## 1. 批量调度概况\n")
    lines.append("| 状态 | 数量 |")
    lines.append("| -- | -- |")
    for status, cnt in status_counts.items():
        lines.append("| %s | %d |" % (status, cnt))
    lines.append("")

    if stab_df is not None and not stab_df.empty:
        lines.append("## 2. 多维评估指标（已执行的策略）\n")
        lines.append("| trial_id | 参数 | workload | 提升率(吞吐%) | reward均值 | reward标准差(稳定性) | 收敛轮数 |")
        lines.append("| -- | -- | -- | -- | -- | -- | -- |")
        for _, r in stab_df.iterrows():
            lines.append("| %s | %s | %s | %+.2f | %.4f | %.4f | %d |" %
                         (r["trial_id"], r["parameter_name"], r["workload_type"],
                          r["throughput_gain_pct"], r["reward_mean"], r["reward_std"],
                          r["convergence_rounds"]))
        lines.append("\n> 稳定性=多轮重复的 reward 标准差，越小越稳定；"
                     "收敛轮数=running mean 稳定进入噪声带所需的重复次数，越小=越快能判断出是不是真收益。\n")
    else:
        lines.append("## 2. 多维评估指标\n\n本轮没有策略进入自动执行阶段（都被拒绝/待审核/超出安全边界）。\n")

    return "\n".join(lines)
