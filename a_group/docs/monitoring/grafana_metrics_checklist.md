# Grafana OceanBase 指标截图清单

## 1. 截图目的

用于证明 Grafana 已经成功连接 Prometheus，并能够展示 OceanBase 相关监控指标。

## 2. 建议截图页面

### 2.1 Prometheus Data Source

截图内容：

- Grafana Data Sources 页面；
- Prometheus 数据源连接成功；
- URL 指向 `http://prometheus:9090` 或 `http://localhost:9090`。

建议文件名：

```text
monitoring/screenshots_required/grafana_prometheus_datasource.png
```

### 2.2 OceanBase Dashboard

截图内容：

至少包含以下指标中的 3-5 个：

```text
oceanbase_connectivity
ob_active_session_num
ob_all_session_num
ob_plan_cache_access_total
ob_plan_cache_hit_total
ob_memstore_active_bytes
ob_waitevent_wait_seconds_total
ob_disk_free_bytes
process_cpu_seconds_total
```

建议文件名：

```text
monitoring/screenshots_required/grafana_oceanbase_metrics.png
```

### 2.3 Prometheus Targets UP

截图内容：

Prometheus `/targets` 页面中以下 jobs 均为 UP：

```text
obagent-stat
obagent-node-ob
obagent-ob-basic
obagent-ob-extra
```

建议文件名：

```text
monitoring/screenshots_required/prometheus_targets_up.png
```

## 3. 当前说明

本包已补充 Grafana Dashboard JSON 模板：

```text
monitoring/grafana_dashboard_oceanbase_v0.1.json
```

真实截图需要在本地环境运行后补充。
