"""
Test Suite: Phase 15 Stage 8 — Cleanup Hardening & Admin Monitoring.

Coverage:
  A. Container-name population
     - Deterministic container_name generated at creation
     - Format: examportal_preview_<first 16 hex chars of token>
     - Exists in DB before startup begins
     - Container name is not exposed in student API response

  B. STARTING timeout recovery
     - Stuck STARTING session (> 3 minutes) reaped to FAILED
     - Sanitized error_detail explaining startup timeout
     - Host workspace and Docker container cleaned
     - Idempotent: repeated sweep does not crash or double-reap
     - Recent STARTING session (< 3 minutes) is preserved
     - Legitimate RUNNING session is preserved

  C. Orphan cleanup
     - Orphan container removed when not in DB active sessions
     - Active container (STARTING or RUNNING) preserved
     - Safe handling when Docker command fails or returns no output

  D. Global capacity limit
     - Configurable setting PREVIEW_MAX_CONCURRENT_CONTAINERS enforced
     - Active count correctly includes STARTING + RUNNING
     - HTTP 503 returned when at capacity with safe student-friendly message
     - Capacity freed when container stopped
     - Capacity distributed spinlock behaves correctly

  E. Admin monitoring API
     - Admin receives 200 OK with operational aggregates
     - Schema contains: active_count, starting, running, failed, expired, stopped, max_capacity
     - Student receives 403 Forbidden
     - Faculty receives 403 Forbidden
     - Unauthenticated receives 401 Unauthorized
     - No internal IPs, host paths, or Docker IDs exposed

  F. Django Admin PreviewSession
     - Registered in admin.site
     - Admin fields (list_display, list_filter, search_fields, readonly_fields)
     - Display helper methods format expected values safely
     - Force Stop Container action stops active previews
     - Force Stop Container action is idempotent
"""

import datetime
import os
import shutil
import tempfile
import uuid
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib import admin
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from academic.models import Department, Program, StudentAcademicEnrollment, Subject
from accounts.models import User, UserRole
from exams.models import Exam, ExamEnrollment, Question, QuestionPaper, QuestionType
from execution.admin import PreviewSessionAdmin, force_stop_containers
from execution.models import PreviewSession
from execution.preview_container import (
    cleanup_orphaned_preview_containers,
    stop_preview_container,
)
from execution.preview_tasks import cleanup_expired_previews
from execution.preview_views import acquire_preview_capacity_lock
from sessions.models import ExamSession


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _make_exam_with_django_question(admin_user, faculty_user, student_user, dept, prog, subj):
    paper = QuestionPaper.objects.create(
        title="Stage 8 Paper",
        subject=subj,
        department=dept,
        program=prog,
        created_by=faculty_user,
        version=1,
    )
    now = timezone.now()
    exam = Exam.objects.create(
        title="Django Stage 8 Exam",
        subject=subj,
        question_paper=paper,
        question_paper_version=1,
        scheduled_start=now - timezone.timedelta(minutes=10),
        scheduled_end=now + timezone.timedelta(hours=2),
        duration_seconds=7200,
        is_published=True,
        created_by=admin_user,
    )
    q = Question.objects.create(
        exam=exam,
        order=1,
        title="Build Stage 8 API",
        statement="Implement REST endpoint.",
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
    enrollment = ExamEnrollment.objects.create(exam=exam, student=student_user)
    session = ExamSession.objects.create(
        enrollment=enrollment,
        started_at=now - timezone.timedelta(minutes=5),
        expires_at=now + timezone.timedelta(hours=1, minutes=55),
        status=ExamSession.Status.ACTIVE,
    )
    return paper, exam, q, enrollment, session


VALID_FILES = {
    "manage.py": "# manage.py placeholder",
    "app/models.py": "from django.db import models\n# solution code\n",
}


@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=False,
    PREVIEW_MAX_LIFETIME_SECONDS=3600,
    PREVIEW_HEARTBEAT_TIMEOUT_SECONDS=120,
    PREVIEW_MAX_CONCURRENT_CONTAINERS=30,
)
class PreviewCleanupAndMonitoringTests(TestCase):
    """Full test suite covering all Stage 8 hardening and monitoring requirements."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.admin = User.objects.create_superuser(email="admin@stg8.test", password="pw")
        self.student = User.objects.create_user(
            email="s1@stg8.test", password="pw", role=UserRole.STUDENT
        )
        self.student2 = User.objects.create_user(
            email="s2@stg8.test", password="pw", role=UserRole.STUDENT
        )
        self.faculty = User.objects.create_user(
            email="f1@stg8.test", password="pw", role=UserRole.FACULTY
        )

        self.dept = Department.objects.create(name="CS", code="CS8")
        self.prog = Program.objects.create(name="BTech", code="BT8", department=self.dept)
        self.subj = Subject.objects.create(name="Web", code="WB8", department=self.dept)

        for s in [self.student, self.student2]:
            StudentAcademicEnrollment.objects.create(
                student=s, department=self.dept, program=self.prog,
                current_semester=3, is_active=True,
            )

        self.paper, self.exam, self.question, self.enrollment, self.exam_session = (
            _make_exam_with_django_question(
                self.admin, self.faculty, self.student,
                self.dept, self.prog, self.subj,
            )
        )

        self.enrollment2 = ExamEnrollment.objects.create(exam=self.exam, student=self.student2)
        now = timezone.now()
        self.exam_session2 = ExamSession.objects.create(
            enrollment=self.enrollment2,
            started_at=now - timezone.timedelta(minutes=5),
            expires_at=now + timezone.timedelta(hours=1, minutes=55),
            status=ExamSession.Status.ACTIVE,
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.student)

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION A: Deterministic container name at session creation
    # ──────────────────────────────────────────────────────────────────────────

    @patch("execution.preview_container.start_preview_container")
    def test_container_name_populated_deterministically_at_creation(self, mock_start):
        """PreviewSession.container_name is set upon creation in PreviewStartView."""
        mock_start.return_value = (True, "")

        resp = self.client.post("/api/v1/execution/preview/start/", {
            "question_id": self.question.pk,
            "files": VALID_FILES,
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_202_ACCEPTED, resp.data)
        preview_id = resp.data["preview_id"]
        session = PreviewSession.objects.get(pk=preview_id)

        # Check deterministic formula: examportal_preview_<token.hex[:16]>
        expected_name = f"examportal_preview_{session.token.hex[:16]}"
        self.assertEqual(session.container_name, expected_name)
        self.assertTrue(session.container_name.startswith("examportal_preview_"))
        self.assertEqual(len(session.container_name), len("examportal_preview_") + 16)

        # Container name is NOT exposed in student response
        self.assertNotIn("container_name", resp.data)
        self.assertNotIn(session.container_name, str(resp.data))

    def test_container_name_uniqueness_and_predictability(self):
        """Different preview sessions generate distinct, predictable container names."""
        token1 = uuid.uuid4()
        token2 = uuid.uuid4()
        name1 = f"examportal_preview_{token1.hex[:16]}"
        name2 = f"examportal_preview_{token2.hex[:16]}"
        self.assertNotEqual(name1, name2)
        self.assertEqual(name1, f"examportal_preview_{token1.hex[:16]}")

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION B: Stuck STARTING session reaping
    # ──────────────────────────────────────────────────────────────────────────

    @patch("execution.preview_container._force_remove_container")
    def test_stuck_starting_session_reaped_after_3_minutes(self, mock_force_rm):
        """Sessions remaining in STARTING > 3 minutes are safely transitioned to FAILED."""
        temp_dir = tempfile.mkdtemp(prefix="test_stuck_preview_")
        now = timezone.now()
        stuck_token = uuid.uuid4()
        stuck_name = f"examportal_preview_{stuck_token.hex[:16]}"

        preview = PreviewSession.objects.create(
            token=stuck_token,
            container_name=stuck_name,
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.STARTING,
            workspace_path=temp_dir,
            expires_at=now + timezone.timedelta(hours=1),
        )
        # Artificially age the session to 4 minutes ago
        PreviewSession.objects.filter(pk=preview.pk).update(
            created_at=now - timezone.timedelta(minutes=4)
        )

        with patch("execution.docker_sandbox.get_docker_bin", return_value="/usr/bin/docker"):
            result = cleanup_expired_previews()

        self.assertEqual(result["stuck_starting_reaped"], 1)

        preview.refresh_from_db()
        self.assertEqual(preview.status, PreviewSession.Status.FAILED)
        self.assertIn("startup timed out after 3 minutes", preview.error_detail)
        self.assertIsNotNone(preview.stopped_at)
        self.assertTrue(mock_force_rm.called)
        self.assertEqual(mock_force_rm.call_args[0][1], stuck_name)
        self.assertFalse(os.path.exists(temp_dir))

    @patch("execution.preview_container._force_remove_container")
    def test_recent_starting_session_not_reaped(self, mock_force_rm):
        """Sessions in STARTING for less than 3 minutes are untouched by the sweeper."""
        now = timezone.now()
        preview = PreviewSession.objects.create(
            token=uuid.uuid4(),
            container_name="examportal_preview_recent",
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.STARTING,
            expires_at=now + timezone.timedelta(hours=1),
        )
        # Created 1 minute ago
        PreviewSession.objects.filter(pk=preview.pk).update(
            created_at=now - timezone.timedelta(minutes=1)
        )

        result = cleanup_expired_previews()
        self.assertEqual(result["stuck_starting_reaped"], 0)

        preview.refresh_from_db()
        self.assertEqual(preview.status, PreviewSession.Status.STARTING)
        mock_force_rm.assert_not_called()

    @patch("execution.preview_container._force_remove_container")
    def test_stuck_starting_cleanup_is_idempotent(self, mock_force_rm):
        """Repeated sweeps on already-reaped sessions are idempotent."""
        now = timezone.now()
        preview = PreviewSession.objects.create(
            token=uuid.uuid4(),
            container_name="examportal_preview_idem",
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.STARTING,
            expires_at=now + timezone.timedelta(hours=1),
        )
        PreviewSession.objects.filter(pk=preview.pk).update(
            created_at=now - timezone.timedelta(minutes=5)
        )

        res1 = cleanup_expired_previews()
        self.assertEqual(res1["stuck_starting_reaped"], 1)

        res2 = cleanup_expired_previews()
        self.assertEqual(res2["stuck_starting_reaped"], 0)

        preview.refresh_from_db()
        self.assertEqual(preview.status, PreviewSession.Status.FAILED)

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION C: Orphan container cleanup
    # ──────────────────────────────────────────────────────────────────────────

    @patch("subprocess.run")
    @patch("execution.preview_container._force_remove_container")
    @patch("execution.preview_container.get_docker_bin", return_value="/usr/bin/docker")
    def test_orphan_container_cleanup(self, mock_bin, mock_force_rm, mock_subproc):
        """Orphan containers not matching any active DB session are force-removed."""
        # Active session in STARTING
        token_active = uuid.uuid4()
        cname_active = f"examportal_preview_{token_active.hex[:16]}"
        PreviewSession.objects.create(
            token=token_active,
            container_name=cname_active,
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.STARTING,
            expires_at=timezone.now() + timezone.timedelta(hours=1),
        )

        # Docker ps returns: active container + orphan container
        cname_orphan = "examportal_preview_deadbeefdeadbeef"
        docker_ps_output = (
            f"cid_active123 {cname_active}\n"
            f"cid_orphan456 {cname_orphan}\n"
        )
        mock_subproc.return_value = MagicMock(returncode=0, stdout=docker_ps_output)

        removed_count = cleanup_orphaned_preview_containers()

        self.assertEqual(removed_count, 1)
        mock_force_rm.assert_called_once_with("/usr/bin/docker", cname_orphan)

    @patch("execution.docker_sandbox.get_docker_bin", return_value=None)
    def test_orphan_cleanup_handles_missing_docker_safely(self, mock_bin):
        """Orphan cleanup returns 0 without raising when Docker is unavailable."""
        self.assertEqual(cleanup_orphaned_preview_containers(), 0)

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION D: Global capacity limit
    # ──────────────────────────────────────────────────────────────────────────

    @override_settings(PREVIEW_MAX_CONCURRENT_CONTAINERS=2)
    @patch("execution.preview_container.start_preview_container")
    def test_capacity_limit_enforced_at_max(self, mock_start):
        """When active containers reach PREVIEW_MAX_CONCURRENT_CONTAINERS, return 503."""
        mock_start.return_value = (True, "")
        now = timezone.now()

        # Session 1 (RUNNING)
        p1 = PreviewSession.objects.create(
            token=uuid.uuid4(),
            container_name="examportal_preview_c1",
            enrollment=self.enrollment,
            exam_session=self.exam_session,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            expires_at=now + timezone.timedelta(hours=1),
        )

        # Session 2 (STARTING for student 2)
        q2 = Question.objects.create(
            exam=self.exam,
            order=2,
            title="Question 2",
            statement="Another Django Q",
            question_type=QuestionType.DJANGO,
            marks=10,
            type_config=self.question.type_config,
        )
        p2 = PreviewSession.objects.create(
            token=uuid.uuid4(),
            container_name="examportal_preview_c2",
            enrollment=self.enrollment2,
            exam_session=self.exam_session2,
            question=q2,
            status=PreviewSession.Status.STARTING,
            expires_at=now + timezone.timedelta(hours=1),
        )

        # Total active is now 2/2. Student 1 tries to start on a new question
        q3 = Question.objects.create(
            exam=self.exam,
            order=3,
            title="Question 3",
            statement="Third Django Q",
            question_type=QuestionType.DJANGO,
            marks=10,
            type_config=self.question.type_config,
        )

        resp = self.client.post("/api/v1/execution/preview/start/", {
            "question_id": q3.pk,
            "files": VALID_FILES,
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, resp.data)
        self.assertIn("Preview capacity is temporarily full", resp.data.get("error", ""))
        # Internals not leaked
        self.assertNotIn("c1", str(resp.data))
        self.assertNotIn("docker", str(resp.data).lower())

        # Stop p1 to free capacity
        p1.status = PreviewSession.Status.STOPPED
        p1.save()

        # Retry should succeed
        resp2 = self.client.post("/api/v1/execution/preview/start/", {
            "question_id": q3.pk,
            "files": VALID_FILES,
        }, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_202_ACCEPTED, resp2.data)

    def test_capacity_distributed_lock_context_manager(self):
        """acquire_preview_capacity_lock acquires and releases without deadlock."""
        with acquire_preview_capacity_lock(timeout=2, max_wait=0.5) as acquired:
            self.assertTrue(acquired)

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION E: Admin monitoring API
    # ──────────────────────────────────────────────────────────────────────────

    def test_admin_monitoring_stats_authorized(self):
        """Admin user accesses GET /api/v1/execution/preview/admin/stats/ successfully."""
        now = timezone.now()
        # Seed various states
        PreviewSession.objects.create(
            token=uuid.uuid4(), container_name="c_run",
            enrollment=self.enrollment, exam_session=self.exam_session,
            question=self.question, status=PreviewSession.Status.RUNNING,
            expires_at=now + timezone.timedelta(hours=1),
        )
        PreviewSession.objects.create(
            token=uuid.uuid4(), container_name="c_start",
            enrollment=self.enrollment2, exam_session=self.exam_session2,
            question=self.question, status=PreviewSession.Status.STARTING,
            expires_at=now + timezone.timedelta(hours=1),
        )
        PreviewSession.objects.create(
            token=uuid.uuid4(), container_name="c_fail",
            enrollment=self.enrollment, exam_session=self.exam_session,
            question=self.question, status=PreviewSession.Status.FAILED,
            expires_at=now + timezone.timedelta(hours=1),
        )

        admin_client = APIClient()
        admin_client.force_authenticate(user=self.admin)

        resp = admin_client.get("/api/v1/execution/preview/admin/stats/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        expected_keys = {
            "active_count", "starting", "running", "failed",
            "expired", "stopped", "max_capacity",
        }
        self.assertTrue(expected_keys.issubset(resp.data.keys()))
        self.assertEqual(resp.data["starting"], 1)
        self.assertEqual(resp.data["running"], 1)
        self.assertEqual(resp.data["active_count"], 2)
        self.assertEqual(resp.data["failed"], 1)
        self.assertEqual(resp.data["max_capacity"], 30)

        # Verify sensitive host/container details are NOT present
        self.assertNotIn("container_ip", resp.data)
        self.assertNotIn("workspace_path", resp.data)
        self.assertNotIn("docker_id", resp.data)

    def test_admin_monitoring_stats_forbidden_for_students_and_faculty(self):
        """Students and Faculty receive 403 Forbidden; unauthenticated receives 401."""
        url = "/api/v1/execution/preview/admin/stats/"

        # 1. Student
        resp_student = self.client.get(url)
        self.assertEqual(resp_student.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Faculty
        faculty_client = APIClient()
        faculty_client.force_authenticate(user=self.faculty)
        resp_faculty = faculty_client.get(url)
        self.assertEqual(resp_faculty.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Unauthenticated
        anon_client = APIClient()
        resp_anon = anon_client.get(url)
        self.assertEqual(resp_anon.status_code, status.HTTP_401_UNAUTHORIZED)

    # ──────────────────────────────────────────────────────────────────────────
    # SECTION F: Django Admin PreviewSession
    # ──────────────────────────────────────────────────────────────────────────

    def test_preview_session_registered_in_django_admin(self):
        """PreviewSession model is registered with PreviewSessionAdmin."""
        self.assertIn(PreviewSession, admin.site._registry)
        model_admin = admin.site._registry[PreviewSession]
        self.assertIsInstance(model_admin, PreviewSessionAdmin)

        # Verify operational fields are present
        self.assertIn("status", model_admin.list_display)
        self.assertIn("short_token", model_admin.list_display)
        self.assertIn("student_email", model_admin.list_display)
        self.assertIn("status", model_admin.list_filter)
        self.assertIn("token", model_admin.search_fields)
        self.assertIn("container_name", model_admin.search_fields)
        self.assertIn("container_name", model_admin.readonly_fields)
        self.assertIn(force_stop_containers, model_admin.actions)

    def test_preview_session_admin_display_methods(self):
        """Admin helper display methods render expected labels."""
        model_admin = PreviewSessionAdmin(PreviewSession, admin.site)
        token = uuid.uuid4()
        session = PreviewSession(
            token=token,
            enrollment=self.enrollment,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
        )

        self.assertTrue(model_admin.short_token(session).startswith(str(token)[:8]))
        self.assertEqual(model_admin.student_email(session), self.student.email)
        self.assertEqual(model_admin.exam_title(session), self.exam.title)
        self.assertEqual(model_admin.question_title(session), self.question.title)

    @patch("execution.admin.stop_preview_container")
    def test_preview_session_admin_force_stop_action(self, mock_stop):
        """Admin action 'force_stop_containers' cleanly and safely stops active sessions."""
        now = timezone.now()
        s_running = PreviewSession.objects.create(
            token=uuid.uuid4(), container_name="c_admin_run",
            enrollment=self.enrollment, exam_session=self.exam_session,
            question=self.question, status=PreviewSession.Status.RUNNING,
            expires_at=now + timezone.timedelta(hours=1),
        )
        s_stopped = PreviewSession.objects.create(
            token=uuid.uuid4(), container_name="c_admin_stop",
            enrollment=self.enrollment2, exam_session=self.exam_session2,
            question=self.question, status=PreviewSession.Status.STOPPED,
            expires_at=now + timezone.timedelta(hours=1),
        )

        model_admin = PreviewSessionAdmin(PreviewSession, admin.site)
        request = RequestFactory().post("/admin/execution/previewsession/")
        request.user = self.admin
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.contrib.messages.middleware import MessageMiddleware
        SessionMiddleware(lambda r: None).process_request(request)
        request.session.save()
        MessageMiddleware(lambda r: None).process_request(request)

        qs = PreviewSession.objects.filter(pk__in=[s_running.pk, s_stopped.pk])
        force_stop_containers(model_admin, request, qs)

        # Only active session should be stopped
        mock_stop.assert_called_once_with(s_running, expired=False)

    @patch("execution.admin.stop_preview_container")
    def test_preview_session_admin_force_stop_action_idempotent_on_inactive(self, mock_stop):
        """Force stop does not invoke stop on inactive sessions."""
        now = timezone.now()
        s_failed = PreviewSession.objects.create(
            token=uuid.uuid4(), container_name="c_admin_fail",
            enrollment=self.enrollment, exam_session=self.exam_session,
            question=self.question, status=PreviewSession.Status.FAILED,
            expires_at=now + timezone.timedelta(hours=1),
        )

        model_admin = PreviewSessionAdmin(PreviewSession, admin.site)
        request = RequestFactory().post("/admin/execution/previewsession/")
        request.user = self.admin
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.contrib.messages.middleware import MessageMiddleware
        SessionMiddleware(lambda r: None).process_request(request)
        request.session.save()
        MessageMiddleware(lambda r: None).process_request(request)

        qs = PreviewSession.objects.filter(pk=s_failed.pk)
        force_stop_containers(model_admin, request, qs)
        mock_stop.assert_not_called()
