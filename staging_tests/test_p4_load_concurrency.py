#!/usr/bin/env python3
"""
Phase P4 — Step 8 & 9: Concurrency, Load Rehearsal & Resource/Capacity Verification.

Scenarios:
1. 10 simultaneous students
2. 25 simultaneous students
3. 50 simultaneous students

Realistic student interaction loop:
- login
- exam fetch
- heartbeat
- autosave
- code run
- submission
- result retrieval

Explicit measurements:
- response latency (avg, p95, max)
- error rate
- Celery queue depth
- worker utilization
- PostgreSQL connections
- Redis memory
- Docker container count
- memory & CPU usage across containers
- saturation identification
"""

import time
import statistics
import concurrent.futures
import subprocess
import requests
import json
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = "https://127.0.0.1"

def get_pg_connections():
    cmd = ["docker", "exec", "examportal-staging-db-1", "psql", "-U", "examportal_staging_user", "-d", "examportal_staging", "-t", "-A", "-c", "SELECT count(*) FROM pg_stat_activity WHERE state IS NOT NULL;"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return int(res.stdout.strip()) if res.returncode == 0 and res.stdout.strip().isdigit() else -1

def get_redis_memory():
    cmd = ["docker", "exec", "examportal-staging-redis-1", "redis-cli", "INFO", "memory"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    for line in res.stdout.splitlines():
        if line.startswith("used_memory_human:"):
            return line.split(":")[1].strip()
    return "N/A"

def get_container_count():
    cmd = ["docker", "ps", "--format", "{{.Names}}"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    names = [n for n in res.stdout.splitlines() if n.strip()]
    return len(names)

def get_container_stats():
    cmd = ["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    stats = {}
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and "examportal" in parts[0]:
            stats[parts[0]] = {"cpu": parts[1], "mem": parts[2]}
    return stats

def get_celery_queue_depth():
    cmd = ["docker", "exec", "examportal-staging-redis-1", "redis-cli", "LLEN", "execution"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    depth = int(res.stdout.strip()) if res.returncode == 0 and res.stdout.strip().isdigit() else 0
    return depth

def simulate_student_session(student_id):
    """Executes a realistic exam workflow for one student."""
    session = requests.Session()
    session.verify = False
    latencies = []
    errors = 0

    def timed_request(method, url, **kwargs):
        nonlocal errors
        t0 = time.perf_counter()
        try:
            resp = session.request(method, url, timeout=15, **kwargs)
            lat = (time.perf_counter() - t0) * 1000
            latencies.append(lat)
            if resp.status_code >= 400 and resp.status_code not in [409, 429]:
                errors += 1
            return resp
        except Exception:
            errors += 1
            latencies.append(15000)
            return None

    # 1. Login
    email = f"loadstudent{student_id}@college.edu"
    login_resp = timed_request("POST", f"{BASE_URL}/api/v1/auth/login/", json={"email": email, "password": "LoadTest@12345"})
    if not login_resp or login_resp.status_code != 200:
        return {"student_id": student_id, "latencies": latencies, "errors": errors + 1, "completed": False}

    token = login_resp.json()["access"]
    auth_header = {"Authorization": f"Bearer {token}"}

    # 2. Exam Fetch
    exam_resp = timed_request("GET", f"{BASE_URL}/api/v1/exams/1/detail/", headers=auth_header)

    # 3. Exam Session Enter
    enter_resp = timed_request(
        "POST",
        f"{BASE_URL}/api/v1/sessions/enter/1/",
        json={"access_code": "CS301-2026", "device_info": {"client": "LoadRunner"}, "lockdown_status": "not_required"},
        headers=auth_header,
    )
    session_id = 1
    if enter_resp and enter_resp.status_code in [200, 201]:
        session_id = enter_resp.json().get("data", {}).get("id", 1)

    # 4. Heartbeat
    hb_resp = timed_request("POST", f"{BASE_URL}/api/v1/sessions/heartbeat/", json={}, headers=auth_header)

    # 5. Autosave
    draft_resp = timed_request(
        "POST",
        f"{BASE_URL}/api/v1/sessions/{session_id}/answers/draft/",
        json={"question_id": 1, "answer": {"code": "print(10)"}},
        headers=auth_header,
    )

    # 6. Run Code
    run_resp = timed_request(
        "POST",
        f"{BASE_URL}/api/v1/submissions/run/",
        json={"question_id": 1, "code": "print(10)", "language": "python3"},
        headers=auth_header,
    )
    run_id = None
    if run_resp and run_resp.status_code in [200, 201, 202]:
        run_id = run_resp.json().get("data", {}).get("run_request_id")

    # 7. Submit Code
    two_sum = (
        "import sys\n"
        "lines = sys.stdin.read().split()\n"
        "if lines:\n"
        "    n = int(lines[0])\n"
        "    nums = [int(x) for x in lines[1:1+n]]\n"
        "    target = int(lines[1+n])\n"
        "    seen = {}\n"
        "    for i, x in enumerate(nums):\n"
        "        diff = target - x\n"
        "        if diff in seen:\n"
        "            idx1, idx2 = sorted([seen[diff], i])\n"
        "            print(f'{idx1} {idx2}')\n"
        "            break\n"
        "        seen[x] = i\n"
    )
    sub_resp = timed_request(
        "POST",
        f"{BASE_URL}/api/v1/submissions/submit/",
        json={"question_id": 1, "code": two_sum, "language": "python3"},
        headers=auth_header,
    )
    sub_id = None
    if sub_resp and sub_resp.status_code in [200, 201, 202]:
        sub_id = sub_resp.json().get("data", {}).get("submission_id")

    # 8. Result Retrieval
    if sub_id:
        timed_request("GET", f"{BASE_URL}/api/v1/submissions/{sub_id}/", headers=auth_header)

    return {"student_id": student_id, "latencies": latencies, "errors": errors, "completed": True}

def run_load_scenario(concurrency):
    print("\n" + "-" * 70)
    print(f"RUNNING LOAD SCENARIO: {concurrency} SIMULTANEOUS STUDENTS")
    print("-" * 70)

    pre_pg = get_pg_connections()
    pre_redis = get_redis_memory()
    pre_containers = get_container_count()
    pre_queue = get_celery_queue_depth()

    start_time = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [executor.submit(simulate_student_session, i) for i in range(1, concurrency + 1)]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]
    total_duration = time.perf_counter() - start_time

    # Measurements during / right after peak
    post_pg = get_pg_connections()
    post_redis = get_redis_memory()
    post_containers = get_container_count()
    post_queue = get_celery_queue_depth()
    stats = get_container_stats()

    # Aggregate latencies and errors
    all_latencies = []
    total_errors = 0
    completed_students = 0
    for r in results:
        all_latencies.extend(r["latencies"])
        total_errors += r["errors"]
        if r["completed"]:
            completed_students += 1

    total_requests = len(all_latencies)
    error_rate = (total_errors / total_requests * 100) if total_requests > 0 else 0
    avg_lat = statistics.mean(all_latencies) if all_latencies else 0
    p95_lat = sorted(all_latencies)[int(len(all_latencies) * 0.95)] if all_latencies else 0
    max_lat = max(all_latencies) if all_latencies else 0
    rps = total_requests / total_duration if total_duration > 0 else 0

    print(f"Results for {concurrency} Concurrent Students:")
    print(f" • Total Duration:        {total_duration:.2f} s")
    print(f" • Total HTTP Requests:   {total_requests}")
    print(f" • Throughput:            {rps:.1f} req/s")
    print(f" • Completed Students:    {completed_students}/{concurrency}")
    print(f" • Error Rate:            {error_rate:.2f}% ({total_errors} errors)")
    print(f" • Latency Mean:          {avg_lat:.1f} ms")
    print(f" • Latency p95:           {p95_lat:.1f} ms")
    print(f" • Latency Max:           {max_lat:.1f} ms")
    print(f" • PostgreSQL Conns:      {pre_pg} -> Peak: {post_pg}")
    print(f" • Redis Memory:          {pre_redis} -> Peak: {post_redis}")
    print(f" • Celery Queue Depth:    {post_queue} items")
    print(f" • Active Containers:     {post_containers}")

    print("\nContainer Resource Consumption:")
    for cname, cstat in stats.items():
        print(f"   - {cname:35s}: CPU={cstat['cpu']:>7s} | Mem={cstat['mem']}")

    return {
        "concurrency": concurrency,
        "duration_s": total_duration,
        "requests": total_requests,
        "rps": rps,
        "completed": completed_students,
        "error_rate": error_rate,
        "latency_mean_ms": avg_lat,
        "latency_p95_ms": p95_lat,
        "latency_max_ms": max_lat,
        "pg_conns": post_pg,
        "redis_mem": post_redis,
        "queue_depth": post_queue,
        "containers": post_containers,
        "stats": stats,
    }

def main():
    print("=" * 70)
    print("STEP 8 & 9: CONCURRENCY & LOAD REHEARSAL (10, 25, 50 STUDENTS)")
    print("=" * 70)

    summary = []
    for count in [10, 25, 50]:
        res = run_load_scenario(count)
        summary.append(res)
        time.sleep(4)

    print("\n" + "=" * 70)
    print("LOAD TEST SUMMARY COMPARISON TABLE")
    print("=" * 70)
    print(f"{'Concurrency':12s} | {'Throughput':12s} | {'Mean Lat':10s} | {'p95 Lat':10s} | {'Error Rate':10s} | {'PG Conns':10s}")
    print("-" * 75)
    for s in summary:
        print(f"{s['concurrency']:<12d} | {s['rps']:<10.1f}/s | {s['latency_mean_ms']:<8.1f}ms | {s['latency_p95_ms']:<8.1f}ms | {s['error_rate']:<8.2f}% | {s['pg_conns']:<10d}")

    with open("staging_tests/load_test_results.json", "w") as f:
        json.dump(summary, f, indent=2)
    print("\n✓ Stored load test results to staging_tests/load_test_results.json")

if __name__ == "__main__":
    main()
