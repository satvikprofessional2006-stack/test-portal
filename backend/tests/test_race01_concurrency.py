"""
Concurrency & Race Condition Remediation Tests for RACE-01.

Verifies:
1. Two concurrent ManualGradeView requests for the same submission.
2. Two concurrent ScoreAdjustmentView requests for the same submission.
3. One grade + one adjustment concurrently.
4. Repeated identical requests.
5. Multiple different submissions concurrently.
6. Strict section authorization maintained under concurrency (cross-section blocked).
"""

import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal

from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from academic.models import (
    Department, Program, Subject,
    FacultySubjectAssignment, StudentAcademicEnrollment,
)
from exams.models import (
    Exam, Question, QuestionType, ExamEnrollment, ExamAssignment, Language,
)
from sessions.models import ExamSession
from submissions.models import Submission, SubmissionVerdict
from grading.models import ManualEvaluation, GradingAuditLog, GradingActionType


def _run_worker(func, *args, **kwargs):
    """Execute worker function and ensure thread-local database connection is closed cleanly."""
    try:
        return func(*args, **kwargs)
    finally:
        connection.close()


class Race01ConcurrencyRemediationTests(TransactionTestCase):
    """
    Dedicated test suite ensuring RACE-01 is completely eliminated:
    ManualEvaluation.objects.get_or_create and select_for_update prevent
    duplicate rows, IntegrityError, and HTTP 500.
    """

    def setUp(self):
        super().setUp()
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.prog = Program.objects.create(department=self.dept, code="BTECH_CSE", name="B.Tech CSE")
        self.subj = Subject.objects.create(department=self.dept, program=self.prog, code="CS301", name="Algorithms", semester=5)

        self.admin = User.objects.create_superuser(email="admin_race@test.com", password="Pass@1234", full_name="Admin User")
        self.fac_a = User.objects.create_user(email="fac_a@test.com", password="Pass@1234", full_name="Faculty A", role=UserRole.FACULTY)
        self.fac_b = User.objects.create_user(email="fac_b@test.com", password="Pass@1234", full_name="Faculty B", role=UserRole.FACULTY)

        # Faculty A -> Section A, Faculty B -> Section B
        FacultySubjectAssignment.objects.create(
            faculty=self.fac_a, department=self.dept, program=self.prog,
            subject=self.subj, semester=5, section="A", is_active=True,
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.fac_b, department=self.dept, program=self.prog,
            subject=self.subj, semester=5, section="B", is_active=True,
        )

        now = timezone.now()
        self.exam = Exam.objects.create(
            title="Algorithms Midterm",
            scheduled_start=now - datetime.timedelta(hours=2),
            scheduled_end=now + datetime.timedelta(hours=2),
            duration_seconds=7200,
            subject=self.subj,
            is_published=True,
        )
        ExamAssignment.objects.create(exam=self.exam, department=self.dept, program=self.prog, semester=5, section="A")
        ExamAssignment.objects.create(exam=self.exam, department=self.dept, program=self.prog, semester=5, section="B")

        self.q_long = Question.objects.create(
            exam=self.exam, order=1, title="Complexity Analysis", statement="Explain quicksort complexity.",
            marks=10, question_type=QuestionType.LONG_ANSWER,
        )
        self.q_mcq = Question.objects.create(
            exam=self.exam, order=2, title="MCQ Algo", statement="Binary search complexity?",
            marks=10, question_type=QuestionType.MCQ_SINGLE,
        )

        # Students: Student A in Sec A, Student B in Sec B
        self.stu_a = User.objects.create_user(email="stu_a@test.com", password="Pass@1234", full_name="Student A", role=UserRole.STUDENT)
        self.stu_b = User.objects.create_user(email="stu_b@test.com", password="Pass@1234", full_name="Student B", role=UserRole.STUDENT)

        StudentAcademicEnrollment.objects.create(student=self.stu_a, department=self.dept, program=self.prog, current_semester=5, section="A")
        StudentAcademicEnrollment.objects.create(student=self.stu_b, department=self.dept, program=self.prog, current_semester=5, section="B")

        self.enr_a = ExamEnrollment.objects.create(student=self.stu_a, exam=self.exam)
        self.enr_b = ExamEnrollment.objects.create(student=self.stu_b, exam=self.exam)

        self.sess_a = ExamSession.objects.create(
            enrollment=self.enr_a,
            status=ExamSession.Status.SUBMITTED,
            expires_at=now + datetime.timedelta(hours=2),
        )
        self.sess_b = ExamSession.objects.create(
            enrollment=self.enr_b,
            status=ExamSession.Status.SUBMITTED,
            expires_at=now + datetime.timedelta(hours=2),
        )

    def tearDown(self):
        super().tearDown()
        connections.close_all()

    def test_concurrent_score_adjustments_same_submission(self):
        """
        Scenario 1: Two concurrent ScoreAdjustmentView requests hitting an auto-evaluated
        submission that has no ManualEvaluation row yet (the exact RACE-01 scenario).
        """
        sub = Submission.objects.create(
            session=self.sess_a,
            question=self.q_mcq,
            verdict=SubmissionVerdict.CORRECT,
            score=Decimal("5.00"),
            max_score=Decimal("10.00"),
            status="EVALUATED",
            answer_payload={"selected_option_id": "opt1"},
        )
        self.assertFalse(ManualEvaluation.objects.filter(submission=sub).exists())

        def send_adjustment(delta, notes):
            client = APIClient(raise_request_exception=False)
            client.force_authenticate(user=self.fac_a)
            return client.post(
                f"/api/v1/grading/submissions/{sub.id}/adjust/",
                {"adjustment_delta": delta, "reason": "Parallel grading adjustment", "faculty_notes": notes},
                format="json",
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(_run_worker, send_adjustment, 1.0, "Delta 1")
            f2 = executor.submit(_run_worker, send_adjustment, 2.0, "Delta 2")
            r1, r2 = f1.result(), f2.result()

        # Neither request should return 500 or crash with unhandled IntegrityError
        self.assertNotEqual(r1.status_code, 500)
        self.assertNotEqual(r2.status_code, 500)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)

        # Invariant: EXACTLY ONE ManualEvaluation row exists
        evals = ManualEvaluation.objects.filter(submission=sub)
        self.assertEqual(evals.count(), 1)

        eval_row = evals.first()
        self.assertEqual(eval_row.original_auto_score, Decimal("5.00"))
        # Both adjustments ran sequentially due to select_for_update; final score is valid
        self.assertIn(eval_row.final_score, [Decimal("6.00"), Decimal("7.00")])

        # Audit logs recorded for both successful actions
        logs = GradingAuditLog.objects.filter(submission=sub)
        self.assertEqual(logs.count(), 2)

    def test_concurrent_manual_grade_same_submission(self):
        """
        Scenario 2: Two concurrent ManualGradeView requests hitting a MANUAL_REVIEW submission.
        """
        sub = Submission.objects.create(
            session=self.sess_a,
            question=self.q_long,
            verdict=SubmissionVerdict.MANUAL_REVIEW,
            status="PENDING_REVIEW",
            answer_payload={"text": "Quicksort has O(n log n) average."},
        )
        self.assertFalse(ManualEvaluation.objects.filter(submission=sub).exists())

        def send_grade(score, notes):
            client = APIClient(raise_request_exception=False)
            client.force_authenticate(user=self.fac_a)
            return client.post(
                f"/api/v1/grading/submissions/{sub.id}/grade/",
                {"manual_score": score, "reason": "Evaluating complexity", "faculty_notes": notes},
                format="json",
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(_run_worker, send_grade, 8.0, "Grade 8")
            f2 = executor.submit(_run_worker, send_grade, 9.0, "Grade 9")
            r1, r2 = f1.result(), f2.result()

        self.assertNotEqual(r1.status_code, 500)
        self.assertNotEqual(r2.status_code, 500)

        # Invariant: EXACTLY ONE ManualEvaluation row exists
        evals = ManualEvaluation.objects.filter(submission=sub)
        self.assertEqual(evals.count(), 1)
        self.assertIn(evals.first().final_score, [Decimal("8.00"), Decimal("9.00")])

    def test_one_grade_plus_one_adjustment_concurrently(self):
        """
        Scenario 3: One grade + one adjustment request sent concurrently for the same submission.
        """
        sub = Submission.objects.create(
            session=self.sess_a,
            question=self.q_long,
            verdict=SubmissionVerdict.MANUAL_REVIEW,
            status="PENDING_REVIEW",
            answer_payload={"text": "Quicksort worst case O(n^2)."},
        )

        def do_grade():
            client = APIClient(raise_request_exception=False)
            client.force_authenticate(user=self.fac_a)
            return client.post(
                f"/api/v1/grading/submissions/{sub.id}/grade/",
                {"manual_score": 7.0, "reason": "Initial manual grade"},
                format="json",
            )

        def do_adjust():
            client = APIClient(raise_request_exception=False)
            client.force_authenticate(user=self.fac_a)
            return client.post(
                f"/api/v1/grading/submissions/{sub.id}/adjust/",
                {"adjustment_delta": 1.0, "reason": "Grace point"},
                format="json",
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(_run_worker, do_grade)
            f2 = executor.submit(_run_worker, do_adjust)
            r1, r2 = f1.result(), f2.result()

        # Grade must always succeed (200). Adjust may succeed (200) if executed after grade,
        # or be cleanly rejected with 400 if executed before grade. Neither must return 500.
        self.assertEqual(r1.status_code, 200)
        self.assertIn(r2.status_code, [200, 400])
        self.assertNotEqual(r2.status_code, 500)

        # Exactly 1 ManualEvaluation row created
        self.assertEqual(ManualEvaluation.objects.filter(submission=sub).count(), 1)

    def test_repeated_identical_requests(self):
        """
        Scenario 4: Repeated identical adjustment requests (idempotency under concurrency).
        """
        sub = Submission.objects.create(
            session=self.sess_a,
            question=self.q_mcq,
            verdict=SubmissionVerdict.CORRECT,
            score=Decimal("4.00"),
            max_score=Decimal("10.00"),
            status="EVALUATED",
        )

        def send_same_adj():
            client = APIClient(raise_request_exception=False)
            client.force_authenticate(user=self.fac_a)
            return client.post(
                f"/api/v1/grading/submissions/{sub.id}/adjust/",
                {"adjustment_delta": 1.0, "reason": "Consistent grace mark"},
                format="json",
            )

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(_run_worker, send_same_adj) for _ in range(4)]
            statuses = [f.result().status_code for f in as_completed(futures)]

        self.assertTrue(all(s == 200 for s in statuses))
        evals = ManualEvaluation.objects.filter(submission=sub)
        self.assertEqual(evals.count(), 1)
        self.assertEqual(evals.first().final_score, Decimal("5.00"))

    def test_multiple_different_submissions_concurrently(self):
        """
        Scenario 5: High concurrency across multiple different submissions.
        """
        subs = []
        for i in range(10):
            sub = Submission.objects.create(
                session=self.sess_a,
                question=self.q_mcq,
                verdict=SubmissionVerdict.CORRECT,
                score=Decimal("5.00"),
                max_score=Decimal("10.00"),
                status="EVALUATED",
            )
            subs.append(sub)

        def adjust_one(sub_id):
            client = APIClient(raise_request_exception=False)
            client.force_authenticate(user=self.fac_a)
            return client.post(
                f"/api/v1/grading/submissions/{sub_id}/adjust/",
                {"adjustment_delta": 1.0, "reason": "Batch concurrent adjust"},
                format="json",
            )

        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(_run_worker, adjust_one, s.id) for s in subs]
            statuses = [f.result().status_code for f in as_completed(futures)]

        self.assertTrue(all(s == 200 for s in statuses))
        for s in subs:
            self.assertEqual(ManualEvaluation.objects.filter(submission=s).count(), 1)
            self.assertEqual(ManualEvaluation.objects.get(submission=s).final_score, Decimal("6.00"))

    def test_cross_section_faculty_remains_blocked(self):
        """
        Scenario 6: Authorization boundary check under load. Faculty B (Section B)
        must NEVER be authorized to adjust or grade Faculty A's Section A submission.
        """
        sub_a = Submission.objects.create(
            session=self.sess_a,
            question=self.q_mcq,
            verdict=SubmissionVerdict.CORRECT,
            score=Decimal("5.00"),
            max_score=Decimal("10.00"),
            status="EVALUATED",
        )

        client_b = APIClient(raise_request_exception=False)
        client_b.force_authenticate(user=self.fac_b)

        # Attempt adjust
        r_adj = client_b.post(
            f"/api/v1/grading/submissions/{sub_a.id}/adjust/",
            {"adjustment_delta": 1.0, "reason": "Illicit cross-section adjust"},
            format="json",
        )
        self.assertEqual(r_adj.status_code, 403)

        # Attempt manual grade
        r_grd = client_b.post(
            f"/api/v1/grading/submissions/{sub_a.id}/grade/",
            {"manual_score": 7.0, "reason": "Illicit cross-section grade"},
            format="json",
        )
        self.assertEqual(r_grd.status_code, 403)
        self.assertFalse(ManualEvaluation.objects.filter(submission=sub_a).exists())
