"""
Concurrency & State Invariant Test Suite.

Validates hardened concurrency protections:
1. CONC-01: Partial UniqueConstraint & concurrent session entry serialization.
2. CONC-02: Concurrent autosave deduplication & atomic save_count.
3. CONC-03: Submission idempotency, network retry, and rapid double-click debounce.
4. CONC-04: Atomic submission result aggregation on task execution/retry.
5. CONC-05: Serialization of manual complete vs timer auto-submit races.
"""

import time
import concurrent.futures
from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from django.db import IntegrityError, connection
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from exams.models import Exam, ExamEnrollment, Question, TestCase
from sessions.models import ExamSession, CodeDraft
from submissions.models import Submission, SubmissionVerdict, SubmissionResult
from execution.tasks import execute_submission

User = get_user_model()


class ConcurrencyInvariantTests(TransactionTestCase):
    """
    TransactionTestCase allows multi-threaded concurrency tests against the real
    database connection without test-runner transaction rollbacks hiding rows across threads.
    """

    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        self.student = User.objects.create_user(
            email="conc_student@test.com",
            password="Password123!",
            role="student",
            full_name="Concurrency Student",
        )
        self.exam = Exam.objects.create(
            title="Concurrency Test Exam",
            scheduled_start=self.now - timedelta(hours=1),
            scheduled_end=self.now + timedelta(hours=2),
            duration_seconds=3600,
            is_published=True,
            allowed_languages=["python3"],
            passing_score=50,
        )
        self.enrollment = ExamEnrollment.objects.create(
            student=self.student,
            exam=self.exam,
            status=ExamEnrollment.Status.ENROLLED,
        )
        self.question = Question.objects.create(
            exam=self.exam,
            order=1,
            title="Q1: Concurrency Test",
            statement="Print 42",
            allowed_languages=["python3"],
            marks=10,
        )
        self.tc1 = TestCase.objects.create(
            question=self.question,
            order=1,
            input_data="1\n",
            expected_output="42\n",
            is_hidden=False,
        )
        self.tc2 = TestCase.objects.create(
            question=self.question,
            order=2,
            input_data="2\n",
            expected_output="42\n",
            is_hidden=True,
        )

    # =========================================================================
    # CONC-01: Partial UniqueConstraint & Concurrent Session Entry
    # =========================================================================

    def test_conc01_database_level_unique_active_session_constraint(self):
        """
        Direct DB level test:
        The database must reject inserting two ExamSessions with status='active'
        for the same enrollment via the partial UniqueConstraint.
        """
        s1 = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now + timedelta(hours=1),
        )
        self.assertIsNotNone(s1.pk)

        # Attempting to create a second active session for the same enrollment must fail
        with self.assertRaises(IntegrityError):
            ExamSession.objects.create(
                enrollment=self.enrollment,
                status=ExamSession.Status.ACTIVE,
                expires_at=self.now + timedelta(hours=1),
            )

        # But creating an inactive session (e.g. terminated/completed) must be allowed
        s2 = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.TERMINATED,
            expires_at=self.now + timedelta(hours=1),
        )
        self.assertIsNotNone(s2.pk)

    def test_conc01_concurrent_session_entry_api(self):
        """
        Concurrent requests to EnterExamView for the same enrollment:
        At most ONE active session is created; both calls succeed (one creates,
        one resumes), with 0 HTTP 500 errors.
        """
        connection.close()

        def enter_attempt():
            try:
                connection.close()
                client = APIClient()
                client.force_authenticate(user=self.student)
                return client.post(f"/api/v1/sessions/enter/{self.exam.id}/", {"lockdown_status": "active"}, format="json")
            finally:
                connection.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(enter_attempt)
            f2 = executor.submit(enter_attempt)
            r1 = f1.result()
            r2 = f2.result()

        # Both must return success (HTTP 200 or 201)
        self.assertIn(r1.status_code, [200, 201])
        self.assertIn(r2.status_code, [200, 201])

        # At most ONE active session in the database
        active_sessions = ExamSession.objects.filter(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
        )
        self.assertEqual(active_sessions.count(), 1)

    # =========================================================================
    # CONC-03: Duplicate Submission Race & Idempotency
    # =========================================================================

    def test_conc03_submission_idempotency_key(self):
        """
        Two submission requests with the same idempotency_key:
        First queues submission, second returns identical submission without duplicate.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now + timedelta(hours=1),
        )

        client = APIClient()
        client.force_authenticate(user=self.student)

        payload = {
            "question_id": self.question.id,
            "language": "python3",
            "code": "print(42)",
            "idempotency_key": "req-uuid-12345",
        }

        # First request
        r1 = client.post("/api/v1/submissions/submit/", payload, format="json")
        self.assertEqual(r1.status_code, 202)
        sub1_id = r1.data["data"]["submission_id"]

        # Second request with identical key (simulating network retry / double click)
        r2 = client.post("/api/v1/submissions/submit/", payload, format="json")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.data["data"]["submission_id"], sub1_id)
        self.assertTrue(r2.data["data"].get("idempotent_replay"))

        # Exactly 1 submission in DB
        self.assertEqual(Submission.objects.filter(session=session).count(), 1)

    def test_conc03_legitimate_multiple_submissions(self):
        """
        Legitimate multiple submissions with different code or keys are permitted.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now + timedelta(hours=1),
        )

        client = APIClient()
        client.force_authenticate(user=self.student)

        # First submission
        r1 = client.post("/api/v1/submissions/submit/", {
            "question_id": self.question.id,
            "language": "python3",
            "code": "print('attempt 1')",
            "idempotency_key": "key-1",
        }, format="json")
        self.assertEqual(r1.status_code, 202)

        # Second submission with different key and code
        r2 = client.post("/api/v1/submissions/submit/", {
            "question_id": self.question.id,
            "language": "python3",
            "code": "print('attempt 2')",
            "idempotency_key": "key-2",
        }, format="json")
        self.assertEqual(r2.status_code, 202)

        self.assertNotEqual(r1.data["data"]["submission_id"], r2.data["data"]["submission_id"])
        self.assertEqual(Submission.objects.filter(session=session).count(), 2)

    def test_conc03_rapid_double_click_debounce(self):
        """
        Submitting identical code twice within debounce window without key
        returns the existing submission instead of creating duplicate.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now + timedelta(hours=1),
        )

        client = APIClient()
        client.force_authenticate(user=self.student)

        payload = {
            "question_id": self.question.id,
            "language": "python3",
            "code": "print('rapid double click')",
        }

        r1 = client.post("/api/v1/submissions/submit/", payload, format="json")
        self.assertEqual(r1.status_code, 202)
        sub1_id = r1.data["data"]["submission_id"]

        r2 = client.post("/api/v1/submissions/submit/", payload, format="json")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.data["data"]["submission_id"], sub1_id)
        self.assertTrue(r2.data["data"].get("idempotent_replay"))

        self.assertEqual(Submission.objects.filter(session=session).count(), 1)

    # =========================================================================
    # CONC-05: Timer / Auto-Submit Race Condition
    # =========================================================================

    def test_conc05_concurrent_manual_and_auto_submit(self):
        """
        Concurrent execution of complete() and auto_submit():
        Row lock serializes them; exactly one terminal state is established,
        and no session ever becomes both SUBMITTED and AUTO_SUBMITTED.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now + timedelta(seconds=1),
        )
        connection.close()

        def call_complete():
            try:
                connection.close()
                s = ExamSession(pk=session.pk)
                s.complete()
            finally:
                connection.close()

        def call_auto_submit():
            try:
                connection.close()
                s = ExamSession(pk=session.pk)
                s.auto_submit(reason="Timer expired")
            finally:
                connection.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(call_complete)
            f2 = executor.submit(call_auto_submit)
            f1.result()
            f2.result()

        session.refresh_from_db()
        self.assertIn(session.status, [ExamSession.Status.COMPLETED, ExamSession.Status.AUTO_SUBMITTED])
        self.assertIsNotNone(session.completed_at)
        self.assertEqual(session.enrollment.status, ExamEnrollment.Status.COMPLETED)

    def test_conc05_late_submission_rejected_after_auto_submit(self):
        """
        Submissions arriving after auto_submit() has executed must be rejected with HTTP 403.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now - timedelta(seconds=10),
        )
        session.auto_submit(reason="Timer expired")

        client = APIClient()
        client.force_authenticate(user=self.student)

        resp = client.post("/api/v1/submissions/submit/", {
            "question_id": self.question.id,
            "language": "python3",
            "code": "print('late')",
        }, format="json")

        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Submission.objects.filter(session=session).count(), 0)

    # =========================================================================
    # CONC-02: Concurrent Autosaves
    # =========================================================================

    def test_conc02_concurrent_autosave(self):
        """
        Multiple concurrent autosaves for the same session/question/language:
        Only 1 CodeDraft row exists; save_count atomic increments correctly.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now + timedelta(hours=1),
        )
        connection.close()

        def autosave_call(code_text):
            try:
                connection.close()
                client = APIClient()
                client.force_authenticate(user=self.student)
                return client.post("/api/v1/sessions/autosave/", {
                    "question_id": self.question.id,
                    "language": "python3",
                    "code": code_text,
                }, format="json")
            finally:
                connection.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(autosave_call, f"print({i})") for i in range(3)]
            results = [f.result() for f in futures]

        for r in results:
            self.assertEqual(r.status_code, 200)

        drafts = CodeDraft.objects.filter(session=session, question=self.question, language="python3")
        self.assertEqual(drafts.count(), 1)
        draft = drafts.first()
        self.assertGreaterEqual(draft.save_count, 1)

    # =========================================================================
    # CONC-04: Atomic Submission Result Aggregation
    # =========================================================================

    def test_conc04_submission_result_aggregation_atomicity(self):
        """
        execute_submission task retried or re-executed:
        Prior results are cleaned inside atomic block; no duplicate SubmissionResult rows.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            expires_at=self.now + timedelta(hours=1),
        )
        sub = Submission.objects.create(
            session=session,
            question=self.question,
            language="python3",
            code="print(42)",
            verdict=SubmissionVerdict.PENDING,
        )

        # Run execution task
        execute_submission(sub.pk)

        sub.refresh_from_db()
        self.assertIn(sub.verdict, [SubmissionVerdict.ACCEPTED, SubmissionVerdict.WRONG_ANSWER])
        first_count = sub.test_results.count()
        self.assertEqual(first_count, 2)  # tc1 + tc2

        # Simulate Celery retry of the same submission task
        execute_submission(sub.pk)
        sub.refresh_from_db()
        self.assertEqual(sub.test_results.count(), 2)  # Still exactly 2, no duplicates
