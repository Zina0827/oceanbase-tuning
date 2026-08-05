#!/usr/bin/env python3
"""Generate Week6 natural-language diagnosis report for A group."""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[4]
A_GROUP = REPO_ROOT / "a_group"
RESULTS = A_GROUP / "results" / "week6"
DOCS = A_GROUP / "docs" / "week6"
INTERFACES = A_GROUP / "interfaces" / "week6"

EVENT_JSON = INTERFACES / "anomaly_event_realistic_scenario_week6.json"
SUMMARY_JSON = RESULTS / "a2_threshold_attention_summary_v1.json"
REPORT_JSON = RESULTS / "a_group_diagnosis_report_v1.json"
REPORT_MD = DOCS / "a_group_diagnosis_report_v1.md"


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_prompt(event: dict[str, Any], summary: dict[str, Any]) -> str:
    return f"""
你是 OceanBase 异常诊断助手。请基于以下结构化事件生成中文诊断报告。

要求：
1. 必须包含异常描述、根因分析、影响范围、处置建议。
2. 必须明确这是 Week6 可复现实验场景，不要说成生产真实故障。
3. 根因分析必须引用 causal_path。
4. 处置建议必须包含先观测后调参、触发 B1/B2 安全调优、回滚验证。
5. 不要编造没有给出的指标。

异常事件：
{json.dumps(event, ensure_ascii=False, indent=2)}

A2 阈值与检测摘要：
{json.dumps(summary, ensure_ascii=False, indent=2)}
""".strip()


def call_ollama(prompt: str, model: str, base_url: str, timeout: int) -> tuple[str, str]:
    payload = json.dumps({"model": model, "prompt": prompt, "stream": False}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        return str(body.get("response", "")).strip(), "ollama_success"
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return "", f"ollama_unavailable:{type(exc).__name__}"


def template_report(event: dict[str, Any], summary: dict[str, Any]) -> str:
    paths = event.get("root_cause_paths", [])
    path_lines = []
    for item in paths[:5]:
        path_lines.append(
            f"- Top{item['rank']} `{item['metric_name']}`，贡献度 {item['contribution']:.3f}，"
            f"传播路径：{item['causal_path']}。"
        )
    return "\n".join(
        [
            "## 异常描述",
            "",
            f"检测到 `{event['anomaly_type']}` 场景异常，时间为 `{event['timestamp']}`，异常分数为 `{event['anomaly_score']}`。该事件来自 Week6 可复现实验场景，不是生产真实故障。",
            "",
            "## 根因分析",
            "",
            *path_lines,
            "",
            "## 影响范围",
            "",
            f"影响范围包括：{', '.join(event.get('affected_scope', []))}。A2 本轮阈值策略为 `{summary.get('strategy')}`，检测 F1 为 `{summary.get('f1')}`。",
            "",
            "## 处置建议",
            "",
            "- 先确认 Prometheus/Grafana 中对应指标是否持续异常，避免单点噪声触发误调参。",
            "- 将该 anomaly_event 交给 B1/B2，按 allowlist、安全边界、噪声地板和回滚策略生成候选。",
            "- 若进入真实调参，必须执行 before workload、ALTER SYSTEM、after workload、reward 计算、参数回滚和 SHOW PARAMETERS 回滚验证。",
        ]
    )


def ensure_safety_text(text: str, event: dict[str, Any] | None = None) -> tuple[str, bool]:
    changed = False
    additions = []
    if "不是生产真实故障" not in text and "可复现实验场景" not in text:
        additions.append("说明：该报告基于 Week6 可复现实验场景生成，不是生产真实故障。")
        changed = True
    if "回滚" not in text:
        additions.append("安全要求：触发 B1/B2 后必须保留回滚方案，并查询实际参数值确认回滚成功。")
        changed = True
    if "B1/B2" not in text:
        additions.append("联动建议：将 anomaly_event 传递给 B1/B2 安全调优模块。")
        changed = True
    if event and "causal_path" not in text and "传播路径" not in text:
        paths = []
        for item in event.get("root_cause_paths", [])[:5]:
            paths.append(f"{item['metric_name']}: causal_path={item['causal_path']}")
        if paths:
            additions.append("可追溯根因传播路径：" + "；".join(paths) + "。")
            changed = True
    if additions:
        text = text.rstrip() + "\n\n## 安全补充\n\n" + "\n".join(f"- {item}" for item in additions)
    return text, changed


def run(args: argparse.Namespace) -> dict[str, Any]:
    event = read_json(Path(args.event))
    summary = read_json(Path(args.summary))
    prompt = build_prompt(event, summary)
    report_text = ""
    provider_status = "template_forced"
    source = "local_template_fallback"
    if args.provider == "ollama":
        report_text, provider_status = call_ollama(prompt, args.model, args.base_url, args.timeout)
        if report_text:
            source = "open_source_llm"
    if not report_text:
        report_text = template_report(event, summary)
    report_text, postprocessed = ensure_safety_text(report_text, event)
    if postprocessed and source == "open_source_llm":
        source = "open_source_llm_with_safety_postprocess"
    payload = {
        "generated_at": args.generated_at,
        "provider": args.provider,
        "model": args.model,
        "provider_status": provider_status,
        "advice_source": source,
        "event_id": event.get("anomaly_id"),
        "report": report_text,
    }
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_MD.write_text(
        "\n".join(
            [
                "# A组 Week6 自然语言异常诊断报告 v1",
                "",
                f"- provider：`{args.provider}`",
                f"- model：`{args.model}`",
                f"- provider_status：`{provider_status}`",
                f"- advice_source：`{source}`",
                "",
                report_text,
                "",
            ]
        ),
        encoding="utf-8",
    )
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", default=str(EVENT_JSON))
    parser.add_argument("--summary", default=str(SUMMARY_JSON))
    parser.add_argument("--provider", choices=["template", "ollama"], default="ollama")
    parser.add_argument("--model", default="qwen2.5:0.5b")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--generated-at", default="2026-08-05T18:00:00")
    return parser.parse_args()


def main() -> int:
    result = run(parse_args())
    print(json.dumps({k: v for k, v in result.items() if k != "report"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
