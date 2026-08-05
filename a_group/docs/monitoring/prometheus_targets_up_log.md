# Prometheus Targets UP 验证记录模板

## 1. 验证目标

确认 Prometheus 能够正常 scrape OBAgent 暴露的 OceanBase 监控指标。

## 2. 预期 Targets

```text
obagent-stat
obagent-node-ob
obagent-ob-basic
obagent-ob-extra
```

## 3. 预期状态

```text
UP = 1
```

## 4. 查询命令

```bash
curl -sG http://localhost:9090/api/v1/query \
  --data-urlencode 'query=up'
```

## 5. 预期结果示例

```text
up{job="obagent-stat", instance="obstandalone:8088"} 1
up{job="obagent-node-ob", instance="obstandalone:8088"} 1
up{job="obagent-ob-basic", instance="obstandalone:8088"} 1
up{job="obagent-ob-extra", instance="obstandalone:8088"} 1
```

## 6. 说明

本文件为 Prometheus targets UP 的日志说明模板。实际截图需要在本地 Prometheus 页面中截取：

```text
http://localhost:9090/targets
```

建议截图保存为：

```text
monitoring/screenshots_required/prometheus_targets_up.png
```
