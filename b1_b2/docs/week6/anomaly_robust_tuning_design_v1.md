# Week6 异常场景调优鲁棒性设计 v1

## 目标

补齐异常场景下调优鲁棒性设计。当前没有伪造 A 组真实异常事件，先给出接口级联动和安全处理策略，等待 Wu 提供异常 JSON 后接入。

## 异常触发输入

A 组建议提供字段：`anomaly_id`、`timestamp`、`workload_type`、`anomaly_type`、`severity`、`root_cause_metrics`、`affected_scope`、`suggested_direction`。

## 异常到参数类别映射

| anomaly_type | B1/B2 处理方向 | 参数类别 |
|---|---|---|
| high_latency | 优先降低 P95/P99 | SQL执行、磁盘IO、CPU调度 |
| low_qps | 优先提升吞吐 | CPU调度、日志写入、并发控制 |
| high_io | 降低 IO 压力 | 磁盘IO、日志盘阈值、压缩/归档需人工审批 |
| log_disk_pressure | 控制日志盘水位 | log_disk_* allowlist 参数 |
| memory_pressure | 进入人工审批 | 内存管理参数，暂不自动执行 |

## 鲁棒性策略

- 所有异常触发候选仍必须通过 allowlist、INT 类型、安全边界、rollback_value 和 requires_approval 检查。
- HIGH 敏感参数每轮最多执行 1-2 条 trial。
- reward 小于噪声地板 95% band 时，不判定为稳定收益。
- 带单位、枚举、布尔、压缩、加密、归档、保留期参数默认拒绝自动执行。
- B4 必须执行 before workload、ALTER SYSTEM、after workload、reward、rollback、SHOW PARAMETERS 回滚确认。

## 当前边界

这是一份接口级鲁棒性设计，不是已完成的真实异常联调结果。最终联调需要 Wu 提供异常样例，Huang/B4 提供验证反馈。
