#!/usr/bin/env python3
"""
Phase P4 — Authenticated Concurrency & Load Rehearsal
Tests 10, 25, and 50 concurrent authenticated students against staging.

Each virtual student uses a pre-authenticated JWT Bearer token and performs:
1. Exam & questions detail fetch
2. Exam session enter
3. Server-authoritative timer fetch
4. Exam session heartbeat
5. Autosave draft answer
6. Code test run dispatch
7. Code test run polling
8. Graded submission dispatch
9. Graded submission polling (Celery worker execution)
10. Exam session final submission

Measures:
- Total requests, successes, HTTP 429s, errors
- Latencies (mean, p95)
- Throughput (req/sec)
- Completed student flows
- PostgreSQL connections
- Redis memory
- Celery queue depth
- CPU / RAM for backend and worker
- Active & maximum simultaneous sandbox containers
"""

import os
import sys
import time
import json
import uuid
import urllib3
import requests
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BASE_URL = os.environ.get("STAGING_BASE_URL", "https://localhost")
PYTHON_EXEC = sys.executable

SOLUTION_CODE = """
import sys

def solve():
    lines = sys.stdin.read().split()
    if not lines:
        return
    n = int(lines[0])
    nums = [int(x) for x in lines[1:n+1]]
    target = int(lines[n+1])
    seen = {}
    for i, num in enumerate(nums):
        diff = target - num
        if diff in seen:
            print(f"{seen[diff]} {i}")
            return
        seen[num] = i

if __name__ == '__main__':
    solve()
"""

RUN_CODE = "print('load rehearsal run probe')"


def get_pg_connections():
    try:
        res = subprocess.run(
            ["docker", "exec", "examportal-staging-db-1", "psql", "-U", "examportal_staging_user", "-d", "examportal_staging", "-t", "-c", "SELECT count(*) FROM pg_stat_activity;"],
            capture_output=True, text=True, timeout=5
        )
        return int(res.stdout.strip())
    except Exception:
        return 0


def get_redis_metrics():
    metrics = {"used_memory": "N/A", "queue_depth": 0}
    try:
        res_mem = subprocess.run(
            ["docker", "exec", "examportal-staging-redis-1", "redis-cli", "info", "memory"],
            capture_output=True, text=True, timeout=5
        )
        for line in res_mem.stdout.splitlines():
            if line.startswith("used_memory_human:"):
                metrics["used_memory"] = line.split(":", 1)[1].strip()

        res_q = subprocess.run(
            ["docker", "exec", "examportal-staging-redis-1", "redis-cli", "llen", "execution"],
            capture_output=True, text=True, timeout=5
        )
        metrics["queue_depth"] = int(res_q.stdout.strip())
    except Exception:
        pass
    return metrics


def get_container_stats():
    stats = {}
    try:
        res = subprocess.run(
            ["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"],
            capture_output=True, text=True, timeout=8
        )
        for line in res.stdout.strip().splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                name, cpu, mem = parts[0].strip(), parts[1].strip(), parts[2].strip()
                if "backend" in name:
                    stats["backend_cpu"] = cpu
                    stats["backend_mem"] = mem.split("/")[0].strip()
                elif "worker" in name:
                    stats["worker_cpu"] = cpu
                    stats["worker_mem"] = mem.split("/")[0].strip()
    except Exception:
        pass
    return stats


def get_active_sandbox_count():
    try:
        res = subprocess.run(
            ["docker", "ps", "-q", "--filter", "name=examportal_sandbox"],
            capture_output=True, text=True, timeout=5
        )
        containers = [c for c in res.stdout.strip().splitlines() if c.strip()]
        return len(containers)
    except Exception:
        return 0


def preload_authenticated_students(count=50):
    print(f"\n[SETUP] Preloading & Authenticating {count} Students in Staging DB...")
    setup_code = f"""
from accounts.models import User
from exams.models import Exam, ExamEnrollment
from sessions.models import ExamSession
from rest_framework_simplejwt.tokens import RefreshToken
import json

exam = Exam.objects.get(id=1)
students_list = []

for i in range(1, {count + 1}):
    email = f"load_student_{{i:02d}}@college.edu"
    u, created = User.objects.get_or_create(
        email=email,
        defaults={{
            "role": "student",
            "full_name": f"Load Student {{i:02d}}",
            "enrollment_id": f"ENR-LOAD-{{i:03d}}",
            "department": "Computer Science",
        }}
    )
    if not u.has_usable_password():
        u.set_password("Student@12345")
        u.save()
    enr, _ = ExamEnrollment.objects.get_or_create(exam=exam, student=u)
    # Clear any previous session cascade-safe
    from sessions.models import AnswerDraft
    from security.models import SecurityEvent
    from submissions.models import Submission
    sessions = ExamSession.objects.filter(enrollment=enr)
    SecurityEvent.objects.filter(session__in=sessions).delete()
    AnswerDraft.objects.filter(session__in=sessions).delete()
    Submission.objects.filter(session__in=sessions).delete()
    sessions.delete()
    enr.status = ExamEnrollment.Status.ENROLLED
    enr.completed_at = None
    enr.save()
    
    token = str(RefreshToken.for_user(u).access_token)
    students_list.append({{
        "id": u.id,
        "email": email,
        "full_name": u.full_name,
        "token": token,
        "exam_id": 1,
        "access_code": "CS301-2026",
    }})

print("JSON_START" + json.dumps(students_list) + "JSON_END")
"""
    res = subprocess.run(
        ["docker", "exec", "examportal-staging-backend-1", "python", "manage.py", "shell", "-c", setup_code],
        capture_output=True, text=True, check=True
    )
    output = res.stdout
    start_tag = "JSON_START"
    end_tag = "JSON_END"
    raw_json = output[output.find(start_tag) + len(start_tag):output.find(end_tag)]
    students = json.loads(raw_json)
    print(f"✓ Provisioned {len(students)} authenticated students with JWT tokens")
    return students


class LoadMonitor(threading.Thread):
    """Monitors peak resources and container counts continuously during load burst."""
    def __init__(self, interval=0.5):
        super().__init__()
        self.interval = interval
        self.stop_event = threading.Event()
        self.max_sandboxes = 0
        self.max_queue = 0
        self.max_pg_conns = 0

    def run(self):
        while not self.stop_event.is_set():
            sb = get_active_sandbox_count()
            if sb > self.max_sandboxes:
                self.max_sandboxes = sb
            q = get_redis_metrics().get("queue_depth", 0)
            if q > self.max_queue:
                self.max_queue = q
            pg = get_pg_connections()
            if pg > self.max_pg_conns:
                self.max_pg_conns = pg
            time.sleep(self.interval)

    def stop(self):
        self.stop_event.set()


def execute_student_workflow(student):
    """Executes a realistic 10-step student exam flow."""
    s = requests.Session()
    s.verify = False
    headers = {
        "Authorization": f"Bearer {student['token']}",
        "Host": "staging.examportal.local",
    }
    latencies = []
    statuses = []
    completed_flow = False
    exam_id = student["exam_id"]

    try:
        # 1. Fetch Exam Detail & Questions
        t0 = time.perf_counter()
        r1 = s.get(f"{BASE_URL}/api/v1/exams/{exam_id}/detail/", headers=headers, timeout=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r1.status_code)

        # 2. Enter Exam Session
        t0 = time.perf_counter()
        r2 = s.post(
            f"{BASE_URL}/api/v1/sessions/enter/{exam_id}/",
            json={"access_code": student["access_code"], "device_info": {"client": "Load Harness"}, "lockdown_status": "not_required"},
            headers=headers, timeout=10
        )
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r2.status_code)
        if r2.status_code not in (200, 201):
            return {"student": student["email"], "statuses": statuses, "latencies": latencies, "completed": False}

        session_id = r2.json().get("data", r2.json()).get("id")

        # 3. Fetch Authoritative Timer
        t0 = time.perf_counter()
        r3 = s.get(f"{BASE_URL}/api/v1/sessions/timer/", headers=headers, timeout=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r3.status_code)

        # 4. Send Heartbeat
        t0 = time.perf_counter()
        r4 = s.post(f"{BASE_URL}/api/v1/sessions/heartbeat/", json={}, headers=headers, timeout=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r4.status_code)

        # 5. Autosave Draft Answer for Q1
        t0 = time.perf_counter()
        draft_payload = {
            "question_id": 1,
            "answer": {"code": "# draft in progress\ndef solve(): pass", "language": "python3"},
            "time_spent_delta": 15
        }
        r5 = s.post(f"{BASE_URL}/api/v1/sessions/{session_id}/answers/draft/", json=draft_payload, headers=headers, timeout=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r5.status_code)

        # 6. Test Code Run Request
        t0 = time.perf_counter()
        run_payload = {
            "question_id": 1,
            "session_id": session_id,
            "language": "python3",
            "code": RUN_CODE,
        }
        r6 = s.post(f"{BASE_URL}/api/v1/submissions/run/", json=run_payload, headers=headers, timeout=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r6.status_code)

        if r6.status_code in (200, 201, 202):
            run_data = r6.json().get("data", r6.json())
            run_id = run_data.get("run_request_id") or run_data.get("run_id") or run_data.get("id")
            # 7. Poll Run Status (max 15 attempts, 0.5s sleep)
            for _ in range(15):
                t0 = time.perf_counter()
                r7 = s.get(f"{BASE_URL}/api/v1/submissions/run/{run_id}/", headers=headers, timeout=10)
                latencies.append((time.perf_counter() - t0) * 1000)
                statuses.append(r7.status_code)
                data = r7.json().get("data", r7.json())
                verdict = (data.get("verdict") or "").lower()
                if verdict and verdict not in ("pending", "running", "queued"):
                    break
                time.sleep(0.5)

        # 8. Submit Graded Solution
        t0 = time.perf_counter()
        sub_payload = {
            "question_id": 1,
            "session_id": session_id,
            "language": "python3",
            "code": SOLUTION_CODE,
        }
        r8 = s.post(f"{BASE_URL}/api/v1/submissions/submit/", json=sub_payload, headers=headers, timeout=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r8.status_code)

        if r8.status_code in (200, 201, 202):
            sub_data = r8.json().get("data", r8.json())
            sub_id = sub_data.get("submission_id") or sub_data.get("id")
            # 9. Poll Submission Grading (Celery worker execution)
            for _ in range(25):
                t0 = time.perf_counter()
                r9 = s.get(f"{BASE_URL}/api/v1/submissions/{sub_id}/", headers=headers, timeout=10)
                latencies.append((time.perf_counter() - t0) * 1000)
                statuses.append(r9.status_code)
                s_data = r9.json().get("data", r9.json())
                s_status = (s_data.get("status") or s_data.get("verdict") or "").lower()
                if s_status and s_status not in ("pending", "running", "queued"):
                    break
                time.sleep(0.5)

        # 10. Complete Final Exam Session
        t0 = time.perf_counter()
        r10 = s.post(f"{BASE_URL}/api/v1/sessions/complete/", json={}, headers=headers, timeout=10)
        latencies.append((time.perf_counter() - t0) * 1000)
        statuses.append(r10.status_code)

        if r10.status_code in (200, 201):
            completed_flow = True

    except Exception as e:
        statuses.append(599)

    return {
        "student": student["email"],
        "statuses": statuses,
        "latencies": latencies,
        "completed": completed_flow
    }


def reset_student_sessions(students_subset):
    ids = [s["id"] for s in students_subset]
    code = (
        f"from sessions.models import ExamSession, AnswerDraft; "
        f"from security.models import SecurityEvent; "
        f"from submissions.models import Submission; "
        f"from exams.models import ExamEnrollment; "
        f"sessions = ExamSession.objects.filter(enrollment__student_id__in={ids}); "
        f"SecurityEvent.objects.filter(session__in=sessions).delete(); "
        f"AnswerDraft.objects.filter(session__in=sessions).delete(); "
        f"Submission.objects.filter(session__in=sessions).delete(); "
        f"sessions.delete(); "
        f"ExamEnrollment.objects.filter(student_id__in={ids}).update(status=ExamEnrollment.Status.ENROLLED, completed_at=None)"
    )
    subprocess.run(
        ["docker", "exec", "examportal-staging-backend-1", "python", "manage.py", "shell", "-c", code],
        check=True, capture_output=True
    )


def run_concurrency_scenario(students_subset, scenario_label):
    count = len(students_subset)
    print(f"\n{'='*70}")
    print(f"SCENARIO: {count} CONCURRENT AUTHENTICATED STUDENTS ({scenario_label})")
    print(f"{'='*70}")

    reset_student_sessions(students_subset)
    monitor = LoadMonitor(interval=0.2)
    monitor.start()

    pg_before = get_pg_connections()
    redis_before = get_redis_metrics()

    start_time = time.perf_counter()
    results = []

    with ThreadPoolExecutor(max_workers=count) as executor:
        futures = {executor.submit(execute_student_workflow, s): s for s in students_subset}
        for future in as_completed(futures):
            results.append(future.result())

    total_duration = time.perf_counter() - start_time
    monitor.stop()
    monitor.join()

    # Aggregate metrics
    all_latencies = []
    all_statuses = []
    completed_count = 0

    for r in results:
        all_latencies.extend(r["latencies"])
        all_statuses.extend(r["statuses"])
        if r["completed"]:
            completed_count += 1

    total_requests = len(all_statuses)
    success_requests = sum(1 for s in all_statuses if 200 <= s < 300)
    throttled_429 = sum(1 for s in all_statuses if s == 429)
    error_requests = sum(1 for s in all_statuses if s >= 400 and s != 429)

    mean_latency = sum(all_latencies) / len(all_latencies) if all_latencies else 0.0
    sorted_latencies = sorted(all_latencies)
    p95_idx = int(len(sorted_latencies) * 0.95)
    p95_latency = sorted_latencies[p95_idx] if sorted_latencies else 0.0
    throughput = total_requests / total_duration if total_duration > 0 else 0.0

    stats = get_container_stats()
    redis_after = get_redis_metrics()

    scenario_metrics = {
        "concurrency": count,
        "total_requests": total_requests,
        "successful_requests": success_requests,
        "http_errors": error_requests,
        "http_429_throttled": throttled_429,
        "mean_latency_ms": round(mean_latency, 1),
        "p95_latency_ms": round(p95_latency, 1),
        "throughput_req_per_sec": round(throughput, 1),
        "completed_student_flows": f"{completed_count}/{count} ({round(completed_count/count*100, 1)}%)",
        "total_duration_sec": round(total_duration, 2),
        "celery_queue_depth_peak": monitor.max_queue,
        "postgres_connections_peak": max(monitor.max_pg_conns, pg_before),
        "redis_memory_used": redis_after.get("used_memory", "N/A"),
        "backend_cpu": stats.get("backend_cpu", "N/A"),
        "backend_ram": stats.get("backend_mem", "N/A"),
        "worker_cpu": stats.get("worker_cpu", "N/A"),
        "worker_ram": stats.get("worker_mem", "N/A"),
        "active_sandbox_containers_peak": monitor.max_sandboxes,
        "max_simultaneous_execution_containers": monitor.max_sandboxes,
    }

    print(f"Results for {count} Concurrent Authenticated Students:")
    for k, v in scenario_metrics.items():
        print(f"  {k:38}: {v}")

    return scenario_metrics


def main():
    students = preload_authenticated_students(50)
    all_results = {}

    # 1. 10 Concurrent Students
    all_results["scenario_10"] = run_concurrency_scenario(students[:10], "10 Students")
    time.sleep(3)

    # 2. 25 Concurrent Students
    all_results["scenario_25"] = run_concurrency_scenario(students[:25], "25 Students")
    time.sleep(3)

    # 3. 50 Concurrent Students
    all_results["scenario_50"] = run_concurrency_scenario(students[:50], "50 Students")

    out_file = "staging_tests/authenticated_load_results.json"
    with open(out_file, "w") as fp:
        json.dump(all_results, fp, indent=2)
    print(f"\n✓ Saved authenticated load rehearsal metrics to {out_file}")


if __name__ == "__main__":
    main()
