#!/usr/bin/env python3
"""Generate natural-language tuning advice for Week6 candidates.

This is a local rule/template generator. It produces LLM-style advice without
calling an external model, so the output is reproducible and safe to commit.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pandas as pd


ROOT = Path(__file__).resolve().parents[3]
WEEK5_INTERFACES = ROOT / "interfaces" / "week5"
WEEK6_RESULTS = ROOT / "results" / "week6"
WEEK6_DOCS = ROOT / "docs" / "week6"

ADVICE_JSON = WEEK6_RESULTS / "tuning_advice_v1.json"
ADVICE_MD = WEEK6_DOCS / "tuning_advice_report_v1.md"
ROBUSTNESS_MD = WEEK6_DOCS / "anomaly_robust_tuning_design_v1.md"


PARAM_KNOWLEDGE = {
    "log_disk_utilization_limit_threshold": {
        "meaning": "日志盘利用率达到该上限附近时，系统会限制继续提交或接收日志。",
        "effect": "影响写事务路径、日志盘压力和延迟抖动。",
        "risk": "设置过低可能过早触发写入限制，设置过高可能增加日志盘耗尽风险。",
    },
    "log_disk_utilization_threshold": {
        "meaning": "日志文件复用前的日志盘利用率阈值，必须低于 limit threshold。",
        "effect": "影响日志回收、日志盘水位和写入稳定性。",
        "risk": "设置过低可能增加回收压力，设置过高可能延后日志复用。",
    },
    "log_disk_throttling_percentage": {
        "meaning": "日志盘写入限流触发阈值，100 表示关闭 writing limit。",
        "effect": "影响日志写入限流触发时机，对延迟和吞吐波动敏感。",
        "risk": "调低可能更早限流，调高可能放大日志盘压力；需要结合噪声地板重复验证。",
    },
}


def read_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path, dtype=str).fillna("")


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value == "" or pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def boundary_map() -> dict[str, dict[str, str]]:
    rows = read_csv(WEEK5_INTERFACES / "b1_dynamic_safety_boundary_week5.csv")
    return {row["parameter_name"]: row.to_dict() for _, row in rows.iterrows()}


def noise_summary() -> dict[str, dict[str, str]]:
    rows = read_csv(WEEK6_RESULTS / "noise_floor_summary_v1.csv")
    return {row["config_id"]: row.to_dict() for _, row in rows.iterrows()}


def significance_hint(candidate: dict[str, str], noise: dict[str, dict[str, str]]) -> str:
    parameter = candidate["parameter_name"]
    new_value = candidate["new_value"]
    key = f"candidate_{parameter}_{new_value}"
    matching = [row for config_id, row in noise.items() if parameter in config_id and config_id.endswith(f"_{new_value}")]
    if not matching:
        return "当前候选尚无重复噪声测试，真实收益需要 B4 重复验证。"
    row = matching[0]
    band = to_float(row.get("reward_noise_band_95pct"))
    mean = to_float(row.get("reward_mean"))
    return (
        f"已有重复测试：reward_mean={mean:.6f}，95% 噪声带约 {band:.6f}。"
        "若单次收益小于该噪声带，不应认定为稳定提升。"
    )


def build_advice() -> list[dict[str, Any]]:
    candidates = read_csv(WEEK6_RESULTS / "pareto_candidates_v1.csv")
    boundaries = boundary_map()
    noise = noise_summary()
    advice: list[dict[str, Any]] = []
    for _, row in candidates.iterrows():
        parameter = row["parameter_name"]
        boundary = boundaries.get(parameter, {})
        knowledge = PARAM_KNOWLEDGE.get(
            parameter,
            {
                "meaning": "OceanBase 性能相关参数。",
                "effect": "可能影响吞吐、延迟或资源使用。",
                "risk": "需要通过安全边界和回滚机制控制风险。",
            },
        )
        reason = (
            f"多目标 BO 将该候选放入 Pareto 集：预计 qps_gain={row['qps_gain_mu']}，"
            f"p95_reduction={row['p95_reduction_mu']}，reward={row['reward_mu']}，"
            f"resource_cost_proxy={row['resource_cost_proxy']}。"
        )
        advice.append(
            {
                "trial_id": row["trial_id"],
                "parameter_name": parameter,
                "current_value": row["old_value"],
                "candidate_value": row["new_value"],
                "safe_min": row["safe_min"],
                "safe_max": row["safe_max"],
                "sensitivity_level": boundary.get("sensitivity_level", ""),
                "risk_level": boundary.get("risk_level", ""),
                "requires_approval": boundary.get("requires_approval", ""),
                "meaning": knowledge["meaning"],
                "adjustment_reason": reason,
                "expected_effect": knowledge["effect"],
                "risk_notice": knowledge["risk"],
                "noise_floor_notice": significance_hint(row.to_dict(), noise),
                "rollback_plan": f"执行后必须回滚到 {boundary.get('rollback_value', row['old_value'])}，并通过 SHOW PARAMETERS 查询确认。",
                "execution_advice": "建议由 B4 每次只执行 1 个参数变更，至少重复 3 次后再判断收益是否超过噪声地板。",
            }
        )
    return advice


def write_markdown(advice: list[dict[str, Any]]) -> None:
    lines = [
        "# Week6 自然语言调优建议 v1",
        "",
        "## 说明",
        "",
        "本文件由本地模板生成器根据 Pareto 候选、安全边界和噪声地板结果生成，不调用外部大模型。它模拟 LLM 风格的解释输出，便于最终汇报展示；预测值不等同于真实验证结果。",
        "",
    ]
    for item in advice:
        lines.extend(
            [
                f"## {item['trial_id']} - {item['parameter_name']}",
                "",
                f"- 当前值：{item['current_value']}，候选值：{item['candidate_value']}，安全范围：[{item['safe_min']}, {item['safe_max']}].",
                f"- 参数含义：{item['meaning']}",
                f"- 调整原因：{item['adjustment_reason']}",
                f"- 预期效果：{item['expected_effect']}",
                f"- 风险提示：{item['risk_notice']}",
                f"- 噪声地板：{item['noise_floor_notice']}",
                f"- 回滚方案：{item['rollback_plan']}",
                f"- 执行建议：{item['execution_advice']}",
                "",
            ]
        )
    ADVICE_MD.write_text("\n".join(lines), encoding="utf-8")


def write_robustness_design() -> None:
    lines = [
        "# Week6 异常场景调优鲁棒性设计 v1",
        "",
        "## 目标",
        "",
        "补齐异常场景下调优鲁棒性设计。当前没有伪造 A 组真实异常事件，先给出接口级联动和安全处理策略，等待 Wu 提供异常 JSON 后接入。",
        "",
        "## 异常触发输入",
        "",
        "A 组建议提供字段：`anomaly_id`、`timestamp`、`workload_type`、`anomaly_type`、`severity`、`root_cause_metrics`、`affected_scope`、`suggested_direction`。",
        "",
        "## 异常到参数类别映射",
        "",
        "| anomaly_type | B1/B2 处理方向 | 参数类别 |",
        "|---|---|---|",
        "| high_latency | 优先降低 P95/P99 | SQL执行、磁盘IO、CPU调度 |",
        "| low_qps | 优先提升吞吐 | CPU调度、日志写入、并发控制 |",
        "| high_io | 降低 IO 压力 | 磁盘IO、日志盘阈值、压缩/归档需人工审批 |",
        "| log_disk_pressure | 控制日志盘水位 | log_disk_* allowlist 参数 |",
        "| memory_pressure | 进入人工审批 | 内存管理参数，暂不自动执行 |",
        "",
        "## 鲁棒性策略",
        "",
        "- 所有异常触发候选仍必须通过 allowlist、INT 类型、安全边界、rollback_value 和 requires_approval 检查。",
        "- HIGH 敏感参数每轮最多执行 1-2 条 trial。",
        "- reward 小于噪声地板 95% band 时，不判定为稳定收益。",
        "- 带单位、枚举、布尔、压缩、加密、归档、保留期参数默认拒绝自动执行。",
        "- B4 必须执行 before workload、ALTER SYSTEM、after workload、reward、rollback、SHOW PARAMETERS 回滚确认。",
        "",
        "## 当前边界",
        "",
        "这是一份接口级鲁棒性设计，不是已完成的真实异常联调结果。最终联调需要 Wu 提供异常样例，Huang/B4 提供验证反馈。",
        "",
    ]
    ROBUSTNESS_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    WEEK6_RESULTS.mkdir(parents=True, exist_ok=True)
    WEEK6_DOCS.mkdir(parents=True, exist_ok=True)
    advice = build_advice()
    ADVICE_JSON.write_text(json.dumps(advice, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_markdown(advice)
    write_robustness_design()
    print(json.dumps({"advice_count": len(advice), "output": str(ADVICE_MD)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
