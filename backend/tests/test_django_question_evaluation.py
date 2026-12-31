"""
Phase 15 — Stage 7: Django Question Submission & Evaluation End-to-End Verification.

Harden and prove the full pipeline:
  Student Submission -> Multi-file Validation & Reconstruction ->
  Celery Async/Eager Execution -> Judge Sandbox Routing (execute_django) ->
  Verdict & Proportional Scoring Persistence -> Session Score Aggregation ->
  SubmissionStatusView Serialization & Hidden Test Data Redaction.

Mock Boundary Rule:
  Mock ONLY at the lowest judge execution boundary: `execution.django_judge.execute_django`.
  DO NOT mock:
    - Submission creation
    - Evaluator dispatch / judge routing
    - Question-type selection
    - Multi-file reconstruction
    - Score calculation
    - Verdict persistence
    - Result serialization
"""

import json
from decimal import Decimal
from unittest.mock import patch, MagicMock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import (
    Exam,
    Question,
    QuestionType,
    QuestionPaper,
    ExamAssignment,
    ExamEnrollment,
    TestCase as ExamTestCase,
)
from exams.scaffold import DEFAULT_DJANGO_STARTER_FILES
from sessions.models import ExamSession
from submissions.models import Submission, SubmissionResult, SubmissionVerdict
from execution.django_judge import DjangoExecutionResult
from evaluation.dispatcher import evaluate_answer


SUBMIT_URL = "/api/v1/submissions/submit/"


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
)
class DjangoQuestionEvaluationEndToEndTestCase(TestCase):
    """
    Comprehensive end-to-end tests for Django question submissions and evaluation.
    """

    def setUp(self):
        self.client = APIClient()

        # 1. Accounts
        self.admin = User.objects.create_superuser(
            email="admin_stage7@django-eval.com", password="password123"
        )
        self.faculty = User.objects.create_user(
            email="faculty_stage7@django-eval.com", password="password123", role="faculty"
        )
        self.student = User.objects.create_user(
            email="student_stage7@django-eval.com", password="password123", role="student"
        )
        self.other_student = User.objects.create_user(
            email="other_student_stage7@django-eval.com", password="password123", role="student"
        )

        # 2. Academic Hierarchy
        self.dept = Department.objects.create(name="Computer Science & Engineering", code="CSE7")
        self.prog = Program.objects.create(name="B.Tech Computer Science", code="BTECH_CSE7", department=self.dept)
        self.subj = Subject.objects.create(name="Web Engineering with Django", code="CS701", department=self.dept)

        StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept,
            program=self.prog,
            current_semester=5,
            is_active=True,
        )
        StudentAcademicEnrollment.objects.create(
            student=self.other_student,
            department=self.dept,
            program=self.prog,
            current_semester=5,
            is_active=True,
        )

        # 3. Question Paper & Active Exam
        self.paper = QuestionPaper.objects.create(
            title="Django Web Development Exam",
            subject=self.subj,
            department=self.dept,
            program=self.prog,
            created_by=self.faculty,
            version=1,
        )

        now = timezone.now()
        self.exam = Exam.objects.create(
            title="Django Practical Exam",
            subject=self.subj,
            question_paper=self.paper,
            question_paper_version=1,
            scheduled_start=now - timezone.timedelta(minutes=15),
            scheduled_end=now + timezone.timedelta(hours=2),
            duration_seconds=7200,
            is_published=True,
            created_by=self.admin,
        )

        ExamAssignment.objects.create(
            exam=self.exam,
            department=self.dept,
            program=self.prog,
            semester=5,
        )

        self.enrollment = ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student,
            status=ExamEnrollment.Status.ENROLLED,
        )
        self.session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timezone.timedelta(minutes=10),
            expires_at=now + timezone.timedelta(minutes=110),
        )

        # 4. Standard Django Question with Scaffold Starter Files
        self.starter_files = [dict(f) for f in DEFAULT_DJANGO_STARTER_FILES]

        self.django_question = Question.objects.create(
            exam=self.exam,
            order=1,
            title="Django Book Catalog API",
            statement="Create a Book model and a view that lists books as JSON.",
            question_type=QuestionType.DJANGO,
            marks=20,
            time_limit_ms=15000,
            memory_limit_mb=512,
            type_config={
                "scaffold_mode": "multi_file",
                "starter_files": self.starter_files,
            },
        )

        # Single hidden test case for baseline grading
        self.test_case_1 = ExamTestCase.objects.create(
            question=self.django_question,
            input_data="from django.test import TestCase, Client\nclass BookTest(TestCase):\n    def test_list(self):\n        c = Client()\n        res = c.get('/books/')\n        self.assertEqual(res.status_code, 200)\n",
            expected_output="OK",
            is_hidden=True,
            order=1,
        )

        self.valid_student_files = {
            "app/models.py": "from django.db import models\n\nclass Book(models.Model):\n    title = models.CharField(max_length=100)\n    author = models.CharField(max_length=100)\n",
            "app/views.py": "from django.http import JsonResponse\nfrom .models import Book\n\ndef book_list(request):\n    return JsonResponse({'books': list(Book.objects.values())})\n",
            "app/urls.py": "from django.urls import path\nfrom . import views\n\nurlpatterns = [path('books/', views.book_list)]\n",
        }

    # ─── 1. Accepted Submission End-to-End ──────────────────────────────────────

    @patch("execution.django_judge.execute_django")
    def test_01_django_submission_accepted_end_to_end(self, mock_execute_django):
        """
        Verify that a student submitting a valid multi-file Django answer:
        1. Is accepted by SubmitCodeView with 202.
        2. Routes to execute_django with full reconstructed project.
        3. Sets Submission verdict=ACCEPTED, full score (20/20), and judged_at.
        4. Persists SubmissionResult with output_matched=True.
        5. Updates the ExamSession aggregated score.
        """
        mock_execute_django.return_value = DjangoExecutionResult(
            verdict="accepted",
            stdout="Ran 1 test in 0.450s\n\nOK",
            stderr="",
            exit_code=0,
            time_ms=450,
            tests_passed=1,
            tests_total=1,
            output_matched=True,
        )

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertTrue(response.data["success"])
        submission_id = response.data["data"]["submission_id"]

        # Verify Submission model state in DB
        sub = Submission.objects.get(pk=submission_id)
        self.assertEqual(sub.verdict, SubmissionVerdict.ACCEPTED)
        self.assertEqual(sub.score, Decimal("20.00"))
        self.assertEqual(sub.passed_test_cases, 1)
        self.assertEqual(sub.total_test_cases, 1)
        self.assertIsNotNone(sub.judged_at)
        self.assertEqual(sub.language, "django")

        # Verify SubmissionResult persistence
        results = SubmissionResult.objects.filter(submission=sub)
        self.assertEqual(results.count(), 1)
        res = results.first()
        self.assertEqual(res.verdict, SubmissionVerdict.ACCEPTED)
        self.assertTrue(res.output_matched)
        self.assertEqual(res.time_ms, 450)

        # Verify session score aggregation
        self.session.refresh_from_db()
        self.assertEqual(self.session.score, Decimal("20.00"))

        # Verify mock execution args
        mock_execute_django.assert_called_once()
        call_kwargs = mock_execute_django.call_args[1]
        student_code_json = call_kwargs["student_code"]
        reconstructed = json.loads(student_code_json)
        self.assertIn("manage.py", reconstructed)
        self.assertIn("project/settings.py", reconstructed)
        self.assertIn("app/models.py", reconstructed)
        self.assertEqual(reconstructed["app/models.py"], self.valid_student_files["app/models.py"])

    # ─── 2. Wrong Answer Submission End-to-End ──────────────────────────────────

    @patch("execution.django_judge.execute_django")
    def test_02_django_submission_wrong_answer_end_to_end(self, mock_execute_django):
        """
        Verify that a student submitting code that fails tests:
        1. Produces Submission verdict=WRONG_ANSWER.
        2. Sets score=0.00 and passed_test_cases=0.
        3. Persists SubmissionResult verdict=WRONG_ANSWER and output_matched=False.
        """
        mock_execute_django.return_value = DjangoExecutionResult(
            verdict="wrong_answer",
            stdout="FAIL: test_list (app.tests.BookTest)\nAssertionError: 404 != 200\nFAILED (failures=1)",
            stderr="",
            exit_code=1,
            time_ms=350,
            tests_passed=0,
            tests_total=1,
            output_matched=False,
        )

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        submission_id = response.data["data"]["submission_id"]

        sub = Submission.objects.get(pk=submission_id)
        self.assertEqual(sub.verdict, SubmissionVerdict.WRONG_ANSWER)
        self.assertEqual(sub.score, Decimal("0.00"))
        self.assertEqual(sub.passed_test_cases, 0)
        self.assertEqual(sub.total_test_cases, 1)

        result = SubmissionResult.objects.get(submission=sub)
        self.assertEqual(result.verdict, SubmissionVerdict.WRONG_ANSWER)
        self.assertFalse(result.output_matched)

    # ─── 3. Multi-File Reconstruction Integrity ─────────────────────────────────

    @patch("execution.django_judge.execute_django")
    def test_03_multi_file_reconstruction_integrity(self, mock_execute_django):
        """
        Ensure that protected starter files are strictly preserved and merged
        with student's submitted editable files before being passed to the judge.
        """
        mock_execute_django.return_value = DjangoExecutionResult(
            verdict="accepted",
            stdout="OK",
            exit_code=0,
            output_matched=True,
        )

        self.client.force_authenticate(user=self.student)
        # Student submits only editable files
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {
                "files": {
                    "app/models.py": "class CustomModel: pass",
                    "app/views.py": "def custom_view(): pass",
                }
            },
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

        # Inspect student_code passed to execute_django
        call_kwargs = mock_execute_django.call_args[1]
        reconstructed = json.loads(call_kwargs["student_code"])

        # Protected files must be present from starter_files
        self.assertIn("manage.py", reconstructed)
        self.assertIn("project/settings.py", reconstructed)
        self.assertIn("ephemeral-in-memory-judge-key-not-for-production", reconstructed["project/settings.py"])

        # Student's submitted files must be present with student content
        self.assertEqual(reconstructed["app/models.py"], "class CustomModel: pass")
        self.assertEqual(reconstructed["app/views.py"], "def custom_view(): pass")

        # Submission.code in DB must store valid reconstructed JSON string
        sub = Submission.objects.get(pk=response.data["data"]["submission_id"])
        db_code = json.loads(sub.code)
        self.assertEqual(db_code, reconstructed)

    # ─── 4. Correct Evaluator Dispatch Routing ──────────────────────────────────

    @patch("execution.sandbox.execute")
    @patch("execution.django_judge.execute_django")
    def test_04_evaluator_dispatch_routes_to_django_judge_never_single_file(
        self, mock_execute_django, mock_sandbox_execute
    ):
        """
        Verify that a Django question submission routes through execute_django
        and NEVER through execution.sandbox.execute (the single-file compiler/runner).
        """
        mock_execute_django.return_value = DjangoExecutionResult(
            verdict="accepted",
            stdout="OK",
            exit_code=0,
            output_matched=True,
        )

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)

        # execute_django MUST be called
        self.assertTrue(mock_execute_django.called)

        # execution.sandbox.execute MUST NOT be called
        self.assertFalse(mock_sandbox_execute.called)

    # ─── 5. Security: Evaluation Payload Injection Rejected ─────────────────────

    def test_05_security_evaluation_payload_injection_rejected(self):
        """
        Verify that student cannot inject evaluation fields (score, verdict, is_correct)
        into the submission payload. Any attempt results in 400 Bad Request.
        """
        self.client.force_authenticate(user=self.student)

        forbidden_keys = ["score", "verdict", "is_correct", "status", "max_score"]
        for key in forbidden_keys:
            malicious_payload = {
                "question_id": self.django_question.id,
                "language": "django",
                "answer": {"files": self.valid_student_files},
                key: 100 if key == "score" else "accepted",
            }
            res = self.client.post(SUBMIT_URL, malicious_payload, format="json")
            self.assertEqual(
                res.status_code,
                status.HTTP_400_BAD_REQUEST,
                f"Payload with injected key '{key}' was not rejected!",
            )
            self.assertIn("evaluation field", str(res.data).lower())

        # No submissions should have been created
        self.assertEqual(Submission.objects.filter(question=self.django_question).count(), 0)

    # ─── 6. Security: Protected File Tampering Rejected ─────────────────────────

    def test_06_security_protected_file_tampering_rejected(self):
        """
        Verify that student cannot tamper with protected starter files (e.g. manage.py).
        Modifying protected files results in 400 Bad Request.
        """
        self.client.force_authenticate(user=self.student)

        tampered_files = dict(self.valid_student_files)
        tampered_files["manage.py"] = "#!/usr/bin/env python\n# Backdoor injection\nimport sys; sys.exit(0)"

        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": tampered_files},
        }

        res = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Protected project files were modified", str(res.data))

        # No submission record created
        self.assertEqual(Submission.objects.filter(question=self.django_question).count(), 0)

    # ─── 7. Security: Cross-Student IDOR Blocked ────────────────────────────────

    def test_07_security_cross_student_idor_blocked(self):
        """
        Verify that Student B cannot submit to Student A's exam session or view Student A's submission.
        """
        # Create a submission for Student A
        sub_a = Submission.objects.create(
            session=self.session,
            question=self.django_question,
            language="django",
            code=json.dumps(self.valid_student_files),
            verdict=SubmissionVerdict.ACCEPTED,
            score=Decimal("20.00"),
        )

        # Authenticate as Student B (who has no active session for this exam)
        self.client.force_authenticate(user=self.other_student)

        # 1. Student B attempts to query Student A's submission status
        res_get = self.client.get(f"/api/v1/submissions/{sub_a.id}/")
        self.assertEqual(res_get.status_code, status.HTTP_404_NOT_FOUND)

        # 2. Student B attempts to submit without an active session
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }
        res_submit = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertIn(res_submit.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_400_BAD_REQUEST])

    # ─── 8. Security: Hidden Test Data Redacted in Student Response ──────────────

    @patch("execution.django_judge.execute_django")
    def test_08_security_hidden_test_cases_redacted_for_student(self, mock_execute_django):
        """
        Verify that student polling GET /api/v1/submissions/{id}/ receives:
        - stdout and stderr for visible sample test cases.
        - Redacted ("") stdout and stderr for hidden test cases, preventing flag/solution leakage.
        """
        # Create a visible test case alongside the existing hidden test case
        tc_visible = ExamTestCase.objects.create(
            question=self.django_question,
            input_data="from django.test import TestCase\nclass Sample(TestCase): pass",
            expected_output="OK",
            is_hidden=False,
            order=2,
        )

        def mock_exec_side_effect(student_code, test_code, **kwargs):
            if "Sample" in test_code:
                return DjangoExecutionResult(
                    verdict="accepted",
                    stdout="Sample test: PASSED (visible feedback)",
                    stderr="",
                    output_matched=True,
                )
            else:
                return DjangoExecutionResult(
                    verdict="accepted",
                    stdout="Secret test: PASSED [FLAG: super_secret_django_key_123]",
                    stderr="Secret debug trace: app.models line 42",
                    output_matched=True,
                )

        mock_execute_django.side_effect = mock_exec_side_effect

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        res = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_202_ACCEPTED)
        submission_id = res.data["data"]["submission_id"]

        # Student queries submission status
        res_status = self.client.get(f"/api/v1/submissions/{submission_id}/")
        self.assertEqual(res_status.status_code, status.HTTP_200_OK)

        test_results = res_status.data["data"]["test_results"]
        self.assertEqual(len(test_results), 2)

        # Result 1: Hidden test case
        hidden_res = next(r for r in test_results if r["test_case_order"] == self.test_case_1.order)
        self.assertEqual(hidden_res["stdout"], "")
        self.assertEqual(hidden_res["stderr"], "")
        self.assertNotIn("super_secret_django_key_123", str(res_status.data))

        # Result 2: Visible test case
        visible_res = next(r for r in test_results if r["test_case_order"] == tc_visible.order)
        self.assertEqual(visible_res["stdout"], "Sample test: PASSED (visible feedback)")

    # ─── 9. Failure Handling: Judge Internal Error Produces Safe State ───────────

    @patch("execution.django_judge.execute_django")
    def test_09_failure_handling_judge_internal_error(self, mock_execute_django):
        """
        Verify that if the judge sandbox encounters an internal error (e.g., container failure):
        1. Submission verdict is set to INTERNAL_ERROR.
        2. Score is 0.00 (fail-safe: no marks awarded on internal failure).
        3. Submission is not accepted.
        """
        mock_execute_django.return_value = DjangoExecutionResult(
            verdict="internal_error",
            stdout="",
            stderr="Sandbox runner crashed: SIGKILL received",
            exit_code=137,
            output_matched=False,
        )

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        submission_id = response.data["data"]["submission_id"]

        sub = Submission.objects.get(pk=submission_id)
        self.assertEqual(sub.verdict, SubmissionVerdict.INTERNAL_ERROR)
        self.assertEqual(sub.score, Decimal("0.00"))
        self.assertEqual(sub.passed_test_cases, 0)

    # ─── 10. Compilation / Syntax Error Handling ────────────────────────────────

    @patch("execution.django_judge.execute_django")
    def test_10_compilation_error_handling(self, mock_execute_django):
        """
        Verify that if the student submits code with syntax/import errors:
        1. Verdict is set to COMPILATION_ERROR.
        2. Score is 0.00.
        3. compiler_output is populated and returned in the status response.
        """
        mock_execute_django.return_value = DjangoExecutionResult(
            verdict="compilation_error",
            compiler_output="SyntaxError: invalid syntax in app/views.py at line 3",
            stderr="SyntaxError: invalid syntax in app/views.py at line 3",
            exit_code=1,
            output_matched=False,
        )

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        submission_id = response.data["data"]["submission_id"]

        sub = Submission.objects.get(pk=submission_id)
        self.assertEqual(sub.verdict, SubmissionVerdict.COMPILATION_ERROR)
        self.assertEqual(sub.score, Decimal("0.00"))
        self.assertIn("SyntaxError", sub.compiler_output)

        # Verify status endpoint returns compiler_output
        res_status = self.client.get(f"/api/v1/submissions/{submission_id}/")
        self.assertEqual(res_status.status_code, status.HTTP_200_OK)
        self.assertEqual(res_status.data["data"]["verdict"], "compilation_error")
        self.assertIn("SyntaxError", res_status.data["data"]["compiler_output"])

    # ─── 11. Submission Status View Serialization ───────────────────────────────

    @patch("execution.django_judge.execute_django")
    def test_11_submission_status_view_serialization(self, mock_execute_django):
        """
        Verify the complete JSON schema returned by GET /api/v1/submissions/{id}/
        matches all required frontend contracts for Django questions.
        """
        mock_execute_django.return_value = DjangoExecutionResult(
            verdict="accepted",
            stdout="OK",
            exit_code=0,
            time_ms=250,
            output_matched=True,
        )

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        submission_id = response.data["data"]["submission_id"]

        res_status = self.client.get(f"/api/v1/submissions/{submission_id}/")
        self.assertEqual(res_status.status_code, status.HTTP_200_OK)

        data = res_status.data["data"]
        expected_fields = [
            "id",
            "question",
            "language",
            "verdict",
            "score",
            "passed_test_cases",
            "total_test_cases",
            "judged_at",
            "test_results",
        ]
        for field in expected_fields:
            self.assertIn(field, data, f"Missing field '{field}' in status response")

        self.assertEqual(data["id"], submission_id)
        self.assertEqual(data["question"], self.django_question.id)
        self.assertEqual(data["language"], "django")
        self.assertEqual(data["verdict"], "accepted")
        self.assertEqual(Decimal(str(data["score"])), Decimal("20.00"))
        self.assertEqual(data["passed_test_cases"], 1)
        self.assertEqual(data["total_test_cases"], 1)

    # ─── 12. Universal Evaluation Dispatcher Django Compatibility ───────────────

    def test_12_evaluation_dispatcher_django_compatibility(self):
        """
        Verify that evaluate_answer correctly handles QuestionType.DJANGO:
        1. When judged submission exists -> returns status EVALUATED, is_correct, and matching score.
        2. When empty -> returns status EVALUATED, verdict UNANSWERED, score 0.00.
        """
        # Case A: Judged submission exists
        sub = Submission.objects.create(
            session=self.session,
            question=self.django_question,
            language="django",
            code=json.dumps(self.valid_student_files),
            verdict=SubmissionVerdict.ACCEPTED,
            score=Decimal("20.00"),
            passed_test_cases=1,
            total_test_cases=1,
        )

        res_judged = evaluate_answer(
            self.django_question,
            {"language": "django", "files": self.valid_student_files},
            session=self.session,
        )
        self.assertEqual(res_judged["status"], "EVALUATED")
        self.assertTrue(res_judged["is_correct"])
        self.assertEqual(res_judged["score"], Decimal("20.00"))
        self.assertEqual(res_judged["max_score"], Decimal("20.00"))
        self.assertEqual(res_judged["verdict"], "CORRECT")

        # Case B: Empty answer payload -> UNANSWERED
        res_empty = evaluate_answer(
            self.django_question,
            {},
            session=None,
        )
        self.assertEqual(res_empty["status"], "EVALUATED")
        self.assertFalse(res_empty["is_correct"])
        self.assertEqual(res_empty["score"], Decimal("0.00"))
        self.assertEqual(res_empty["verdict"], "UNANSWERED")

    # ─── 13. Proportional Scoring for Multiple Hidden Test Cases ────────────────

    @patch("execution.django_judge.execute_django")
    def test_13_proportional_scoring_multiple_hidden_test_cases(self, mock_execute_django):
        """
        Verify proportional score calculation when question has multiple hidden test cases:
        Question marks = 30
        TC 1 (hidden): accepted
        TC 2 (hidden): wrong_answer
        TC 3 (hidden): accepted
        Result: 2/3 * 30 = 20.00 score, overall verdict = WRONG_ANSWER.
        """
        self.django_question.marks = 30
        self.django_question.save(update_fields=["marks"])

        tc_2 = ExamTestCase.objects.create(
            question=self.django_question,
            input_data="class TC2(TestCase): pass",
            expected_output="OK",
            is_hidden=True,
            order=2,
        )
        tc_3 = ExamTestCase.objects.create(
            question=self.django_question,
            input_data="class TC3(TestCase): pass",
            expected_output="OK",
            is_hidden=True,
            order=3,
        )

        def mock_judge_cases(student_code, test_code, **kwargs):
            if "TC2" in test_code:
                return DjangoExecutionResult(
                    verdict="wrong_answer",
                    stdout="AssertionError: value mismatch",
                    exit_code=1,
                    output_matched=False,
                )
            return DjangoExecutionResult(
                verdict="accepted",
                stdout="OK",
                exit_code=0,
                output_matched=True,
            )

        mock_execute_django.side_effect = mock_judge_cases

        self.client.force_authenticate(user=self.student)
        payload = {
            "question_id": self.django_question.id,
            "language": "django",
            "answer": {"files": self.valid_student_files},
        }

        response = self.client.post(SUBMIT_URL, payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        submission_id = response.data["data"]["submission_id"]

        sub = Submission.objects.get(pk=submission_id)
        # 2 of 3 hidden passed -> 2/3 * 30 = 20.00
        self.assertEqual(sub.verdict, SubmissionVerdict.WRONG_ANSWER)
        self.assertEqual(sub.score, Decimal("20.00"))
        self.assertEqual(sub.passed_test_cases, 2)
        self.assertEqual(sub.total_test_cases, 3)

        # Verify session score aggregation matches
        self.session.refresh_from_db()
        self.assertEqual(self.session.score, Decimal("20.00"))
