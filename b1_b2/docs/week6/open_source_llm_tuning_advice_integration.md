# Week6 开源大模型自然语言调优建议集成说明

## 目标

将 Week6 多目标贝叶斯优化产生的 Pareto 参数候选、安全边界、噪声地板和回滚要求，转换为自然语言调优建议，覆盖：

- 参数调整原因；
- 预期效果；
- 风险提示；
- 噪声地板解释；
- 回滚方案；
- B4 执行建议。

## 实现位置

```text
b1_b2/code/scripts/week6/generate_tuning_advice_v1.py
```

输出：

```text
b1_b2/results/week6/tuning_advice_v1.json
b1_b2/docs/week6/tuning_advice_report_v1.md
```

## 开源模型接入方式

当前实现优先调用本机 Ollama 服务：

```bash
brew services start ollama
ollama pull qwen2.5:0.5b
python3 b1_b2/code/scripts/week6/generate_tuning_advice_v1.py \
  --provider ollama \
  --model qwen2.5:0.5b
```

也可以通过环境变量切换模型或地址：

```bash
export OLLAMA_BASE_URL=http://127.0.0.1:11434
export OPEN_SOURCE_LLM_MODEL=qwen2.5:0.5b
python3 b1_b2/code/scripts/week6/generate_tuning_advice_v1.py
```

## 安全约束

Prompt 中明确要求模型：

- 不能把 BO 预测说成真实收益；
- 不能把 simulation 结果说成真实执行结果；
- 必须说明风险和回滚方案；
- 必须结合噪声地板判断收益可信度；
- 必须保留 B4 受控验证流程。

## 安全后处理

小模型可能遗漏回滚或噪声地板要求。脚本会对 LLM 输出做安全后处理：如果自然语言建议没有包含回滚、噪声地板或“预测不等于真实收益”的约束，会自动补充对应句子，并把来源标记为：

```text
advice_source = open_source_llm_with_safety_postprocess
```

## 当前运行状态

本机已启动 Ollama，并成功调用 `qwen2.5:0.5b`：

```text
advice_source = open_source_llm_with_safety_postprocess
llm_provider = ollama
llm_model = qwen2.5:0.5b
llm_provider_status = ollama_success
```

这表示“开源大模型自然语言建议接口已经实际跑通”。由于使用的是 0.5B 小模型，输出需要安全后处理兜底；最终汇报时应说明这是本地开源模型 + 安全规则后处理的 v1 实现。

## 当前候选建议摘要

本轮输入来自：

```text
b1_b2/results/week6/pareto_candidates_v1.csv
```

当前候选：

```text
trial_019
log_disk_throttling_percentage: 60 -> 52
```

调优建议核心结论：

- 该参数影响日志盘写入限流触发时机；
- BO 预测它可能带来吞吐和延迟折中收益；
- 真实 trial 最新结果 reward 为负，且噪声地板显示单次收益不足以确认稳定提升；
- 后续应由 B4 受控重复验证，若收益不能超过噪声带，应回滚并降低该候选优先级。
