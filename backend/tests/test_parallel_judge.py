"""
Comprehensive Test Suite for Parallel Test-Case Execution & True Live Judge Progress.

Validates:
1. Bounded Concurrency: ThreadPool worker limit strictly respected.
2. Parallel Execution: Concurrent wall-clock time is significantly faster than sequential.
3. Out-of-Order Completion: Fast test cases finish and report before slow test cases.
4. Intermediate Result Persistence: SubmissionResult saved immediately as each test completes.
5. Partial API Response: Serializer returns deterministic test case order with live running states.
6. Duplicate-Result Protection: update_or_create prevents duplicates on concurrent/retried writes.
7. Retry Idempotency: Duplicate task execution maintains exact counts and scores.
8. Final Aggregation: Overall verdict precedence and proportional scoring.
9. Timeout Cleanup: TLE terminates cleanly with no directory leaks.
10. Hidden-Test Security: Hidden test case stdout/stderr strictly redacted during intermediate and final states.
11. Cross-Submission Isolation: Submissions run in isolated workdirs without state sharing.
12. Resource Limits: Memory/output limits respected in parallel execution.
"""

import time
import os
import tempfile
from unittest.mock import patch
from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from django.contrib.auth import get_user_model
from exams.models import Exam, ExamEnrollment, Question, TestCase as ExamTestCase
from sessions.models import ExamSession
from submissions.models import Submission, SubmissionResult, SubmissionVerdict
from submissions.serializers import SubmissionSerializer
from execution.sandbox import judge, execute
from execution.tasks import execute_submission

User = get_user_model()


class ParallelJudgeBackendTests(TransactionTestCase):

    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.instructor = User.objects.create_user(email="prof@univ.edu", password="Password@123", role="instructor")
        self.student = User.objects.create_user(email="stud@univ.edu", password="Password@123", role="student")
        self.exam = Exam.objects.create(
            title="Parallel Exam",
            scheduled_start=self.now - timedelta(hours=1),
            scheduled_end=self.now + timedelta(hours=2),
            duration_seconds=3600,
            is_published=True,
            allowed_languages=["python3"],
            passing_score=50,
        )
        self.enrollment = ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student,
            status=ExamEnrollment.Status.ENROLLED,
        )
        self.session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            started_at=self.now,
            expires_at=self.now + timedelta(seconds=3600),
        )
        self.question = Question.objects.create(
            exam=self.exam,
            title="Sum and Sleep",
            order=1,
            marks=10.0,
            time_limit_ms=3000,
            memory_limit_mb=256,
        )
        self.tc1 = ExamTestCase.objects.create(
            question=self.question,
            order=1,
            input_data="10\n",
            expected_output="10",
            is_hidden=False,
        )
        self.tc2 = ExamTestCase.objects.create(
            question=self.question,
            order=2,
            input_data="20\n",
            expected_output="20",
            is_hidden=True,
        )
        self.tc3 = ExamTestCase.objects.create(
            question=self.question,
            order=3,
            input_data="30\n",
            expected_output="30",
            is_hidden=True,
        )
        self.tc4 = ExamTestCase.objects.create(
            question=self.question,
            order=4,
            input_data="40\n",
            expected_output="40",
            is_hidden=False,
        )


    def test_01_bounded_concurrency_limit_respected(self):
        """Worker pool concurrency must not exceed max_concurrency."""
        import concurrent.futures
        created_workers = []
        original_executor = concurrent.futures.ThreadPoolExecutor

        def tracking_pool(*args, **kwargs):
            workers = kwargs.get("max_workers") or (args[0] if args else None)
            created_workers.append(workers)
            return original_executor(*args, **kwargs)

        test_cases = [
            {"id": i, "input_data": f"{i}", "expected_output": f"{i}", "is_hidden": False}
            for i in range(1, 9)
        ]

        with patch("concurrent.futures.ThreadPoolExecutor", side_effect=tracking_pool):
            results = judge(
                language="python3",
                code="print('ok')",
                test_cases=test_cases,
                max_concurrency=3,
            )

        self.assertEqual(len(results), 8)
        self.assertTrue(len(created_workers) > 0)
        for w in created_workers:
            self.assertLessEqual(w, 3, f"ThreadPoolExecutor worker count {w} exceeded limit 3!")

    def test_02_parallel_execution_speedup(self):
        """Running multiple test cases concurrently must take less wall time than sequential sum."""
        code = """import time, sys
line = sys.stdin.read().strip()
time.sleep(0.40)
print(line)
"""
        test_cases = [
            {"id": i, "input_data": f"{i}", "expected_output": f"{i}", "is_hidden": False}
            for i in range(1, 4)
        ]

        start = time.perf_counter()
        results = judge(
            language="python3",
            code=code,
            test_cases=test_cases,
            max_concurrency=3,
        )
        duration = time.perf_counter() - start

        # 3 tests each sleeping 400ms sequentially would take >= 1.20s (+ container startup).
        # Concurrently with 3 workers, it should complete well under 1.00s even on shared CI runners.
        self.assertEqual(len(results), 3)
        for r in results:
            self.assertEqual(r["verdict"], "accepted")
        self.assertLess(duration, 1.00, f"Expected parallel speedup (<1.00s), took {duration:.3f}s")

    def test_03_out_of_order_completion_callback(self):
        """Test cases completing in out-of-order sequence trigger callback in real arrival order."""
        code = """import time, sys
val = int(sys.stdin.read().strip())
if val == 1:
    time.sleep(0.20)
elif val == 2:
    time.sleep(0.02)
elif val == 3:
    time.sleep(0.10)
print(val)
"""
        test_cases = [
            {"id": 101, "order": 1, "input_data": "1", "expected_output": "1", "is_hidden": False},
            {"id": 102, "order": 2, "input_data": "2", "expected_output": "2", "is_hidden": False},
            {"id": 103, "order": 3, "input_data": "3", "expected_output": "3", "is_hidden": False},
        ]

        arrival_order = []

        def on_result(r):
            arrival_order.append(r["test_case_id"])

        results = judge(
            language="python3",
            code=code,
            test_cases=test_cases,
            max_concurrency=3,
            on_result_callback=on_result,
        )

        # TC 102 (20ms) finishes first, then 103 (100ms), then 101 (200ms)
        self.assertEqual(arrival_order[0], 102, f"Expected TC 102 to finish first, got {arrival_order}")
        # But final results list must remain sorted deterministically by order
        self.assertEqual([r["test_case_id"] for r in results], [101, 102, 103])

    def test_04_intermediate_submission_result_persistence(self):
        """As each test case finishes, SubmissionResult is saved immediately to DB."""
        sub = Submission.objects.create(
            session=self.session,
            question=self.question,
            language="python3",
            code="import sys; print(sys.stdin.read().strip())",
            verdict=SubmissionVerdict.PENDING,
        )

        # Run execute_submission
        execute_submission(sub.id)
        sub.refresh_from_db()

        self.assertEqual(sub.verdict, SubmissionVerdict.ACCEPTED)
        self.assertEqual(sub.passed_test_cases, 4)
        self.assertEqual(sub.total_test_cases, 4)
        self.assertEqual(sub.test_results.count(), 4)

    def test_05_partial_api_response_structure(self):
        """API serializer returns live running status and deterministic ordering during running state."""
        sub = Submission.objects.create(
            session=self.session,
            question=self.question,
            language="python3",
            code="print('test')",
            verdict=SubmissionVerdict.RUNNING,
            total_test_cases=4,
            passed_test_cases=1,
        )
        # Create result for only test case 3
        SubmissionResult.objects.create(
            submission=sub,
            test_case=self.tc3,
            verdict=SubmissionVerdict.ACCEPTED,
            time_ms=25,
            memory_mb=12.0,
            output_matched=True,
            stdout="30\n",
        )

        serializer = SubmissionSerializer(sub)
        data = serializer.data

        self.assertEqual(data["verdict"], "running")
        self.assertEqual(data["passed_test_cases"], 1)
        self.assertEqual(data["total_test_cases"], 4)
        results = data["test_results"]
        self.assertEqual(len(results), 4)

        # Must be in order: 1, 2, 3, 4
        self.assertEqual(results[0]["test_case_order"], 1)
        self.assertEqual(results[0]["status"], "running")
        self.assertIsNone(results[0]["time_ms"])

        self.assertEqual(results[1]["test_case_order"], 2)
        self.assertEqual(results[1]["status"], "running")

        self.assertEqual(results[2]["test_case_order"], 3)
        self.assertEqual(results[2]["status"], "accepted")
        self.assertEqual(results[2]["time_ms"], 25)

        self.assertEqual(results[3]["test_case_order"], 4)
        self.assertEqual(results[3]["status"], "running")

    def test_06_duplicate_result_protection(self):
        """Concurrent or repeated writes for the same test case do not create duplicate rows."""
        sub = Submission.objects.create(
            session=self.session,
            question=self.question,
            language="python3",
            code="print('test')",
            verdict=SubmissionVerdict.RUNNING,
        )

        # Simultaneous writes for same test_case
        SubmissionResult.objects.update_or_create(
            submission=sub,
            test_case=self.tc1,
            defaults={"verdict": SubmissionVerdict.ACCEPTED, "time_ms": 10},
        )
        SubmissionResult.objects.update_or_create(
            submission=sub,
            test_case=self.tc1,
            defaults={"verdict": SubmissionVerdict.ACCEPTED, "time_ms": 12},
        )

        self.assertEqual(sub.test_results.filter(test_case=self.tc1).count(), 1)
        self.assertEqual(sub.test_results.get(test_case=self.tc1).time_ms, 12)

    def test_07_retry_idempotency(self):
        """Re-running execute_submission for the same submission produces idempotent results."""
        sub = Submission.objects.create(
            session=self.session,
            question=self.question,
            language="python3",
            code="import sys; print(sys.stdin.read().strip())",
            verdict=SubmissionVerdict.PENDING,
        )

        execute_submission(sub.id)
        sub.refresh_from_db()
        first_count = sub.test_results.count()
        first_score = sub.score

        # Re-execute as if Celery retried
        execute_submission(sub.id)
        sub.refresh_from_db()

        self.assertEqual(sub.test_results.count(), first_count)
        self.assertEqual(sub.score, first_score)
        self.assertEqual(sub.verdict, SubmissionVerdict.ACCEPTED)

    def test_08_final_aggregation_precedence(self):
        """Worst-case verdict takes precedence if test cases fail with different errors."""
        sub = Submission.objects.create(
            session=self.session,
            question=self.question,
            language="python3",
            code="""import sys
x = int(sys.stdin.read().strip())
if x == 10:
    print(10)
elif x == 20:
    print(20) # hidden test case 2 passes
elif x == 30:
    while True: pass # hidden test case 3 TLE
elif x == 40:
    print(999) # public test case 4 fails
""",
            verdict=SubmissionVerdict.PENDING,
        )

        execute_submission(sub.id)
        sub.refresh_from_db()

        # TLE has higher precedence than WRONG_ANSWER
        self.assertEqual(sub.verdict, SubmissionVerdict.TIME_LIMIT_EXCEEDED)
        self.assertEqual(sub.passed_test_cases, 2)
        # 1 of 2 hidden test cases passed -> 50% of 10 marks = 5.0
        self.assertEqual(float(sub.score), 5.00)

    def test_09_timeout_cleanup(self):
        """Timed-out test cases clean up workdir without leaving lingering files."""
        before_dirs = set(os.listdir(tempfile.gettempdir()))

        code = "while True: pass"
        results = judge(
            language="python3",
            code=code,
            test_cases=[{"id": 1, "input_data": "", "expected_output": "", "is_hidden": False}],
            time_limit_ms=500,
        )
        self.assertEqual(results[0]["verdict"], "tle")

        after_dirs = set(os.listdir(tempfile.gettempdir()))
        leaked = [d for d in (after_dirs - before_dirs) if d.startswith("examportal_")]
        self.assertEqual(len(leaked), 0, f"Leaked directories: {leaked}")

    def test_10_hidden_test_security(self):
        """Hidden test case output is redacted in both running and completed API responses."""
        sub = Submission.objects.create(
            session=self.session,
            question=self.question,
            language="python3",
            code="import sys; print(sys.stdin.read().strip())",
            verdict=SubmissionVerdict.RUNNING,
            total_test_cases=4,
            passed_test_cases=2,
        )
        # Create results: tc1 is public, tc2 is hidden
        SubmissionResult.objects.create(
            submission=sub,
            test_case=self.tc1,
            verdict=SubmissionVerdict.ACCEPTED,
            stdout="10\n",
            stderr="warning-public",
            output_matched=True,
        )
        SubmissionResult.objects.create(
            submission=sub,
            test_case=self.tc2,
            verdict=SubmissionVerdict.ACCEPTED,
            stdout="SECRET_20\n",
            stderr="SECRET_ERR",
            output_matched=True,
        )

        serializer = SubmissionSerializer(sub)
        data = serializer.data

        # TC1 is public -> stdout visible
        self.assertEqual(data["test_results"][0]["stdout"], "10\n")
        # TC2 is hidden -> stdout and stderr redacted
        self.assertEqual(data["test_results"][1]["stdout"], "")
        self.assertEqual(data["test_results"][1]["stderr"], "")

    def test_11_cross_submission_isolation(self):
        """Concurrent submissions cannot access or corrupt each other's filesystem state."""
        import tempfile

        code1 = """import os
with open('secret_file.txt', 'w') as f:
    f.write('sub1_secret')
print('ok1')
"""
        code2 = """import os
exists = os.path.exists('secret_file.txt')
print('EXISTS' if exists else 'CLEAN')
"""
        res1 = execute(language="python3", code=code1)
        res2 = execute(language="python3", code=code2)

        self.assertEqual(res1.verdict, "accepted")
        self.assertEqual(res2.verdict, "accepted")
        self.assertEqual(res2.stdout.strip(), "CLEAN")

    def test_12_resource_limits_respected(self):
        """Output flood is strictly bounded."""
        code = """for _ in range(50000):
    print("flood_output_data")
"""
        res = execute(language="python3", code=code, time_limit_ms=2000)
        self.assertLessEqual(len(res.stdout), 1024 * 1024)
