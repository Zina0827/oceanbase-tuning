# -*- coding: utf-8 -*-
"""
B4 自动化验证平台 —— 高并发压力测试
========================================
说明：这里压测的是"B4 验证框架本身的调度/计算吞吐"，不是真实 OceanBase 集群
（没有真实租户可压，压真库需要独立测试租户，见 benchmark_cases.py 的 real
钩子）。用多线程并发跑同一个验证任务，观察框架在不同并发度下的总耗时、
吞吐（task/s）与是否有异常，作为框架层面的压力测试结论；接入真实租户后
应在真实环境下重跑一遍压力测试。
"""
import time
import concurrent.futures as cf


def run_stress_test(work_fn, tasks, concurrency_levels):
    """对每个并发度跑一遍全部 tasks，记录耗时/吞吐/异常数。"""
    results = []
    for level in concurrency_levels:
        errors = 0
        t0 = time.perf_counter()
        with cf.ThreadPoolExecutor(max_workers=level) as ex:
            futs = [ex.submit(work_fn, t) for t in tasks]
            for fut in cf.as_completed(futs):
                try:
                    fut.result()
                except Exception:
                    errors += 1
        elapsed = time.perf_counter() - t0
        throughput = len(tasks) / elapsed if elapsed > 0 else float("inf")
        results.append({
            "concurrency": level, "task_count": len(tasks),
            "elapsed_seconds": round(elapsed, 4), "throughput_per_sec": round(throughput, 2),
            "error_count": errors,
        })
    return results
