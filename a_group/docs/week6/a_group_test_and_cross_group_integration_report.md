# A组 Week6 全场景测试与跨组联调报告

## 1. 测试范围

本轮测试覆盖 A1/A2/A3 内部链路与 A3 到 B1/B2 的接口转换。

```text
A1 scenario feature table
  -> A2 adaptive threshold + attention contribution
  -> A3 causal root-cause paths
  -> A3 anomaly_event
  -> B1/B2 anomaly robust tuning input
```

## 2. 场景测试

| 场景 | 覆盖状态 | 说明 |
|---|---|---|
| 极端高负载 | 已覆盖 | `mixed_high_load`、`cpu_saturation` |
| 单节点故障 | 部分覆盖 | 当前用指标级异常模拟，未真实 kill 节点 |
| 网络分区 | 已覆盖演示 | `network_partition`，通过 `network_rtt_ms` 与 `qps` 异常模拟 |
| 指标缺失 | 已覆盖 | `metric_missing`，注入 `io_wait`、`network_rtt_ms` 缺失 |
| IO 抖动 | 已覆盖 | `io_wait_spike` |
| 内存压力 | 已覆盖 | `memory_pressure` |
| SQL 计划缓存异常 | 已覆盖 | `plan_cache_miss` |
| 活跃会话突增 | 已覆盖 | `active_session_surge` |
| 磁盘水位异常 | 已覆盖 | `disk_usage_high` |
| 吞吐下降 | 已覆盖 | `qps_drop` |

## 3. 功能测试结果

执行命令：

```bash
python3 -m pytest a_group/code/tests
```

覆盖测试：

- A1 预处理。
- A3 到 B1/B2 anomaly_event 转换。
- Week6 10 类异常场景生成。
- Week6 因果路径可追溯。
- Week6 自然语言诊断报告必要章节。

## 4. 性能与稳定性测试

当前 synthetic suite 规模为 360 个时间点、12 个指标、10 类异常。该规模可在本机快速完成链路验证，适合最终演示，不适合声称生产压力测试。

稳定性边界：

- 指标缺失场景不会中断 A2 score 生成。
- A3 即使没有检测标签，也会回退选择 anomaly_score 最大的点进行根因输出。
- LLM 服务不可用时，诊断报告脚本会回退到本地模板，并标记 `local_template_fallback`。

## 5. A3 -> B1/B2 联调接口

接口文件：

```text
a_group/interfaces/week6/anomaly_event_realistic_scenario_week6.json
```

关键字段：

| 字段 | 用途 |
|---|---|
| `anomaly_id` | 异常事件唯一 ID |
| `timestamp` | 异常触发时间 |
| `anomaly_type` | B1/B2 匹配调优场景 |
| `severity` | B1/B2 判断是否触发保守调优 |
| `root_cause_paths` | 可追溯根因传播路径 |
| `affected_scope` | B1/B2 映射参数类别 |
| `suggested_direction` | 当前固定为 `trigger_b1_b2_safe_tuning` |
| `data_status` | 当前为 synthetic demo，不是生产真实数据 |

## 6. 端到端演示方式

推荐演示顺序：

```bash
python3 a_group/code/scripts/week6/build_anomaly_scenarios.py
python3 a_group/code/scripts/week6/causal_root_cause_v1.py
python3 a_group/code/scripts/week6/generate_diagnosis_report_v1.py --provider ollama --model qwen2.5:0.5b
python3 b1_b2/code/scripts/week6/offline_rl_strategy_v2.py
```

讲解链路：

1. A2 检测到 `cpu_saturation` 异常。
2. A3 给出 `cpu_usage -> latency_ms`、`thread_queue_len -> latency_ms` 等传播路径。
3. A3 输出 anomaly_event。
4. B1/B2 读取异常类型、影响范围和根因指标，进入安全候选生成。
5. B4 对候选做 simulation 或后续真实验证。

## 7. Bug 闭环记录

| 问题 | 处理 |
|---|---|
| 根因排序将 `latency_ms` 作为 Top1 | 已修复。A3 排序优先非结果指标，结果指标保留为影响节点 |
| 小模型可能遗漏回滚/数据状态/causal_path | 已修复。诊断报告加入安全后处理，缺失时自动补齐 |
| 指标缺失可能影响异常分数 | 已处理。缺失指标以固定缺失贡献进入 score，不中断 pipeline |

## 8. 当前限制

- 未完成真实 Prometheus 24 小时采集。
- 未完成真实 kill 节点或网络隔离注入。
- 未完成生产级 Precision/Recall/F1 验证。
- B4 real mode 仍需 B4 组继续补齐；当前 A 组提供 anomaly_event 和演示链路。

