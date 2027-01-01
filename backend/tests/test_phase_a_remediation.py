"""
Phase A Remediation Regression Tests.

Covers:
1. ExamSession.flag_and_submit() preserves AnswerDrafts & CodeDrafts.
2. SQL and Django submission handling and score aggregation.
3. execute_submission hidden-test fallback when no hidden tests exist.
4. VSCodeProxyView authentication, cross-student isolation, expiry, and HTTP 426 WS.
5. HeartbeatView lockdown spoofing rejection.
6. LaunchTicketView handles TERMINATED status without AttributeError.
7. short_answer regex evaluation reads accepted_answers.
8. AdminStudentView non-numeric department/program filtering.
9. PaperFeedbackDetailView hides draft/in-progress reviews.
10. EnterExamView logs EXAM_ENTERED instead of EXAM_SUBMITTED.
11. AdminSecurityEventListView permits proctors.
"""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch, MagicMock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from academic.models import Department, FacultySubjectAssignment, Program, Subject
from evaluation.aggregation import aggregate_exam_score
from evaluation.evaluators.text import evaluate_short_answer
from exams.models import (
    Exam,
    ExamEnrollment,
    PaperReview,
    Question,
    QuestionPaper,
    QuestionType,
    ReviewStatus,
    TestCase as QuestionTestCase,
)
from execution.tasks import execute_submission
from security.models import SecurityEvent, SecurityEventType
from sessions.models import AnswerDraft, CodeDraft, ExamSession
from submissions.models import Submission, SubmissionVerdict

User = get_user_model()


class PhaseARemediationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        now = timezone.now()

        self.admin = User.objects.create_user(
            email="pa_admin@test.edu", password="pw", role="admin", full_name="Admin"
        )
        self.proctor = User.objects.create_user(
            email="pa_proctor@test.edu", password="pw", role="proctor", full_name="Proctor"
        )
        self.faculty = User.objects.create_user(
            email="pa_faculty@test.edu", password="pw", role="faculty", full_name="Faculty"
        )
        self.reviewer = User.objects.create_user(
            email="pa_reviewer@test.edu", password="pw", role="faculty", full_name="Reviewer"
        )
        self.student1 = User.objects.create_user(
            email="pa_s1@test.edu", password="pw", role="student", full_name="Student One"
        )
        self.student2 = User.objects.create_user(
            email="pa_s2@test.edu", password="pw", role="student", full_name="Student Two"
        )

        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.prog = Program.objects.create(
            department=self.dept, code="BTECH", name="B.Tech CSE", total_semesters=8
        )
        self.subj = Subject.objects.create(
            department=self.dept, program=self.prog, code="CS101", name="Intro", semester=1, credits=4
        )

        self.exam = Exam.objects.create(
            title="Phase A Exam",
            created_by=self.admin,
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(hours=2),
            duration_seconds=3600,
            is_published=True,
        )

        self.q_mcq = Question.objects.create(
            exam=self.exam,
            order=1,
            title="MCQ Q",
            statement="2+2?",
            question_type=QuestionType.MCQ_SINGLE,
            type_config={
                "options": [
                    {"id": "a", "text": "4", "is_correct": True},
                    {"id": "b", "text": "5", "is_correct": False},
                ]
            },
            marks=Decimal("5.00"),
        )
        self.q_sql = Question.objects.create(
            exam=self.exam,
            order=2,
            title="SQL Q",
            statement="Select all",
            question_type=QuestionType.SQL,
            type_config={"scaffold_mode": "single_file"},
            marks=Decimal("10.00"),
        )
        self.q_django = Question.objects.create(
            exam=self.exam,
            order=3,
            title="Django Q",
            statement="Build view",
            question_type=QuestionType.DJANGO,
            type_config={"scaffold_mode": "multi_file"},
            marks=Decimal("15.00"),
        )
        self.q_code = Question.objects.create(
            exam=self.exam,
            order=4,
            title="Code Q",
            statement="Print hi",
            question_type=QuestionType.CODING,
            type_config={"scaffold_mode": "single_file"},
            marks=Decimal("10.00"),
        )
        QuestionTestCase.objects.create(
            question=self.q_code,
            input_data="",
            expected_output="hi",
            is_hidden=False,
            order=1,
        )

        self.enrollment1 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student1, status=ExamEnrollment.Status.STARTED
        )
        self.session1 = ExamSession.objects.create(
            enrollment=self.enrollment1,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(minutes=55),
            lockdown_status=ExamSession.LockdownStatus.LOST,
        )
        self.enrollment2 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student2, status=ExamEnrollment.Status.STARTED
        )
        self.session2 = ExamSession.objects.create(
            enrollment=self.enrollment2,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(minutes=55),
        )

    def test_vscode_proxy_auth_and_isolation(self):
        token1 = f"exam_{self.session1.pk}_q_{self.q_django.pk}"
        url = f"/api/v1/execution/vscode/proxy/{token1}/"

        # Unauthenticated rejected
        self.assertEqual(self.client.get(url).status_code, 401)

        # Cross-student rejected with 404
        self.client.force_authenticate(user=self.student2)
        self.assertEqual(self.client.get(url).status_code, 404)

        # WebSocket upgrade returns 426 for owning student
        self.client.force_authenticate(user=self.student1)
        resp = self.client.get(url, HTTP_UPGRADE="websocket")
        self.assertEqual(resp.status_code, 426)

        # Expired session rejected with 404
        self.session1.expires_at = timezone.now() - timedelta(seconds=10)
        self.session1.save(update_fields=["expires_at"])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_vscode_status_connection_token_isolation(self):
        from execution.vscode_tasks import (
            VSCODE_PORT_CACHE_KEY,
            VSCODE_STATUS_CACHE_KEY,
            VSCODE_TOKEN_CACHE_KEY,
        )

        token1 = f"exam_{self.session1.pk}_q_{self.q_django.pk}"
        cache.set(VSCODE_STATUS_CACHE_KEY.format(session_token=token1), "running", 300)
        cache.set(VSCODE_PORT_CACHE_KEY.format(session_token=token1), 43210, 300)
        cache.set(VSCODE_TOKEN_CACHE_KEY.format(session_token=token1), "secret-conn-tok", 300)

        status_url = f"/api/v1/execution/vscode/status/?question_id={self.q_django.pk}"

        # Unauthenticated rejected
        self.assertEqual(self.client.get(status_url).status_code, 401)

        # Owning student receives connection_token
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(status_url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["connection_token"], "secret-conn-tok")

        # Cross-student does not receive student1's token
        self.client.force_authenticate(user=self.student2)
        res2 = self.client.get(status_url)
        self.assertEqual(res2.status_code, 200)
        self.assertIsNone(res2.data["connection_token"])

        # Terminated session rejected
        self.session1.status = ExamSession.Status.TERMINATED
        self.session1.save(update_fields=["status"])
        self.client.force_authenticate(user=self.student1)
        self.assertEqual(self.client.get(status_url).status_code, 403)

    def test_heartbeat_cannot_spoof_active_lockdown(self):
        self.client.force_authenticate(user=self.student1)
        res = self.client.post(
            "/api/v1/sessions/heartbeat/",
            {"lockdown_status": "active"},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.session1.refresh_from_db()
        self.assertEqual(self.session1.lockdown_status, ExamSession.LockdownStatus.LOST)

    @patch("execution.tasks.execute_submission.apply_async")
    def test_flag_and_submit_preserves_answer_and_code_drafts(self, mock_async):
        mock_async.return_value = MagicMock(id="task-123")
        AnswerDraft.objects.create(
            session=self.session1,
            question=self.q_mcq,
            answer_payload={"selected_option_id": "a"},
        )
        AnswerDraft.objects.create(
            session=self.session1,
            question=self.q_sql,
            answer_payload={"code": "SELECT 1;", "language": "sql"},
        )
        AnswerDraft.objects.create(
            session=self.session1,
            question=self.q_django,
            answer_payload={"files": {"app/views.py": "def f(r): pass"}},
        )
        CodeDraft.objects.create(
            session=self.session1,
            question=self.q_code,
            language="python",
            code="print('hi')",
        )

        self.session1.flag_and_submit(reason="Too many violations")
        self.session1.refresh_from_db()
        self.assertEqual(self.session1.status, ExamSession.Status.TERMINATED)
        self.assertTrue(self.session1.is_flagged)

        # All 4 drafts converted to Submissions
        self.assertTrue(Submission.objects.filter(session=self.session1, question=self.q_mcq).exists())
        self.assertTrue(Submission.objects.filter(session=self.session1, question=self.q_sql).exists())
        self.assertTrue(Submission.objects.filter(session=self.session1, question=self.q_django).exists())
        self.assertTrue(Submission.objects.filter(session=self.session1, question=self.q_code).exists())

        # MCQ score aggregated immediately
        self.assertEqual(self.session1.score, Decimal("5.00"))

    def test_sql_and_django_aggregation_from_drafts(self):
        AnswerDraft.objects.create(
            session=self.session1,
            question=self.q_sql,
            answer_payload={"code": "SELECT * FROM t;", "language": "sql"},
        )
        AnswerDraft.objects.create(
            session=self.session1,
            question=self.q_django,
            answer_payload={"files": {"app/models.py": "# model"}},
        )
        res = aggregate_exam_score(self.session1)
        self.assertTrue(res["has_running_code"])
        sql_sub = Submission.objects.get(session=self.session1, question=self.q_sql)
        dj_sub = Submission.objects.get(session=self.session1, question=self.q_django)
        self.assertEqual(sql_sub.language, "sql")
        self.assertEqual(dj_sub.language, "django")
        self.assertIn("app/models.py", dj_sub.code)

    @patch("execution.sandbox.judge")
    def test_execute_submission_public_fallback_when_no_hidden_tests(self, mock_judge):
        sub = Submission.objects.create(
            session=self.session1,
            question=self.q_code,
            language="python",
            code="print('hi')",
            verdict=SubmissionVerdict.PENDING,
        )
        tc = self.q_code.test_cases.first()
        mock_judge.return_value = [
            {
                "test_case_id": tc.pk,
                "verdict": "accepted",
                "stdout": "hi",
                "stderr": "",
                "time_ms": 10,
                "memory_mb": 12,
                "output_matched": True,
            }
        ]
        execute_submission(sub.pk)
        sub.refresh_from_db()
        self.assertEqual(sub.verdict, SubmissionVerdict.ACCEPTED)
        self.assertEqual(sub.score, Decimal("10.00"))

    def test_short_answer_regex_evaluation(self):
        q = Question(
            marks=Decimal("4.00"),
            negative_marks=Decimal("0.00"),
            type_config={
                "match_strategy": "regex",
                "accepted_answers": [r"^HTTP\s+200$"],
                "case_sensitive": False,
            },
        )
        self.assertTrue(evaluate_short_answer(q, {"text_answer": "http  200"})["is_correct"])
        self.assertFalse(evaluate_short_answer(q, {"text_answer": "HTTP 404"})["is_correct"])

    def test_launch_ticket_handles_terminated_session(self):
        self.exam.require_lockdown_client = True
        self.exam.save(update_fields=["require_lockdown_client"])
        self.session1.status = ExamSession.Status.TERMINATED
        self.session1.save(update_fields=["status"])

        self.client.force_authenticate(user=self.student1)
        res = self.client.post("/api/v1/sessions/launch-ticket/", {"exam_id": self.exam.pk}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_admin_student_filter_non_numeric(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/auth/students/?department=CSE&program=BTECH")
        self.assertEqual(res.status_code, 200)

    def test_draft_paper_review_feedback_hidden_from_author(self):
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty,
            department=self.dept,
            program=self.prog,
            subject=self.subj,
            semester=1,
            section="A",
            academic_year="2025-26",
            is_active=True,
        )
        paper = QuestionPaper.objects.create(
            title="Review Paper",
            subject=self.subj,
            department=self.dept,
            program=self.prog,
            semester=1,
            created_by=self.faculty,
            status="approved",
            version=1,
        )
        PaperReview.objects.create(
            paper=paper,
            paper_version=1,
            reviewer=self.reviewer,
            status=ReviewStatus.IN_PROGRESS,
            overall_feedback="Secret draft feedback",
        )
        self.client.force_authenticate(user=self.faculty)
        res = self.client.get(f"/api/v1/exams/papers/{paper.pk}/feedback/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["overall_feedbacks"], [])

    def test_proctor_can_view_security_events(self):
        SecurityEvent.log(
            session=self.session1,
            event_type=SecurityEventType.EXAM_ENTERED,
            payload={"action": "exam_entered"},
            source="server",
        )
        self.client.force_authenticate(user=self.proctor)
        res = self.client.get("/api/v1/security/events/admin/")
        self.assertEqual(res.status_code, 200)
        event_types = [e["event_type"] for e in res.data.get("results", res.data)]
        self.assertIn(SecurityEventType.EXAM_ENTERED, event_types)

    def _seed_vscode_cache(self, session_pk, question_pk):
        from execution.vscode_tasks import (
            VSCODE_IP_CACHE_KEY,
            VSCODE_PORT_CACHE_KEY,
            VSCODE_STATUS_CACHE_KEY,
            VSCODE_TOKEN_CACHE_KEY,
        )

        tok = f"exam_{session_pk}_q_{question_pk}"
        cache.set(VSCODE_STATUS_CACHE_KEY.format(session_token=tok), "running", 300)
        cache.set(VSCODE_PORT_CACHE_KEY.format(session_token=tok), 41000, 300)
        cache.set(VSCODE_IP_CACHE_KEY.format(session_token=tok), "172.18.0.5", 300)
        cache.set(VSCODE_TOKEN_CACHE_KEY.format(session_token=tok), "conn-tok-secret", 300)
        return tok

    def _assert_vscode_cache_cleared(self, tok):
        from execution.vscode_tasks import (
            VSCODE_IP_CACHE_KEY,
            VSCODE_PORT_CACHE_KEY,
            VSCODE_STATUS_CACHE_KEY,
            VSCODE_TOKEN_CACHE_KEY,
        )

        for key in (
            VSCODE_STATUS_CACHE_KEY,
            VSCODE_PORT_CACHE_KEY,
            VSCODE_IP_CACHE_KEY,
            VSCODE_TOKEN_CACHE_KEY,
        ):
            self.assertIsNone(cache.get(key.format(session_token=tok)))

    @patch("execution.vscode_container.stop_vscode_container")
    def test_complete_stops_vscode_and_revokes_token(self, mock_stop):
        tok = self._seed_vscode_cache(self.session1.pk, self.q_django.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.session1.complete()
        self.assertEqual(self.session1.status, ExamSession.Status.COMPLETED)
        mock_stop.assert_called_once_with(tok)
        self._assert_vscode_cache_cleared(tok)

    @patch("execution.vscode_container.stop_vscode_container")
    def test_auto_submit_stops_vscode_and_revokes_token(self, mock_stop):
        tok = self._seed_vscode_cache(self.session1.pk, self.q_django.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.session1.auto_submit(reason="Timer expired")
        self.assertEqual(self.session1.status, ExamSession.Status.AUTO_SUBMITTED)
        mock_stop.assert_called_once_with(tok)
        self._assert_vscode_cache_cleared(tok)

    @patch("execution.vscode_container.stop_vscode_container")
    def test_flag_and_submit_stops_vscode_and_revokes_token(self, mock_stop):
        tok = self._seed_vscode_cache(self.session1.pk, self.q_django.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.session1.flag_and_submit(reason="Violation limit")
        self.assertEqual(self.session1.status, ExamSession.Status.TERMINATED)
        mock_stop.assert_called_once_with(tok)
        self._assert_vscode_cache_cleared(tok)

    @patch("execution.vscode_container.stop_vscode_container")
    def test_time_out_stops_vscode_and_revokes_token(self, mock_stop):
        tok = self._seed_vscode_cache(self.session1.pk, self.q_django.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.session1.time_out()
        self.assertEqual(self.session1.status, ExamSession.Status.TIMED_OUT)
        mock_stop.assert_called_once_with(tok)
        self._assert_vscode_cache_cleared(tok)

    @patch("execution.vscode_container.stop_vscode_container")
    def test_cleanup_idempotent_and_resilient_to_docker_failure(self, mock_stop):
        from execution.vscode_container import cleanup_vscode_for_session

        tok = self._seed_vscode_cache(self.session1.pk, self.q_django.pk)
        mock_stop.side_effect = RuntimeError("Docker daemon unreachable")

        # First call raises internally, still clears Redis and does not propagate
        cleaned = cleanup_vscode_for_session(self.session1.pk, self.exam.pk)
        self.assertEqual(cleaned, 1)
        self._assert_vscode_cache_cleared(tok)

        # Second call is a safe no-op
        mock_stop.reset_mock()
        cleaned2 = cleanup_vscode_for_session(self.session1.pk, self.exam.pk)
        self.assertEqual(cleaned2, 0)
        mock_stop.assert_not_called()

    @patch("execution.vscode_container.stop_vscode_container")
    def test_admin_terminate_stops_vscode_and_revokes_token(self, mock_stop):
        tok = self._seed_vscode_cache(self.session1.pk, self.q_django.pk)
        self.client.force_authenticate(user=self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            res = self.client.post(f"/api/v1/sessions/{self.session1.pk}/terminate/")
        self.assertEqual(res.status_code, 200)
        mock_stop.assert_called_once_with(tok)
        self._assert_vscode_cache_cleared(tok)

    @patch("execution.tasks.execute_submission.apply_async")
    def test_auto_submit_filters_non_coding_code_drafts_and_tracks_jobs(self, mock_async):
        from execution.models import ExecutionJob

        mock_async.side_effect = [
            MagicMock(id="task-code-1"),
            MagicMock(id="task-sql-1"),
            MagicMock(id="task-django-1"),
        ]
        # Valid executable drafts
        CodeDraft.objects.create(session=self.session1, question=self.q_code, language="python3", code="print(1)")
        CodeDraft.objects.create(session=self.session1, question=self.q_code, language="cpp", code="int main(){}")  # duplicate question
        CodeDraft.objects.create(session=self.session1, question=self.q_sql, language="sql", code="SELECT 1;")
        CodeDraft.objects.create(session=self.session1, question=self.q_django, language="django", code="pass")
        # Non-coding draft that must be ignored
        CodeDraft.objects.create(session=self.session1, question=self.q_mcq, language="python3", code="stale")

        self.session1.auto_submit(reason="Timer expired")

        self.assertEqual(mock_async.call_count, 3)
        self.assertFalse(Submission.objects.filter(session=self.session1, question=self.q_mcq).exists())
        self.assertEqual(ExecutionJob.objects.filter(submission__session=self.session1).count(), 3)
        for q in (self.q_code, self.q_sql, self.q_django):
            subs = Submission.objects.filter(session=self.session1, question=q)
            self.assertEqual(subs.count(), 1)
            sub = subs.first()
            self.assertEqual(sub.status, "PENDING")
            self.assertEqual(sub.verdict, SubmissionVerdict.PENDING)
            self.assertEqual(sub.max_score, q.marks)
            job = ExecutionJob.objects.get(submission=sub)
            self.assertEqual(job.job_type, ExecutionJob.JobType.SUBMIT)
            self.assertEqual(job.celery_task_id, sub.celery_task_id)
            self.assertTrue(bool(job.celery_task_id))

    @patch("execution.tasks.execute_submission.apply_async")
    def test_flag_and_submit_filters_non_coding_code_drafts_and_respects_existing(self, mock_async):
        from execution.models import ExecutionJob

        mock_async.side_effect = [MagicMock(id="task-sql-2"), MagicMock(id="task-django-2")]
        # Pre-existing submission for q_code must not be duplicated
        Submission.objects.create(
            session=self.session1,
            question=self.q_code,
            language="python3",
            code="print(0)",
            verdict=SubmissionVerdict.ACCEPTED,
            status="evaluated",
            max_score=self.q_code.marks,
        )
        CodeDraft.objects.create(session=self.session1, question=self.q_code, language="python3", code="print(2)")
        CodeDraft.objects.create(session=self.session1, question=self.q_sql, language="sql", code="SELECT 2;")
        CodeDraft.objects.create(session=self.session1, question=self.q_django, language="django", code="pass")
        CodeDraft.objects.create(session=self.session1, question=self.q_mcq, language="python3", code="stale")

        self.session1.flag_and_submit(reason="Too many violations")

        self.assertEqual(mock_async.call_count, 2)
        self.assertEqual(Submission.objects.filter(session=self.session1, question=self.q_code).count(), 1)
        self.assertFalse(Submission.objects.filter(session=self.session1, question=self.q_mcq).exists())
        for q in (self.q_sql, self.q_django):
            sub = Submission.objects.get(session=self.session1, question=q)
            self.assertEqual(sub.status, "PENDING")
            self.assertEqual(sub.max_score, q.marks)
            job = ExecutionJob.objects.get(submission=sub)
            self.assertEqual(job.celery_task_id, sub.celery_task_id)

    @patch("execution.tasks.execute_submission.apply_async")
    def test_auto_submit_marks_execution_job_failed_on_dispatch_error(self, mock_async):
        from execution.models import ExecutionJob

        mock_async.side_effect = RuntimeError("Broker down")
        CodeDraft.objects.create(session=self.session1, question=self.q_code, language="python3", code="print(1)")

        self.session1.auto_submit(reason="Timer expired")

        sub = Submission.objects.get(session=self.session1, question=self.q_code)
        job = ExecutionJob.objects.get(submission=sub)
        self.assertEqual(job.status, ExecutionJob.JobStatus.FAILED)
        self.assertIn("Broker down", job.error_detail)
        self.assertEqual(sub.celery_task_id, "")

    @patch("execution.tasks.execute_submission.apply_async")
    def test_flag_and_submit_marks_execution_job_failed_on_dispatch_error(self, mock_async):
        from execution.models import ExecutionJob

        mock_async.side_effect = RuntimeError("Broker unavailable")
        CodeDraft.objects.create(session=self.session1, question=self.q_code, language="python3", code="print(1)")

        self.session1.flag_and_submit(reason="Violation limit")
        self.session1.refresh_from_db()

        self.assertEqual(self.session1.status, ExamSession.Status.TERMINATED)
        self.assertTrue(self.session1.is_flagged)
        sub = Submission.objects.get(session=self.session1, question=self.q_code)
        self.assertEqual(sub.status, "PENDING")
        self.assertEqual(sub.verdict, SubmissionVerdict.PENDING)
        self.assertEqual(sub.celery_task_id, "")
        job = ExecutionJob.objects.get(submission=sub)
        self.assertEqual(job.status, ExecutionJob.JobStatus.FAILED)
        self.assertIn("Broker unavailable", job.error_detail)
        self.assertEqual(job.celery_task_id, "")

    @patch("execution.tasks.execute_submission.apply_async")
    def test_auto_submit_skips_whitespace_only_coding_draft(self, mock_async):
        from execution.models import ExecutionJob

        mock_async.return_value = MagicMock(id="task-valid-only")
        CodeDraft.objects.create(session=self.session1, question=self.q_sql, language="sql", code="   \n\t  ")
        CodeDraft.objects.create(session=self.session1, question=self.q_code, language="python3", code="print('ok')")

        self.session1.auto_submit(reason="Timer expired")

        self.assertEqual(mock_async.call_count, 1)
        self.assertFalse(Submission.objects.filter(session=self.session1, question=self.q_sql).exists())
        self.assertFalse(ExecutionJob.objects.filter(submission__session=self.session1, submission__question=self.q_sql).exists())
        sub = Submission.objects.get(session=self.session1, question=self.q_code)
        job = ExecutionJob.objects.get(submission=sub)
        self.assertEqual(job.celery_task_id, "task-valid-only")
        self.assertEqual(sub.celery_task_id, "task-valid-only")
