# B3/B4 部署指南

## 1. 环境要求

- Python 3.10+
- 依赖见 `requirements.txt`：`pandas / numpy / scikit-learn / matplotlib`
  （无需 GPU / PyTorch，`b3_forecast` 是 numpy/sklearn 的轻量实现）

## 2. 目录前置条件

`b3_b4/` 必须和 `b1_b2/`（Wang 的模块）保持同一个上级目录（都在
`oceanbase-tuning-main/` 下），因为 `config.json` 里 B4 的以下路径是相对
`b1_b2` 写的：

```
"real_trial_plan_csv": "../b1_b2/results/week5/real_parameter_trial_plan.csv",
"pareto_candidates_csv": "../b1_b2/results/week6/pareto_candidates_v1.csv",
"safety_boundary_csv": "../b1_b2/interfaces/week5/b1_dynamic_safety_boundary_week5.csv",
"noise_floor_csv": "../b1_b2/results/week6/noise_floor_summary_v1.csv",
"bo_rejections_csv": "../b1_b2/results/week6/bo_rejections_v1.csv"
```

如果把 `b3_b4/` 单独拷出来用，要么把这些路径改成绝对路径，要么把
`b1_b2/` 对应文件拷到 `b3_b4/inputs/` 下并改路径。

## 3. 首次部署步骤

```bash
cd oceanbase-tuning-main/b3_b4
pip install -r requirements.txt
python scripts/gen_mixed_workload_data.py   # 生成模拟数据（仅需跑一次，除非改了生成参数）
python run_all.py                           # 跑 B3 + B4，结果在 outputs/
```

## 4. 升级到真实数据/真实环境时要改的地方

| 场景 | 改动位置 |
| -- | -- |
| Wu 提供了真实混合负载/异常数据 | 用真实文件替换 `config.json` 里 `b3.mixed_workload_csv` / `b3.anomaly_labels_csv` 指向的路径，字段需对齐 `inputs/synthetic_mixed_workload_week5.csv` 的列名 |
| B4 要接真实 OceanBase 租户跑 `real` 模式 | 实现 `b4_validation/benchmark_cases.py::BenchmarkCase._run_real`（里面已经写好了要做的 3 步：ALTER SYSTEM 应用参数 -> 跑 BenchmarkSQL/tpch-obs -> 解析日志 + 执行 rollback_sql），并把 `config.json` 的 `b4.mode` 改成 `"real"` |
| 要接真实开源大模型生成容量报告 | 实现一个 `llm_client` 对象（提供 `.generate(exp_id, dataset_label, metric_summaries, warnings)` 方法），调用 `capacity_advisor.generate_capacity_report(..., llm_client=your_client)` |
| Wang 的 B1/B2 接口文件路径变了 | 改 `config.json` 里 `b4` 下面那几个 `..._csv` 路径 |

## 5. 常见部署问题

- **`ModuleNotFoundError: No module named 'b3_forecast'`**：必须在 `b3_b4/`
  目录下用 `python -m b3_forecast.run_b3` 的模块方式运行，不能直接
  `python b3_forecast/run_b3.py`（相对导入依赖包路径）。`run_all.py` 已经
  处理好了这个问题，直接 `python run_all.py` 即可。
- **中文在 Windows cmd 里显示乱码**：cmd 默认代码页不是 UTF-8，先执行
  `chcp 65001` 切到 UTF-8 代码页（详见用户手册"cmd 运行方法"一节），
  不影响输出文件本身的编码（文件都是 UTF-8）。
- **画图报 `Glyph ... missing from font`警告**：matplotlib 默认字体不含
  中文字形，图例/标题里的中文字符可能显示为方块；不影响数据正确性，
  是纯展示问题，需要中文正常显示时可以装一个中文字体并在代码里指定
  `plt.rcParams['font.sans-serif']`。
