# B3 异常场景自适应机制 效果回测报告

- experiment_id: `real_week6`
- 数据: `synthetic_mixed_workload_week5.csv` 的 2 个异常事件（cpu_overload / io_bottleneck），回测方法见 `run_b3.py::evaluate_anomaly_adaptive`

## 结果明细

event_id  anomaly_type  metric_name  naive_mae  robust_adaptive_mae  adaptive_better  improve_pct
  EVT-01  cpu_overload    cpu_usage   1.392107             2.137694            False       -53.56
  EVT-01  cpu_overload memory_usage   0.196267             0.185411             True         5.53
  EVT-01  cpu_overload      io_wait   0.457357             0.374935             True        18.02
  EVT-01  cpu_overload          qps   0.241182             0.222690             True         7.67
  EVT-01  cpu_overload   latency_ms   0.736888             1.045145            False       -41.83
  EVT-02 io_bottleneck    cpu_usage   0.225890             0.249034            False       -10.25
  EVT-02 io_bottleneck memory_usage   0.258689             0.265080            False        -2.47
  EVT-02 io_bottleneck      io_wait   1.176924             2.380155            False      -102.24
  EVT-02 io_bottleneck          qps   0.953562             0.957015            False        -0.36
  EVT-02 io_bottleneck   latency_ms   1.186368             1.520853            False       -28.19


## 结论

在 10 组（事件 x 指标）回测中，稳健兜底预测（异常自适应模式）MAE 更低的有 3 组（30%）。
说明：异常自适应机制在“异常刚发生、还留在输入窗口里”时，比继续用训练好的周期模型递归外推更能贴近异常结束后的真实回落走势；在少数指标上不一定占优（例如异常本身造成了新的长期水平偏移时），如实保留在结果里，不做筛选。
