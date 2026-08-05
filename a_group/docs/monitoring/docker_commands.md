# Docker 环境与监控链路启动命令

## 1. 启动 Docker Desktop

```bash
open -a Docker
until docker info >/dev/null 2>&1; do sleep 5; done
```

## 2. 启动 OceanBase

```bash
docker start obstandalone
sleep 60

docker exec obstandalone obclient \
  -h127.0.0.1 -P2881 -uroot@sys -p123456 -A \
  -e "SELECT VERSION();"
```

## 3. 启动 OBAgent / Prometheus / Grafana

```bash
docker start obagent 2>/dev/null || true
docker start prometheus 2>/dev/null || true
docker start grafana 2>/dev/null || true
```

## 4. 查看容器状态

```bash
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'
```

## 5. 检查 Prometheus 是否可访问

```bash
curl -sG http://localhost:9090/api/v1/query \
  --data-urlencode 'query=up' | head -c 1000
```

## 6. 检查 OceanBase 指标是否存在

```bash
curl -sG http://localhost:9090/api/v1/query \
  --data-urlencode 'query=ob_active_session_num' | head -c 1000

curl -sG http://localhost:9090/api/v1/query \
  --data-urlencode 'query=ob_plan_cache_access_total' | head -c 1000
```

## 7. Grafana

默认访问地址：

```text
http://localhost:3000
```

Prometheus 数据源：

```text
http://prometheus:9090
```

如果 Grafana 在宿主机直接配置，也可以使用：

```text
http://localhost:9090
```
