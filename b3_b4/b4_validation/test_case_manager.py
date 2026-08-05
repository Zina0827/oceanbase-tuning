# -*- coding: utf-8 -*-
"""
B4 测试用例管理模块
====================
用一份可编辑的 JSON 描述"负载场景 + 验证流程配置"，新增/修改一个验证场景
（比如新的 workload、更多重复次数、更高的推广门槛）不用改代码，改
configs/test_scenarios.json 就行。

场景字段：
  scenario_id                  唯一 ID
  workload_type                TPC-C / TPC-H
  repeat_runs                  该场景下每条策略重复跑几次
  promote_min_throughput_gain  推广门槛：吞吐提升下限
  promote_min_reward           推广门槛：reward 下限
  description                  场景说明
"""
import json
import os


class TestCaseManager:
    def __init__(self, scenarios=None):
        self.scenarios = {s["scenario_id"]: s for s in (scenarios or [])}

    @classmethod
    def from_file(cls, path):
        if not path or not os.path.exists(path):
            return cls([])
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls(data)

    def get(self, scenario_id, default=None):
        return self.scenarios.get(scenario_id, default)

    def for_workload(self, workload_type):
        return [s for s in self.scenarios.values() if s.get("workload_type") == workload_type]

    def list_ids(self):
        return list(self.scenarios.keys())

    def add(self, scenario):
        self.scenarios[scenario["scenario_id"]] = scenario

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(list(self.scenarios.values()), f, ensure_ascii=False, indent=2)
