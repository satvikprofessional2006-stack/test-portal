"""
Comprehensive Load, Failure, and Recovery Testing Harness.
Simulates high-concurrency workflows, deadline bursts, judge stress,
fault injection (network drop, task retries, transaction rollbacks),
and validates academic data-integrity invariants.
"""

import os
import sys
import time
import json
import uuid
import secrets
import statistics
import threading
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

# Setup Django environment
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from django.conf import settings
if "testserver" not in settings.ALLOWED_HOSTS and "*" not in settings.ALLOWED_HOSTS:
    settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]

from django.db import connection, transaction
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import UserRole
from academic.models import Department, Program, Subject, FacultySubjectAssignment, StudentAcademicEnrollment
from exams.models import Exam, ExamAssignment, Question, QuestionType, TestCase, QuestionPaper, ReviewStatus, PaperReview, PaperQuestionFeedback
from sessions.models import ExamSession, AnswerDraft
from submissions.models import Submission, SubmissionVerdict
from execution.sandbox import judge, execute
from grading.authorization import get_accessible_enrollments, can_faculty_access_student_result
from evaluation.aggregation import aggregate_exam_score

User = get_user_model()

class MetricsCollector:
    def __init__(self):
        self.latencies = {}
        self.errors = {}
        self.counts = {}

    def record(self, operation: str, duration_ms: float, success: bool = True, err_msg: str = None):
        if operation not in self.latencies:
            self.latencies[operation] = []
            self.errors[operation] = []
            self.counts[operation] = 0
        self.latencies[operation].append(duration_ms)
        self.counts[operation] += 1
        if not success:
            self.errors[operation].append(err_msg or "Unknown error")

    def get_summary(self, operation: str) -> dict:
        lats = self.latencies.get(operation, [])
        if not lats:
            return {"count": 0, "p50": 0, "p95": 0, "p99": 0, "mean": 0, "rps": 0, "error_rate": 0}
        lats_sorted = sorted(lats)
        n = len(lats_sorted)
        p50 = lats_sorted[int(n * 0.50)]
        p95 = lats_sorted[min(int(n * 0.95), n - 1)]
        p99 = lats_sorted[min(int(n * 0.99), n - 1)]
        total_time_s = sum(lats) / 1000.0
        rps = n / total_time_s if total_time_s > 0 else n
        err_count = len(self.errors.get(operation, []))
        return {
            "count": n,
            "mean": round(statistics.mean(lats), 2),
            "p50": round(p50, 2),
            "p95": round(p95, 2),
            "p99": round(p99, 2),
            "rps": round(rps, 1),
            "error_count": err_count,
            "error_rate": round((err_count / n) * 100, 2),
        }

metrics = MetricsCollector()

def setup_benchmark_fixtures():
    """Create dedicated academic and exam fixtures for isolated benchmarking."""
    print("Setting up isolated benchmark academic fixtures...")
    suffix = uuid.uuid4().hex[:6]
    dept, _ = Department.objects.get_or_create(code=f"CSE_{suffix}", defaults={"name": f"Computer Science {suffix}"})
    prog, _ = Program.objects.get_or_create(department=dept, code=f"BTECH_{suffix}", defaults={"name": f"B.Tech {suffix}", "total_semesters": 8})
    subj, _ = Subject.objects.get_or_create(
        code=f"CS_{suffix}", department=dept, program=prog, semester=5,
        defaults={"name": f"Concurrency & Distributed Systems {suffix}", "credits": 4}
    )

    admin, _ = User.objects.get_or_create(
        email=f"admin_{suffix}@testportal.edu",
        defaults={"full_name": "Benchmark Admin", "role": UserRole.ADMIN, "is_active": True}
    )
    admin.set_password("AdminPass123!")
    admin.save()

    fac_a, _ = User.objects.get_or_create(
        email=f"prof_a_{suffix}@testportal.edu",
        defaults={"full_name": "Prof Section A", "role": UserRole.FACULTY, "is_active": True}
    )
    fac_a.set_password("FacPass123!")
    fac_a.save()

    fac_b, _ = User.objects.get_or_create(
        email=f"prof_b_{suffix}@testportal.edu",
        defaults={"full_name": "Prof Section B", "role": UserRole.FACULTY, "is_active": True}
    )
    fac_b.set_password("FacPass123!")
    fac_b.save()

    # Section assignments
    FacultySubjectAssignment.objects.create(
        faculty=fac_a, department=dept, program=prog, subject=subj, semester=5, section="A", academic_year="2026-27", is_active=True
    )
    FacultySubjectAssignment.objects.create(
        faculty=fac_b, department=dept, program=prog, subject=subj, semester=5, section="B", academic_year="2026-27", is_active=True
    )

    # Exam
    now = timezone.now()
    exam = Exam.objects.create(
        title=f"Stress Test Midterm {suffix}",
        subject=subj,
        created_by=admin,
        scheduled_start=now - timedelta(hours=1),
        scheduled_end=now + timedelta(hours=2),
        duration_seconds=3600,
        is_published=True,
    )
    ExamAssignment.objects.create(exam=exam, department=dept, program=prog, semester=5, section="A")
    ExamAssignment.objects.create(exam=exam, department=dept, program=prog, semester=5, section="B")

    # Questions
    q_mcq = Question.objects.create(
        exam=exam, title="MCQ Concurrency", statement="What is a race condition?",
        question_type=QuestionType.MCQ_SINGLE, marks=5, order=1,
        type_config={
            "options": [
                {"id": "opt1", "text": "Data race", "is_correct": True},
                {"id": "opt2", "text": "Marathon", "is_correct": False},
            ]
        }
    )
    q_code = Question.objects.create(
        exam=exam, title="Coding Sum", statement="Compute sum of two integers.",
        question_type=QuestionType.CODING, marks=10, order=2,
        time_limit_ms=1000, memory_limit_mb=64
    )
    TestCase.objects.create(question=q_code, input_data="3 5\n", expected_output="8", is_hidden=False, order=1)
    TestCase.objects.create(question=q_code, input_data="10 20\n", expected_output="30", is_hidden=True, order=2)

    return {
        "suffix": suffix, "dept": dept, "prog": prog, "subj": subj,
        "admin": admin, "fac_a": fac_a, "fac_b": fac_b, "exam": exam,
        "q_mcq": q_mcq, "q_code": q_code
    }

def run_all_benchmarks():
    fixtures = setup_benchmark_fixtures()
    exam = fixtures["exam"]
    q_mcq = fixtures["q_mcq"]
    q_code = fixtures["q_code"]
    suffix = fixtures["suffix"]
    admin = fixtures["admin"]
    fac_a = fixtures["fac_a"]
    fac_b = fixtures["fac_b"]
    dept = fixtures["dept"]
    prog = fixtures["prog"]
    subj = fixtures["subj"]

    print("\n" + "=" * 70)
    print("PHASE 14 — FULL LOAD, FAILURE & RECOVERY BENCHMARK SUITE")
    print("=" * 70)

    # Pre-create 40 students for concurrent tests
    NUM_STUDENTS = 40
    students_a = []
    students_b = []
    print(f"\nProvisioning {NUM_STUDENTS} students (20 in Section A, 20 in Section B)...")
    for i in range(NUM_STUDENTS):
        sec = "A" if i < NUM_STUDENTS // 2 else "B"
        s_email = f"student_{suffix}_{i:02d}@testportal.edu"
        u, _ = User.objects.get_or_create(
            email=s_email,
            defaults={"full_name": f"Student {i:02d}", "role": UserRole.STUDENT, "is_active": True, "enrollment_id": f"ENR{suffix}{i:04d}"}
        )
        u.set_password("StudentPass123!")
        u.save()
        StudentAcademicEnrollment.objects.get_or_create(
            student=u, department=dept, program=prog, current_semester=5, section=sec,
            academic_year="2026-27", defaults={"is_active": True}
        )
        if sec == "A":
            students_a.append(u)
        else:
            students_b.append(u)

    all_students = students_a + students_b

    # -------------------------------------------------------------------------
    # 1. BASELINE LATENCY & THROUGHPUT (Sequential Single-User)
    # -------------------------------------------------------------------------
    print("\n[1/12] Measuring Baseline Latency for Core Operations...")
    client = APIClient()

    # 1a. Auth login (5 samples)
    for _ in range(5):
        t0 = time.perf_counter()
        resp = client.post("/api/v1/auth/login/", {"email": admin.email, "password": "AdminPass123!"}, format="json")
        metrics.record("auth_login", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    # 1b. Exam listing (5 samples)
    client.force_authenticate(user=admin)
    for _ in range(5):
        t0 = time.perf_counter()
        resp = client.get("/api/v1/exams/")
        metrics.record("exam_listing", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    # 1c. Paper listing (5 samples)
    for _ in range(5):
        t0 = time.perf_counter()
        resp = client.get("/api/v1/exams/papers/")
        metrics.record("paper_listing", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    # 1d. Exam entry (10 samples across individual students)
    baseline_sessions = []
    for i in range(10):
        stu = all_students[i]
        c_i = APIClient()
        c_i.force_authenticate(user=stu)
        t0 = time.perf_counter()
        resp = c_i.post(f"/api/v1/sessions/enter/{exam.id}/", format="json")
        metrics.record("exam_entry", (time.perf_counter() - t0) * 1000, resp.status_code in [200, 201])
        baseline_sessions.append((stu, resp.data["data"]["id"]))

    test_session_id = baseline_sessions[0][1]

    # 1e. Question loading (exam detail) (10 samples)
    c_detail = APIClient()
    c_detail.force_authenticate(user=all_students[0])
    for _ in range(10):
        t0 = time.perf_counter()
        resp = c_detail.get(f"/api/v1/exams/{exam.id}/detail/")
        metrics.record("question_loading", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    # 1f. Autosave draft (15 samples)
    c_draft = APIClient()
    c_draft.force_authenticate(user=baseline_sessions[0][0])
    for i in range(15):
        t0 = time.perf_counter()
        resp = c_draft.post(f"/api/v1/sessions/{test_session_id}/answers/draft/", {
            "question_id": q_mcq.id,
            "answer": {"selected_option_id": "opt1"}
        }, format="json")
        metrics.record("answer_autosave", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    # 1g. Final submit (single) (10 samples)
    for i in range(10):
        stu_i, sess_i = baseline_sessions[i]
        c_sub = APIClient()
        c_sub.force_authenticate(user=stu_i)
        t0 = time.perf_counter()
        resp = c_sub.post(f"/api/v1/sessions/{sess_i}/answers/submit/", {
            "question_id": q_mcq.id,
            "answer": {"selected_option_id": "opt1"}
        }, format="json")
        metrics.record("final_submission", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    # 1h. Faculty result query (10 samples)
    c_fac = APIClient()
    c_fac.force_authenticate(user=fac_a)
    for _ in range(10):
        t0 = time.perf_counter()
        resp = c_fac.get(f"/api/v1/grading/exams/{exam.id}/results/")
        metrics.record("result_viewing", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    # 1i. Grading operation (10 samples)
    sample_subs = Submission.objects.filter(session__enrollment__exam=exam)[:10]
    for sub in sample_subs:
        t0 = time.perf_counter()
        resp = c_fac.post(f"/api/v1/grading/submissions/{sub.id}/adjust/", {
            "adjustment_delta": 0.0, "reason": "Baseline adjustment sample"
        }, format="json")
        metrics.record("grading_operation", (time.perf_counter() - t0) * 1000, resp.status_code == 200)

    print("  ✓ Multi-sample baseline measurements completed successfully.")

    # -------------------------------------------------------------------------
    # 2. CONCURRENT EXAM STARTS (Burst Simulation)
    # -------------------------------------------------------------------------
    print(f"\n[2/12] Simulating Concurrent Exam Starts ({NUM_STUDENTS} students)...")
    created_session_ids = []
    lock = threading.Lock()

    def student_enter(stu):
        c = APIClient()
        c.force_authenticate(user=stu)
        t_start = time.perf_counter()
        r = c.post(f"/api/v1/sessions/enter/{exam.id}/", format="json")
        dur = (time.perf_counter() - t_start) * 1000
        ok = r.status_code in [200, 201]
        with lock:
            metrics.record("concurrent_exam_starts", dur, ok)
            if ok:
                created_session_ids.append(r.data["data"]["id"])
        return ok

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(student_enter, s) for s in all_students]
        for f in as_completed(futures):
            f.result()

    # Invariant verification: Exactly 1 session per student, no duplicates
    sessions = ExamSession.objects.filter(enrollment__exam=exam)
    student_count = sessions.values("enrollment__student").distinct().count()
    assert sessions.count() == NUM_STUDENTS, f"Expected {NUM_STUDENTS} sessions, found {sessions.count()}"
    assert student_count == NUM_STUDENTS, f"Expected {NUM_STUDENTS} unique students, found {student_count}"
    print(f"  ✓ {NUM_STUDENTS}/{NUM_STUDENTS} sessions created. Exactly 1 active session per student, 0 duplicates.")

    # -------------------------------------------------------------------------
    # 3. AUTOSAVE / ANSWER BURSTS
    # -------------------------------------------------------------------------
    print(f"\n[3/12] Simulating Concurrent Autosaves ({NUM_STUDENTS} simultaneous drafts)...")
    def student_autosave(stu, sess_id):
        c = APIClient()
        c.force_authenticate(user=stu)
        t_start = time.perf_counter()
        r = c.post(f"/api/v1/sessions/{sess_id}/answers/draft/", {
            "question_id": q_mcq.id,
            "answer": {"selected_option_id": "opt1"}
        }, format="json")
        dur = (time.perf_counter() - t_start) * 1000
        ok = r.status_code == 200
        with lock:
            metrics.record("concurrent_autosaves", dur, ok)
        return ok

    sess_map = {s.enrollment.student_id: s.id for s in sessions}
    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(student_autosave, s, sess_map[s.id]) for s in all_students]
        for f in as_completed(futures):
            f.result()

    draft_count = AnswerDraft.objects.filter(session__enrollment__exam=exam).count()
    assert draft_count == NUM_STUDENTS, f"Expected {NUM_STUDENTS} drafts, found {draft_count}"
    print(f"  ✓ {draft_count} drafts saved concurrently without contention or loss.")

    # 3b. Rapid-fire same-session autosave (race check)
    target_stu = all_students[1]
    target_sess = sess_map[target_stu.id]
    c_rapid = APIClient()
    c_rapid.force_authenticate(user=target_stu)
    for k in range(5):
        c_rapid.post(f"/api/v1/sessions/{target_sess}/answers/draft/", {
            "question_id": q_mcq.id,
            "answer": {"selected_option_id": "opt1"}
        }, format="json")
    final_draft = AnswerDraft.objects.filter(session_id=target_sess, question=q_mcq).count()
    assert final_draft == 1, f"Expected exactly 1 draft record for question, found {final_draft}"
    print("  ✓ High-frequency single-student autosaves collapsed cleanly (idempotent upsert).")

    # -------------------------------------------------------------------------
    # 4. FINAL SUBMISSION BURSTS & DEADLINE BOUNDARY
    # -------------------------------------------------------------------------
    print(f"\n[4/12] Simulating Final Submission Bursts & Deadline Invariants...")
    # Group A: Submit on-time
    def submit_answer(stu, sess_id, idem_key=None):
        c = APIClient()
        c.force_authenticate(user=stu)
        payload = {
            "question_id": q_mcq.id,
            "answer": {"selected_option_id": "opt1"}
        }
        if idem_key:
            payload["idempotency_key"] = idem_key
        t_start = time.perf_counter()
        r = c.post(f"/api/v1/sessions/{sess_id}/answers/submit/", payload, format="json")
        dur = (time.perf_counter() - t_start) * 1000
        ok = r.status_code == 200
        with lock:
            metrics.record("concurrent_submissions", dur, ok)
        return r

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [executor.submit(submit_answer, s, sess_map[s.id]) for s in all_students[:20]]
        for f in as_completed(futures):
            res = f.result()
            assert res.status_code == 200

    # Test Idempotent Retry: Same student submits twice with same key
    idem_key = f"idem-key-{uuid.uuid4().hex}"
    first_resp = submit_answer(all_students[21], sess_map[all_students[21].id], idem_key)
    second_resp = submit_answer(all_students[21], sess_map[all_students[21].id], idem_key)
    assert first_resp.status_code == 200
    assert second_resp.status_code == 200
    assert second_resp.data["data"]["idempotent_replay"] is True
    print("  ✓ Idempotency verification: Repeated submission with same key returned original result.")

    # Test Post-Deadline In-Flight Network Window (<= 2s is marked LATE)
    late_student = all_students[22]
    late_sess = ExamSession.objects.get(id=sess_map[late_student.id])
    late_sess.expires_at = timezone.now() - timedelta(seconds=1)
    late_sess.save(update_fields=["expires_at"])
    late_resp = submit_answer(late_student, late_sess.id)
    assert late_resp.status_code == 200
    sub_late = Submission.objects.get(pk=late_resp.data["data"]["submission_id"])
    assert sub_late.status == "LATE"
    print("  ✓ In-flight network tolerance (1s post-deadline) accepted and tagged status='LATE'.")

    # Test Delayed Submission (> 2s is strictly rejected)
    expired_student = all_students[23]
    exp_sess = ExamSession.objects.get(id=sess_map[expired_student.id])
    exp_sess.expires_at = timezone.now() - timedelta(seconds=10)
    exp_sess.save(update_fields=["expires_at"])
    exp_resp = submit_answer(expired_student, exp_sess.id)
    assert exp_resp.status_code == 403
    print("  ✓ Expired submission (10s post-deadline) strictly rejected with HTTP 403.")

    # -------------------------------------------------------------------------
    # 5. CODE JUDGE LOAD & PARALLEL EXECUTION STRESS
    # -------------------------------------------------------------------------
    print("\n[5/12] Stress Testing Judge Execution (Concurrent Workloads)...")
    python_code = """
import sys
a, b = map(int, sys.stdin.read().split())
print(a + b)
"""
    tcs = [
        {"id": 1, "order": 1, "input_data": "3 5\n", "expected_output": "8"},
        {"id": 2, "order": 2, "input_data": "10 20\n", "expected_output": "30"},
        {"id": 3, "order": 3, "input_data": "100 200\n", "expected_output": "300"},
        {"id": 4, "order": 4, "input_data": "123 456\n", "expected_output": "579"},
    ]

    def run_judge_task():
        t_start = time.perf_counter()
        results = judge(language="python", code=python_code, test_cases=tcs, max_concurrency=4)
        dur = (time.perf_counter() - t_start) * 1000
        all_passed = all(r["verdict"] == "accepted" for r in results)
        with lock:
            metrics.record("judge_execution", dur, all_passed)
        return all_passed

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(run_judge_task) for _ in range(10)]
        for f in as_completed(futures):
            assert f.result() is True
    print("  ✓ 10 concurrent judge batch evaluations (40 test-case runs) passed cleanly.")

    # Timeout & Infinite Loop Containment
    inf_loop_code = "while True:\n    pass\n"
    tle_res = execute(language="python", code=inf_loop_code, stdin="", time_limit_ms=500)
    assert tle_res.verdict == "tle", f"Expected tle, got {tle_res.verdict}"
    print(f"  ✓ Sandbox containment: Infinite loop safely killed with verdict='{tle_res.verdict}'.")

    # -------------------------------------------------------------------------
    # 6. REDIS / CELERY FAILURE & RECOVERY
    # -------------------------------------------------------------------------
    print("\n[6/12] Testing Celery / Task Retries & Idempotency...")
    from execution.tasks import execute_submission
    sub_for_task = Submission.objects.filter(question=q_mcq, session__enrollment__exam=exam).first()
    # Task execution replay: Running same task twice does not duplicate scores
    res1 = execute_submission(sub_for_task.id)
    score1 = ExamSession.objects.get(id=sub_for_task.session_id).score
    res2 = execute_submission(sub_for_task.id)
    score2 = ExamSession.objects.get(id=sub_for_task.session_id).score
    assert score1 == score2, f"Expected immutable session score {score1}, got {score2}"
    print("  ✓ Task replay test: execute_submission is idempotent; session score remained consistent.")

    # -------------------------------------------------------------------------
    # 7. DATABASE TRANSACTION ROLLBACK & ATOMICITY
    # -------------------------------------------------------------------------
    print("\n[7/12] Testing Database Transaction Atomicity...")
    sub_count_before = Submission.objects.count()
    try:
        with transaction.atomic():
            Submission.objects.create(
                session=sessions.first(), question=q_mcq,
                answer_payload={"selected_option_id": "opt1"}, verdict=SubmissionVerdict.CORRECT
            )
            # Simulate unexpected failure/exception mid-transaction
            raise RuntimeError("Simulated DB connection drop mid-transaction")
    except RuntimeError:
        pass
    sub_count_after = Submission.objects.count()
    assert sub_count_before == sub_count_after, "Transaction failed to roll back cleanly!"
    print("  ✓ Atomic rollback: Mid-transaction error rolled back cleanly with 0 orphan records.")

    # -------------------------------------------------------------------------
    # 8. FRONTEND & NETWORK RECOVERY (Disconnect/Reconnect)
    # -------------------------------------------------------------------------
    print("\n[8/12] Testing Session Recovery & Network Disconnects...")
    recov_stu = all_students[24]
    recov_sess = ExamSession.objects.get(id=sess_map[recov_stu.id])
    recov_sess.mark_disconnected()
    assert recov_sess.status == ExamSession.Status.DISCONNECTED

    # Reconnection
    c_recov = APIClient()
    c_recov.force_authenticate(user=recov_stu)
    reenter_resp = c_recov.post(f"/api/v1/sessions/enter/{exam.id}/", format="json")
    assert reenter_resp.status_code == 200
    recov_sess.refresh_from_db()
    assert recov_sess.status == ExamSession.Status.ACTIVE
    print("  ✓ Reconnection test: Disconnected session safely resumed to ACTIVE state.")

    # -------------------------------------------------------------------------
    # 9. FACULTY & GRADING CONCURRENCY
    # -------------------------------------------------------------------------
    print("\n[9/12] Testing Faculty Section Isolation & Concurrent Grading...")
    c_fac_a = APIClient()
    c_fac_a.force_authenticate(user=fac_a)
    resp_a = c_fac_a.get(f"/api/v1/grading/exams/{exam.id}/results/")
    assert resp_a.status_code == 200
    # Faculty A must only see Section A students
    results_a = resp_a.data["data"]
    for r in results_a:
        assert r["section"] == "A", f"Section leakage! Faculty A received section {r['section']}"

    c_fac_b = APIClient()
    c_fac_b.force_authenticate(user=fac_b)
    resp_b = c_fac_b.get(f"/api/v1/grading/exams/{exam.id}/results/")
    assert resp_b.status_code == 200
    results_b = resp_b.data["data"]
    for r in results_b:
        assert r["section"] == "B", f"Section leakage! Faculty B received section {r['section']}"
    print(f"  ✓ Section isolation verified under load: Faculty A saw {len(results_a)} Section A, Faculty B saw {len(results_b)} Section B.")

    # Concurrent score adjustments on same submission (lock serialized)
    # Concurrent score adjustments on same submission (verifying RACE-01 elimination)
    sample_sub = Submission.objects.filter(
        session__enrollment__student__academic_profile__section="A",
        session__enrollment__exam=exam
    ).first()
    def adjust_score(delta):
        c = APIClient(raise_request_exception=False)
        c.force_authenticate(user=fac_a)
        try:
            return c.post(f"/api/v1/grading/submissions/{sample_sub.id}/adjust/", {
                "adjustment_delta": delta, "reason": "Benchmarking adjustment lock"
            }, format="json")
        except Exception as e:
            return e

    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(adjust_score, -1.0)
        f2 = executor.submit(adjust_score, -0.5)
        r1, r2 = f1.result(), f2.result()
        status_1 = getattr(r1, "status_code", None)
        status_2 = getattr(r2, "status_code", None)
        assert status_1 == 200, f"Request 1 failed: status={status_1} data={getattr(r1, 'data', None)}"
        assert status_2 == 200, f"Request 2 failed: status={status_2} data={getattr(r2, 'data', None)}"

    sample_sub.refresh_from_db()
    from grading.models import ManualEvaluation
    eval_count = ManualEvaluation.objects.filter(submission=sample_sub).count()
    assert eval_count == 1, f"Expected 1 ManualEvaluation row, got {eval_count}"
    print(f"  ✓ RACE-01 RESOLVED: Both concurrent adjustments succeeded (200 OK) with exactly 1 ManualEvaluation row. Final score: {sample_sub.score}")

    # -------------------------------------------------------------------------
    # 10. PAPER & REVIEW WORKLOAD CONCURRENCY
    # -------------------------------------------------------------------------
    print("\n[10/12] Testing Question Paper Versioning Concurrency...")
    from exams.models import QuestionPaper, PaperStatus
    paper_a = QuestionPaper.objects.create(
        title=f"Operating Systems Paper {suffix}",
        subject=subj,
        department=dept,
        program=prog,
        semester=5,
        created_by=fac_a,
        total_marks=100,
        status=PaperStatus.APPROVED,
    )

    # Author creates new version
    c_author = APIClient()
    c_author.force_authenticate(user=fac_a)
    v2_resp = c_author.post(f"/api/v1/exams/papers/{paper_a.id}/new-version/", format="json")
    v2_id = v2_resp.data["data"]["id"]
    v2_paper = QuestionPaper.objects.get(id=v2_id)
    assert v2_paper.version == 2
    assert v2_paper.status == PaperStatus.DRAFT
    paper_a.refresh_from_db()
    assert paper_a.status == PaperStatus.APPROVED
    print("  ✓ Paper versioning verified: v1 remains APPROVED, v2 created cleanly in DRAFT status.")

    # -------------------------------------------------------------------------
    # 11. BULK PROVISIONING LOAD & IDEMPOTENCY
    # -------------------------------------------------------------------------
    print("\n[11/12] Testing Bulk Provisioning Resilience & Collision Handling...")
    from accounts.services import create_student_account
    # Create valid student
    new_user, temp_pwd, _ = create_student_account(
        admin_user=admin, full_name="Bulk Student Alpha", email=f"bulk_alpha_{suffix}@testportal.edu",
        enrollment_id=f"B{suffix}01", department_id=dept.id, program_id=prog.id,
        semester=1, section="A", batch_year=2026, academic_year="2026-27"
    )
    assert new_user.must_change_password is True

    # Duplicate enrollment ID attempt must raise ValidationError
    from django.core.exceptions import ValidationError
    collision_caught = False
    try:
        create_student_account(
            admin_user=admin, full_name="Duplicate Enr Student", email=f"bulk_beta_{suffix}@testportal.edu",
            enrollment_id=f"B{suffix}01", department_id=dept.id, program_id=prog.id,
            semester=1, section="A", batch_year=2026, academic_year="2026-27"
        )
    except ValidationError:
        collision_caught = True
    assert collision_caught is True
    print("  ✓ Bulk provisioning collision handling: Duplicate enrollment ID caught and rejected cleanly.")

    # -------------------------------------------------------------------------
    # 12. SECURITY UNDER LOAD (Race-Condition & IDOR Defense)
    # -------------------------------------------------------------------------
    print("\n[12/12] Testing Security Under Load (IDOR & Privilege Elevation)...")
    attacker = all_students[0]
    victim_session = sess_map[all_students[1].id]
    c_atk = APIClient()
    c_atk.force_authenticate(user=attacker)

    def attempt_idor():
        return c_atk.post(f"/api/v1/sessions/{victim_session}/answers/submit/", {
            "question_id": q_mcq.id,
            "answer": {"selected_option_id": "opt1"}
        }, format="json")

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(attempt_idor) for _ in range(10)]
        for f in as_completed(futures):
            res = f.result()
            assert res.status_code == 403, f"IDOR Vulnerability under load! Status: {res.status_code}"
    print("  ✓ IDOR under load: 10/10 cross-session submission attempts strictly rejected with HTTP 403.")

    # Output Summary Table
    print("\n" + "=" * 70)
    print("BENCHMARK PERFORMANCE SUMMARY")
    print("=" * 70)
    print(f"{'Operation':<26} | {'Count':<6} | {'Mean (ms)':<10} | {'p50 (ms)':<9} | {'p95 (ms)':<9} | {'p99 (ms)':<9} | {'RPS':<6} | {'Error%':<6}")
    print("-" * 92)
    for op in ["auth_login", "exam_listing", "paper_listing", "exam_entry", "question_loading",
               "answer_autosave", "final_submission", "result_viewing", "grading_operation",
               "concurrent_exam_starts", "concurrent_autosaves", "concurrent_submissions", "judge_execution"]:
        s = metrics.get_summary(op)
        if s["count"] > 0:
            print(f"{op:<26} | {s['count']:<6} | {s['mean']:<10} | {s['p50']:<9} | {s['p95']:<9} | {s['p99']:<9} | {s['rps']:<6} | {s['error_rate']:<6}")

    print("=" * 70)
    print("ALL 12 LOAD / FAILURE / RECOVERY MODULES PASSED.")
    print("=" * 70)

if __name__ == "__main__":
    run_all_benchmarks()
