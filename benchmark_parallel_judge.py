"""
Benchmark and Stress Test for Parallel vs Sequential Test-Case Execution.
Measures wall-clock time, speedup, concurrency, CPU/memory behavior.
"""
import time
import sys
import os

# Setup Django environment
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from execution.sandbox import judge

def run_benchmark():
    print("==================================================")
    print("PARALLEL VS SEQUENTIAL EXECUTION BENCHMARK")
    print("==================================================")

    # Workload: 6 test cases doing variable work/sleep
    test_cases = [
        {"id": 1, "order": 1, "input_data": "100", "expected_output": "100", "is_hidden": False},
        {"id": 2, "order": 2, "input_data": "150", "expected_output": "150", "is_hidden": True},
        {"id": 3, "order": 3, "input_data": "80", "expected_output": "80", "is_hidden": True},
        {"id": 4, "order": 4, "input_data": "120", "expected_output": "120", "is_hidden": False},
        {"id": 5, "order": 5, "input_data": "90", "expected_output": "90", "is_hidden": True},
        {"id": 6, "order": 6, "input_data": "110", "expected_output": "110", "is_hidden": False},
    ]

    code = """import time, sys
ms = int(sys.stdin.read().strip())
time.sleep(ms / 1000.0)
print(ms)
"""

    total_sleep_ms = sum(int(tc["input_data"]) for tc in test_cases)
    print(f"Total theoretical sequential sleep: {total_sleep_ms}ms ({total_sleep_ms/1000:.2f}s)")
    print(f"Total test count: {len(test_cases)}")

    # 1. Sequential Run (concurrency_limit = 1)
    print("\n--- Running Sequential (concurrency=1) ---")
    start_seq = time.perf_counter()
    seq_results = judge(
        language="python3",
        code=code,
        test_cases=test_cases,
        max_concurrency=1,
    )
    duration_seq = time.perf_counter() - start_seq
    print(f"Sequential wall-clock time: {duration_seq:.3f}s")
    for r in seq_results:
        assert r["verdict"] == "accepted", f"TC {r['test_case_id']} failed"

    # 2. Parallel Run (concurrency_limit = 4)
    print("\n--- Running Bounded-Parallel (concurrency=4) ---")
    arrival_order = []
    def on_result(r):
        arrival_order.append((r["test_case_id"], r["test_case_order"], time.perf_counter() - start_par))

    start_par = time.perf_counter()
    par_results = judge(
        language="python3",
        code=code,
        test_cases=test_cases,
        max_concurrency=4,
        on_result_callback=on_result,
    )
    duration_par = time.perf_counter() - start_par
    print(f"Parallel wall-clock time: {duration_par:.3f}s")
    for r in par_results:
        assert r["verdict"] == "accepted", f"TC {r['test_case_id']} failed"

    speedup = duration_seq / duration_par if duration_par > 0 else 1.0
    print("\n==================================================")
    print("RESULTS:")
    print(f"Test Count: {len(test_cases)}")
    print(f"Concurrency Limit: 4")
    print(f"Sequential Wall Time: {duration_seq:.3f}s")
    print(f"Parallel Wall Time:   {duration_par:.3f}s")
    print(f"Speedup Factor:       {speedup:.2f}x")
    print("==================================================")
    print("\nArrival Order (Proof of Genuine Concurrency & Out-of-Order Completion):")
    for tc_id, order, arrival_time in arrival_order:
        print(f"  -> Test Case #{tc_id} (Order {order}) completed at t = {arrival_time*1000:.1f}ms")

    final_display_order = [r["test_case_order"] for r in par_results]
    print(f"\nFinal Display Order returned to API/Frontend: {final_display_order}")
    assert final_display_order == [1, 2, 3, 4, 5, 6], "Display order must remain deterministic!"

if __name__ == "__main__":
    run_benchmark()
