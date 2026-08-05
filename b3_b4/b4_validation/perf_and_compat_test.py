# -*- coding: utf-8 -*-
"""
Week6：性能测试 + 兼容性测试
==============================
性能测试：给关键步骤（批量 trial 验证、单条验证）计时，看框架本身的处理耗时
（不是真实 OceanBase 的 SQL 执行时间）。
兼容性测试：
  1) 检查 Wang(b1_b2) 提供的关键接口文件字段是否齐全（我们代码依赖的列都在）。
  2) 用 test_case_manager 里的每个场景各跑一次最小验证，确认框架在不同
     workload/repeat_runs/门槛配置下都能跑通，不因为换场景就报错。
"""
import os
import platform
import time

import pandas as pd


REQUIRED_COLUMNS = {
    "real_trial_plan": ["trial_id", "workload_type", "parameter_name", "old_value",
                        "new_value", "rollback_value", "requires_approval"],
    "pareto_candidates": ["trial_id", "workload_type", "parameter_name", "qps_gain_mu",
                          "p95_reduction_mu", "reward_mu", "reward_std"],
    "safety_boundary": ["parameter_name", "safe_min", "safe_max", "requires_approval"],
    "bo_rejections": ["trial_id", "parameter_name", "reject_reason"],
}


def check_compatibility(root, b4_cfg):
    paths = {
        "real_trial_plan": os.path.join(root, b4_cfg["real_trial_plan_csv"]),
        "pareto_candidates": os.path.join(root, b4_cfg["pareto_candidates_csv"]),
        "safety_boundary": os.path.join(root, b4_cfg["safety_boundary_csv"]),
        "bo_rejections": os.path.join(root, b4_cfg["bo_rejections_csv"]),
    }
    rows = []
    for key, path in paths.items():
        if not os.path.exists(path):
            rows.append(dict(file=key, exists=False, missing_columns="(file not found)", status="FAIL"))
            continue
        df = pd.read_csv(path, nrows=5)
        required = REQUIRED_COLUMNS.get(key, [])
        missing = [c for c in required if c not in df.columns]
        rows.append(dict(file=key, exists=True,
                          missing_columns=", ".join(missing) if missing else "-",
                          status="PASS" if not missing else "FAIL"))
    env_row = dict(file="python_env", exists=True,
                   missing_columns="python=%s pandas=%s" % (platform.python_version(), pd.__version__),
                   status="INFO")
    rows.append(env_row)
    return pd.DataFrame(rows)


def run_scenario_compat_test(cases, scenario_manager):
    """对 test_case_manager 里的每个场景各跑一次最小验证，确认不同 workload/
    repeat_runs/门槛配置组合下框架都能跑通。"""
    rows = []
    for sid in scenario_manager.list_ids():
        sc = scenario_manager.get(sid)
        case = cases.get(sc["workload_type"])
        if case is None:
            rows.append(dict(scenario_id=sid, workload_type=sc["workload_type"],
                              status="SKIP(no baseline case)"))
            continue
        try:
            policy = dict(parameter_name="_compat_probe", estimated_throughput_gain=0.02,
                          estimated_p95_reduction=0.01)
            for k in range(int(sc.get("repeat_runs", 1))):
                case.run(policy, repeat_index=k)
            rows.append(dict(scenario_id=sid, workload_type=sc["workload_type"], status="PASS"))
        except Exception as e:
            rows.append(dict(scenario_id=sid, workload_type=sc["workload_type"], status="FAIL(%s)" % e))
    return pd.DataFrame(rows)


class Timer:
    def __init__(self):
        self.records = []

    def measure(self, label, fn, *args, **kwargs):
        t0 = time.perf_counter()
        result = fn(*args, **kwargs)
        elapsed = time.perf_counter() - t0
        self.records.append(dict(step=label, elapsed_seconds=round(elapsed, 4)))
        return result

    def to_df(self):
        return pd.DataFrame(self.records)
