# A组监控链路材料状态说明 v0.2

## 1. 当前状态

A组前期已完成 OceanBase 单机实验环境与监控链路搭建，包括：

- OceanBase Docker 单机环境；
- OBAgent 指标采集；
- Prometheus 指标接入；
- Grafana Dashboard 展示；
- Prometheus targets UP 验证；
- Grafana 可查看 OceanBase 指标。

## 2. 本版本补充内容

本版本补充了以下配置与说明文件：

```text
prometheus.yml
grafana_dashboard_oceanbase_v0.1.json
obagent_run_command.md
docker_commands.md
prometheus_targets_up_log.md
grafana_metrics_checklist.md
```

## 3. 仍需本地补充的内容

截图必须来自本地真实运行页面，因此本包未伪造截图。后续需要补充：

```text
screenshots_required/prometheus_targets_up.png
screenshots_required/grafana_oceanbase_metrics.png
screenshots_required/grafana_prometheus_datasource.png
```

## 4. 说明

当前 Week4 handover 重点是 A1/A2/A3 baseline 链路和接口格式验证。监控链路配置已补充为可复用模板，真实截图需后续根据本地环境补充。
