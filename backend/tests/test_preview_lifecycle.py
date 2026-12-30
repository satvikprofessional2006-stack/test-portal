"""
Test Suite: Phase 15 Stage 3 — Django Preview Container Lifecycle.

Coverage:
  1.  Model: PreviewSession creation, status transitions, helpers.
  2.  Model: UniqueConstraint — one active preview per (enrollment, question).
  3.  Model: expiry helpers (wall clock, heartbeat).
  4.  API:   POST /preview/start/  — happy path (async mode, Celery eager).
  5.  API:   POST /preview/start/  — missing/invalid fields rejected.
  6.  API:   POST /preview/start/  — non-Django question type rejected (400).
  7.  API:   POST /preview/start/  — no active session → 403.
  8.  API:   POST /preview/start/  — question from different exam → 403.
  9.  API:   POST /preview/start/  — 409 when active preview already exists.
  10. API:   GET  /preview/status/ — returns correct status for each state.
  11. API:   GET  /preview/status/ — expired wall-clock preview auto-transitioned.
  12. API:   POST /preview/ping/   — extends last_activity_at.
  13. API:   POST /preview/ping/   — expired preview → 410.
  14. API:   POST /preview/stop/   — stops active preview.
  15. API:   POST /preview/stop/   — idempotent on already-stopped preview.
  16. Security: student A cannot access student B's preview via status/ping/stop.
  17. Security: admin cannot call student-only endpoints.
  18. Scaffold integration: invalid files (protected file modified) → 400.
  19. Cleanup task: marks expired-by-wall-clock previews as EXPIRED.
  20. Cleanup task: marks idle-heartbeat previews as EXPIRED.

Notes:
  - Docker is NOT available in the test environment. The tests mock
    `start_preview_container` and `stop_preview_container` to avoid real Docker
    calls and remain fast and deterministic.
  - CELERY_TASK_ALWAYS_EAGER = True so that launch_preview_container.apply_async
    runs synchronously in the test process.
"""

import datetime
from decimal import Decimal
from unittest.mock import patch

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
    ExamEnrollment,
)
from sessions.models import ExamSession
from execution.models import PreviewSession


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _make_exam_with_django_question(admin, faculty, student, dept, prog, subj):
    """
    Create: QuestionPaper → Exam → Question(django) → Enrollment → Session.
    Follows the same pattern as existing test suites (Question.exam FK).
    """
    paper = QuestionPaper.objects.create(
        title="Test Paper",
        subject=subj,
        department=dept,
        program=prog,
        created_by=faculty,
        version=1,
    )
    now = timezone.now()
    exam = Exam.objects.create(
        title="Django Web Dev Exam",
        subject=subj,
        question_paper=paper,
        question_paper_version=1,
        scheduled_start=now - timezone.timedelta(minutes=10),
        scheduled_end=now + timezone.timedelta(hours=2),
        duration_seconds=7200,
        is_published=True,
        created_by=admin,
    )
    q = Question.objects.create(
        exam=exam,
        order=1,
        title="Build a Django API",
        statement="Implement a simple REST API.",
        question_type=QuestionType.DJANGO,
        marks=10,
        type_config={
            "starter_files": [
                {
                    "path": "manage.py",
                    "content": "# manage.py placeholder",
                    "is_protected": True,
                },
                {
                    "path": "app/models.py",
                    "content": "from django.db import models\n",
                    "is_protected": False,
                },
            ],
            "submission_constraints": {
                "max_files": 20,
                "max_file_size_bytes": 65536,
                "max_total_size_bytes": 524288,
                "allow_file_creation": True,
            },
        },
    )
    enrollment = ExamEnrollment.objects.create(exam=exam, student=student)
    session = ExamSession.objects.create(
        enrollment=enrollment,
        started_at=now - timezone.timedelta(minutes=5),
        expires_at=now + timezone.timedelta(hours=1, minutes=55),
        status=ExamSession.Status.ACTIVE,
    )
    return paper, exam, q, enrollment, session


def _make_exam_with_mcq_question(admin, faculty, student, dept, prog, subj):
    """Create an exam with a non-Django (MCQ) question."""
    paper = QuestionPaper.objects.create(
        title="MCQ Paper",
        subject=subj,
        department=dept,
        program=prog,
        created_by=faculty,
        version=1,
    )
    now = timezone.now()
    exam = Exam.objects.create(
        title="MCQ Exam",
        subject=subj,
        question_paper=paper,
        question_paper_version=1,
        scheduled_start=now - timezone.timedelta(minutes=10),
        scheduled_end=now + timezone.timedelta(hours=2),
        duration_seconds=7200,
        is_published=True,
        created_by=admin,
    )
    q = Question.objects.create(
        exam=exam,
        order=1,
        title="MCQ Q1",
        statement="Pick the right answer.",
        question_type=QuestionType.MCQ_SINGLE,
        marks=5,
    )
    enrollment = ExamEnrollment.objects.create(exam=exam, student=student)
    session = ExamSession.objects.create(
        enrollment=enrollment,
        started_at=now - timezone.timedelta(minutes=5),
        expires_at=now + timezone.timedelta(hours=1, minutes=55),
        status=ExamSession.Status.ACTIVE,
    )
    return paper, exam, q, enrollment, session


# ─── Minimal valid files dict (matches scaffold starter_files) ────────────────
VALID_FILES = {
    "manage.py": "# manage.py placeholder",   # Protected — must match exactly
    "app/models.py": "from django.db import models\n# student code\n",
}


# ─── Test Classes ─────────────────────────────────────────────────────────────

@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=False,
    PREVIEW_HEARTBEAT_TIMEOUT_SECONDS=120,
    PREVIEW_MAX_LIFETIME_SECONDS=3600,
)
class PreviewSessionModelTests(TestCase):
    """Unit tests for the PreviewSession model."""

    def setUp(self):
        self.admin = User.objects.create_superuser(email="admin@preview.test", password="pw")
        self.student = User.objects.create_user(email="s@preview.test", password="pw", role="student")
        self.faculty = User.objects.create_user(email="f@preview.test", password="pw", role="faculty")
        self.dept = Department.objects.create(name="CS", code="CS")
        self.prog = Program.objects.create(name="BTech", code="BT", department=self.dept)
        self.subj = Subject.objects.create(name="Web", code="WB", department=self.dept)
        StudentAcademicEnrollment.objects.create(
            student=self.student, department=self.dept, program=self.prog,
            current_semester=3, is_active=True,
        )
        self.paper, self.exam, self.question, self.enrollment, self.exam_session = (
            _make_exam_with_django_question(
                self.admin, self.faculty, self.student,
                self.dept, self.prog, self.subj,
            )
        )

    def _make_preview(self, ps_status=PreviewSession.Status.STARTING, **kwargs):
        defaults = dict(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=ps_status,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
        )
        defaults.update(kwargs)
        return PreviewSession.objects.create(**defaults)

    # ── Test 1: Basic creation ────────────────────────────────────────────────
    def test_create_preview_session_defaults(self):
        p = self._make_preview()
        self.assertEqual(p.status, PreviewSession.Status.STARTING)
        self.assertIsNotNone(p.token)
        self.assertFalse(p.container_id)
        self.assertIsNone(p.container_ip)
        self.assertTrue(p.is_active)

    # ── Test 2: UniqueConstraint — one active per (enrollment, question) ──────
    def test_unique_active_preview_constraint(self):
        self._make_preview(ps_status=PreviewSession.Status.RUNNING)
        with self.assertRaises(Exception):
            self._make_preview(ps_status=PreviewSession.Status.RUNNING)

    def test_multiple_stopped_previews_allowed(self):
        """STOPPED and FAILED sessions don't count toward the unique constraint."""
        self._make_preview(ps_status=PreviewSession.Status.STOPPED)
        self._make_preview(ps_status=PreviewSession.Status.STOPPED)
        self._make_preview(ps_status=PreviewSession.Status.FAILED)
        self.assertEqual(
            PreviewSession.objects.filter(enrollment=self.enrollment).count(), 3
        )

    # ── Test 3: Expiry helpers ────────────────────────────────────────────────
    def test_is_expired_by_wall_clock_false_when_future(self):
        p = self._make_preview(expires_at=timezone.now() + datetime.timedelta(hours=1))
        self.assertFalse(p.is_expired_by_wall_clock)

    def test_is_expired_by_wall_clock_true_when_past(self):
        p = self._make_preview(expires_at=timezone.now() - datetime.timedelta(seconds=1))
        self.assertTrue(p.is_expired_by_wall_clock)

    def test_is_expired_by_heartbeat_false_when_recent(self):
        p = self._make_preview()
        PreviewSession.objects.filter(pk=p.pk).update(
            last_activity_at=timezone.now() - datetime.timedelta(seconds=30)
        )
        p.refresh_from_db()
        self.assertFalse(p.is_expired_by_heartbeat)

    def test_is_expired_by_heartbeat_true_when_stale(self):
        p = self._make_preview()
        PreviewSession.objects.filter(pk=p.pk).update(
            last_activity_at=timezone.now() - datetime.timedelta(seconds=200)
        )
        p.refresh_from_db()
        self.assertTrue(p.is_expired_by_heartbeat)

    # ── Test 4: mark_running ──────────────────────────────────────────────────
    def test_mark_running_sets_fields(self):
        p = self._make_preview()
        p.mark_running("abc123", "container_xyz", "/tmp/ws", "172.20.0.5")
        p.refresh_from_db()
        self.assertEqual(p.status, PreviewSession.Status.RUNNING)
        self.assertEqual(p.container_id, "abc123")
        self.assertEqual(p.container_ip, "172.20.0.5")
        self.assertIsNotNone(p.started_at)

    # ── Test 5: mark_failed ──────────────────────────────────────────────────
    def test_mark_failed_sets_fields(self):
        p = self._make_preview()
        p.mark_failed("something went wrong")
        p.refresh_from_db()
        self.assertEqual(p.status, PreviewSession.Status.FAILED)
        self.assertIn("something went wrong", p.error_detail)
        self.assertFalse(p.is_active)

    # ── Test 6: touch() ──────────────────────────────────────────────────────
    def test_touch_updates_last_activity(self):
        p = self._make_preview(ps_status=PreviewSession.Status.RUNNING)
        old_activity = p.last_activity_at
        p.touch()
        p.refresh_from_db()
        self.assertGreaterEqual(p.last_activity_at, old_activity)

    def test_touch_returns_false_for_inactive_session(self):
        p = self._make_preview(ps_status=PreviewSession.Status.STOPPED)
        result = p.touch()
        self.assertFalse(result)


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=False,
    PREVIEW_MAX_LIFETIME_SECONDS=3600,
    PREVIEW_HEARTBEAT_TIMEOUT_SECONDS=120,
)
class PreviewAPITests(TestCase):
    """Integration tests for the preview lifecycle API endpoints."""

    def setUp(self):
        self.admin = User.objects.create_superuser(email="admin@api.test", password="pw")
        self.student = User.objects.create_user(email="s@api.test", password="pw", role="student")
        self.student2 = User.objects.create_user(email="s2@api.test", password="pw", role="student")
        self.faculty = User.objects.create_user(email="f@api.test", password="pw", role="faculty")

        self.dept = Department.objects.create(name="CS", code="CSA")
        self.prog = Program.objects.create(name="BTech", code="BTA", department=self.dept)
        self.subj = Subject.objects.create(name="Web", code="WBA", department=self.dept)

        for s in [self.student, self.student2]:
            StudentAcademicEnrollment.objects.create(
                student=s, department=self.dept, program=self.prog,
                current_semester=3, is_active=True,
            )

        # Django exam for student 1
        self.paper, self.exam, self.question, self.enrollment, self.exam_session = (
            _make_exam_with_django_question(
                self.admin, self.faculty, self.student,
                self.dept, self.prog, self.subj,
            )
        )

        # MCQ exam for student 2
        self.mcq_paper, self.mcq_exam, self.mcq_question, self.enrollment2, self.exam_session2 = (
            _make_exam_with_mcq_question(
                self.admin, self.faculty, self.student2,
                self.dept, self.prog, self.subj,
            )
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.student)

    def _start_url(self):
        return "/api/v1/execution/preview/start/"

    def _status_url(self):
        return "/api/v1/execution/preview/status/"

    def _ping_url(self):
        return "/api/v1/execution/preview/ping/"

    def _stop_url(self):
        return "/api/v1/execution/preview/stop/"

    # ── Test: Happy path start ────────────────────────────────────────────────
    @patch("execution.preview_container.start_preview_container")
    def test_start_preview_returns_202(self, mock_start):
        mock_start.return_value = (True, "")
        resp = self.client.post(self._start_url(), {
            "question_id": self.question.pk,
            "files": VALID_FILES,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED, resp.data)
        self.assertIn("preview_id", resp.data)
        self.assertIn("token", resp.data)
        preview = PreviewSession.objects.get(pk=resp.data["preview_id"])
        self.assertIn(preview.status, [
            PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING
        ])

    # ── Test: Missing fields ──────────────────────────────────────────────────
    def test_start_preview_missing_question_id(self):
        resp = self.client.post(self._start_url(), {"files": VALID_FILES}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_start_preview_missing_files(self):
        resp = self.client.post(
            self._start_url(), {"question_id": self.question.pk}, format="json"
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_start_preview_empty_files_dict(self):
        resp = self.client.post(self._start_url(), {
            "question_id": self.question.pk, "files": {}
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_start_preview_files_not_dict(self):
        resp = self.client.post(self._start_url(), {
            "question_id": self.question.pk, "files": "just a string"
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    # ── Test: Non-Django question type rejected ──────────────────────────────
    def test_start_preview_non_django_question_rejected(self):
        """MCQ questions cannot have preview containers."""
        self.client.force_authenticate(user=self.student2)
        resp = self.client.post(self._start_url(), {
            "question_id": self.mcq_question.pk,
            "files": VALID_FILES,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("django", resp.data.get("error", "").lower())

    # ── Test: No active session → 403 ────────────────────────────────────────
    def test_start_preview_no_active_session(self):
        orphan = User.objects.create_user(email="orphan@test.com", password="pw", role="student")
        self.client.force_authenticate(user=orphan)
        resp = self.client.post(self._start_url(), {
            "question_id": self.question.pk,
            "files": VALID_FILES,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    # ── Test: Question from a different exam → rejected ──────────────────────
    @patch("execution.preview_container.start_preview_container")
    def test_start_preview_question_from_different_exam(self, mock_start):
        """Student cannot preview a question that doesn't belong to their exam."""
        resp = self.client.post(self._start_url(), {
            "question_id": self.mcq_question.pk,
            "files": VALID_FILES,
        }, format="json")
        # Should be 400 or 403 — question doesn't belong to this exam
        self.assertIn(resp.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN])

    # ── Test: 409 on duplicate active preview ────────────────────────────────
    @patch("execution.preview_container.start_preview_container")
    def test_start_preview_409_when_already_active(self, mock_start):
        mock_start.return_value = (True, "")
        resp1 = self.client.post(self._start_url(), {
            "question_id": self.question.pk,
            "files": VALID_FILES,
        }, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_202_ACCEPTED)

        # Force to STARTING so second request sees it
        preview = PreviewSession.objects.get(pk=resp1.data["preview_id"])
        if preview.status not in [PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING]:
            PreviewSession.objects.filter(pk=preview.pk).update(status=PreviewSession.Status.STARTING)

        resp2 = self.client.post(self._start_url(), {
            "question_id": self.question.pk,
            "files": VALID_FILES,
        }, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_409_CONFLICT)

    # ── Test: Status endpoint ────────────────────────────────────────────────
    def test_status_returns_correct_state(self):
        preview = PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
            container_id="abc",
            container_name="container_abc",
            container_ip="172.20.0.5",
        )
        resp = self.client.get(self._status_url(), {"question_id": self.question.pk})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], PreviewSession.Status.RUNNING)
        self.assertEqual(resp.data["preview_id"], preview.pk)
        self.assertIsNotNone(resp.data["seconds_remaining"])

    def test_status_404_when_no_preview(self):
        resp = self.client.get(self._status_url(), {"question_id": self.question.pk})
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    # ── Test: Auto-expire expired wall-clock preview in status view ──────────
    @patch("execution.preview_container.stop_preview_container")
    def test_status_auto_expires_wall_clock_expired_preview(self, mock_stop):
        def _side_effect(preview, expired=False):
            PreviewSession.objects.filter(pk=preview.pk).update(
                status=PreviewSession.Status.EXPIRED
            )
        mock_stop.side_effect = _side_effect

        PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() - datetime.timedelta(seconds=5),
            container_id="old_container",
            container_name="old_preview",
        )
        resp = self.client.get(self._status_url(), {"question_id": self.question.pk})
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], PreviewSession.Status.EXPIRED)
        mock_stop.assert_called_once()

    # ── Test: Ping extends last_activity_at ──────────────────────────────────
    def test_ping_extends_heartbeat(self):
        preview = PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
            container_id="c",
            container_name="cn",
        )
        old_ts = preview.last_activity_at
        resp = self.client.post(self._ping_url(), {"question_id": self.question.pk}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], PreviewSession.Status.RUNNING)
        preview.refresh_from_db()
        self.assertGreaterEqual(preview.last_activity_at, old_ts)

    # ── Test: Ping on expired → 410 ──────────────────────────────────────────
    @patch("execution.preview_container.stop_preview_container")
    def test_ping_expired_returns_410(self, mock_stop):
        PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() - datetime.timedelta(seconds=10),
            container_id="c",
            container_name="cn",
        )
        resp = self.client.post(self._ping_url(), {"question_id": self.question.pk}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_410_GONE)

    def test_ping_no_active_preview_returns_404(self):
        resp = self.client.post(self._ping_url(), {"question_id": self.question.pk}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    # ── Test: Stop active preview ────────────────────────────────────────────
    @patch("execution.preview_container.stop_preview_container")
    def test_stop_active_preview(self, mock_stop):
        PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
            container_id="c",
            container_name="cn",
        )
        resp = self.client.post(self._stop_url(), {"question_id": self.question.pk}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        mock_stop.assert_called_once()

    # ── Test: Stop idempotent ────────────────────────────────────────────────
    def test_stop_idempotent_when_no_active_preview(self):
        resp = self.client.post(self._stop_url(), {"question_id": self.question.pk}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data["status"], "stopped")

    # ── Test: IDOR — student A cannot access student B's preview ─────────────
    def test_idor_student_cannot_see_other_students_preview(self):
        PreviewSession.objects.create(
            enrollment=self.enrollment,       # Belongs to student 1
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
            container_id="c",
            container_name="cn",
        )
        self.client.force_authenticate(user=self.student2)
        resp = self.client.get(self._status_url(), {"question_id": self.question.pk})
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_idor_student_cannot_ping_other_students_preview(self):
        PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
            container_id="c",
            container_name="cn",
        )
        self.client.force_authenticate(user=self.student2)
        resp = self.client.post(self._ping_url(), {"question_id": self.question.pk}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_idor_student_cannot_stop_other_students_preview(self):
        PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
            container_id="c",
            container_name="cn",
        )
        self.client.force_authenticate(user=self.student2)
        resp = self.client.post(self._stop_url(), {"question_id": self.question.pk}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        # Verify student1's preview was NOT stopped
        still_running = PreviewSession.objects.filter(
            enrollment=self.enrollment,
            status=PreviewSession.Status.RUNNING,
        ).exists()
        self.assertTrue(still_running)

    # ── Test: Admin cannot call student-only endpoints ────────────────────────
    def test_admin_cannot_call_start_preview(self):
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(self._start_url(), {
            "question_id": self.question.pk,
            "files": VALID_FILES,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    # ── Test: Scaffold — protected file modification rejected ────────────────
    @patch("execution.preview_container.start_preview_container")
    def test_start_preview_protected_file_modified_rejected(self, mock_start):
        tampered_files = {
            "manage.py": "# TAMPERED manage.py — this should be rejected",
            "app/models.py": "from django.db import models\n",
        }
        resp = self.client.post(self._start_url(), {
            "question_id": self.question.pk,
            "files": tampered_files,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Protected", resp.data.get("error", ""))
        mock_start.assert_not_called()

    # ── Test: Cleanup task — wall-clock expired ──────────────────────────────
    @patch("execution.preview_container.stop_preview_container")
    def test_cleanup_expires_wall_clock_sessions(self, mock_stop):
        PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() - datetime.timedelta(minutes=5),
            container_id="c_expired",
            container_name="cn_expired",
        )
        from execution.preview_tasks import cleanup_expired_previews
        result = cleanup_expired_previews()
        self.assertGreaterEqual(result["wall_clock_expired"], 1)
        mock_stop.assert_called()

    # ── Test: Cleanup task — heartbeat-idle ───────────────────────────────────
    @patch("execution.preview_container.stop_preview_container")
    @override_settings(PREVIEW_HEARTBEAT_TIMEOUT_SECONDS=30)
    def test_cleanup_expires_idle_sessions(self, mock_stop):
        idle_preview = PreviewSession.objects.create(
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
            container_id="c_idle",
            container_name="cn_idle",
        )
        PreviewSession.objects.filter(pk=idle_preview.pk).update(
            last_activity_at=timezone.now() - datetime.timedelta(seconds=60)
        )
        from execution.preview_tasks import cleanup_expired_previews
        result = cleanup_expired_previews()
        self.assertGreaterEqual(result["idle_expired"], 1)
        mock_stop.assert_called()

    # ── Test: Missing query params ───────────────────────────────────────────
    def test_status_missing_question_id(self):
        resp = self.client.get(self._status_url())
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_ping_missing_question_id(self):
        resp = self.client.post(self._ping_url(), {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_stop_missing_question_id(self):
        resp = self.client.post(self._stop_url(), {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    # ── Test: Unauthenticated requests rejected ──────────────────────────────
    def test_unauthenticated_requests_rejected(self):
        anon = APIClient()
        for method, url, data in [
            ("post", self._start_url(), {"question_id": 1, "files": {}}),
            ("get",  self._status_url(), None),
            ("post", self._ping_url(), {"question_id": 1}),
            ("post", self._stop_url(), {"question_id": 1}),
        ]:
            if method == "get":
                resp = anon.get(url, {"question_id": 1})
            else:
                resp = anon.post(url, data, format="json")
            self.assertEqual(
                resp.status_code, status.HTTP_401_UNAUTHORIZED,
                f"Expected 401 for {method.upper()} {url}, got {resp.status_code}"
            )
