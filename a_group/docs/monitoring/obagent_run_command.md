# OBAgent 启动配置说明

## 1. 背景

A组本地 OceanBase 实验环境中，OBAgent 用于暴露 OceanBase 监控指标，并由 Prometheus 进行采集。

当前实验环境使用 Docker 单机 OceanBase：

```text
container_name: obstandalone
network: ob-monitor
OceanBase SQL port: 2881
OBAgent metrics port: 8088
```

## 2. 推荐启动命令

```bash
docker rm -f obagent 2>/dev/null || true

OB_SVR_IP=$(docker exec obstandalone obclient \
  -h127.0.0.1 -P2881 -uroot@sys -p123456 -N -B -A \
  -e "SELECT svr_ip FROM oceanbase.DBA_OB_SERVERS LIMIT 1;" 2>/dev/null | tail -1)

if [ -z "$OB_SVR_IP" ]; then
  OB_SVR_IP=$(docker exec obstandalone hostname -i | awk '{print $1}')
fi

docker run -d \
  --name obagent \
  --network container:obstandalone \
  -e MONITOR_USER='root@sys' \
  -e MONITOR_PASSWORD='123456' \
  -e HOST_IP="$OB_SVR_IP" \
  -e CLUSTER_ID='1' \
  -e CLUSTER_NAME='obstandalone' \
  -e ZONE_NAME='zone1' \
  oceanbase/obagent:4.2.3-200000032025071420
```

## 3. 指标端点

OBAgent 启动后主要暴露以下指标端点：

```text
/metrics/stat
/metrics/node/ob
/metrics/ob/basic
/metrics/ob/extra
```

## 4. 验证方式

```bash
curl http://127.0.0.1:8088/metrics/ob/basic | head
curl http://127.0.0.1:8088/metrics/ob/extra | head
```

如果使用 `--network container:obstandalone`，8088 端口是否能从宿主机直接访问取决于容器网络与端口映射设置；Prometheus 容器可通过 `obstandalone:8088` 访问。
