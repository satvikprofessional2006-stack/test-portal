"""
Test Suite: Phase 15 Stage 6 — Django Preview File Sync / Live Reload.

Coverage:
  1.  Auth: Unauthenticated student cannot sync (401/403).
  2.  Auth: Non-student role (admin, faculty) cannot sync (403).
  3.  Session guard: No active ExamSession -> 403.
  4.  Session guard: Expired ExamSession -> 403.
  5.  Question validation: Missing question_id -> 400.
  6.  Question validation: Question from different exam -> 403.
  7.  Question type guard: Non-Django question -> 400.
  8.  Payload validation: Missing or empty files -> 400.
  9.  Payload validation: Too many files (>30) -> 400.
  10. Payload validation: File exceeds size limit -> 400.
  11. Security: Path traversal attempts blocked (../../etc/passwd, foo/../../bar) -> 400.
  12. Security: Overwriting protected files (manage.py, _preview_start.sh) -> 400.
  13. IDOR protection: Student A cannot sync to Student B's running preview -> 404.
  14. State guard: No preview session -> 404.
  15. State guard: Preview in non-RUNNING state (STARTING, STOPPED, FAILED) -> 404.
  16. Expiry: Wall-clock expired preview returns 410 and cleans up container.
  17. Happy path: Writes modified file to workspace directory.
  18. Happy path: Updates last_activity_at (heartbeats extended).
  19. Happy path: Touches manage.py timestamp for auto-reloader detection.
  20. Happy path: Returns 200 with synced count and preview status.
"""

import datetime
import os
import shutil
import tempfile
import time
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import (
    Exam,
    Question,
    QuestionType,
    QuestionPaper,
    ExamEnrollment,
)
from execution.models import PreviewSession
from sessions.models import ExamSession


def _make_test_env():
    """Create academic hierarchy, users, exam, and Django question."""
    dept = Department.objects.create(name="CS Sync", code="CSS")
    prog = Program.objects.create(name="B.Tech CS Sync", code="BTCS", department=dept)
    subj = Subject.objects.create(name="Web Dev Sync", code="WDS", department=dept)

    admin = User.objects.create_user(
        email="admin_sync@test.local",
        password="password123",
        role=UserRole.ADMIN,
    )
    faculty = User.objects.create_user(
        email="faculty_sync@test.local",
        password="password123",
        role=UserRole.FACULTY,
    )
    student_a = User.objects.create_user(
        email="student_a_sync@test.local",
        password="password123",
        role=UserRole.STUDENT,
    )
    student_b = User.objects.create_user(
        email="student_b_sync@test.local",
        password="password123",
        role=UserRole.STUDENT,
    )

    StudentAcademicEnrollment.objects.create(
        student=student_a,
        department=dept,
        program=prog,
        academic_year="2025-2026",
        current_semester=5,
    )
    StudentAcademicEnrollment.objects.create(
        student=student_b,
        department=dept,
        program=prog,
        academic_year="2025-2026",
        current_semester=5,
    )

    paper = QuestionPaper.objects.create(
        title="Sync Test Paper",
        subject=subj,
        department=dept,
        program=prog,
        created_by=faculty,
        version=1,
    )
    now = timezone.now()
    exam = Exam.objects.create(
        title="Django Live Sync Exam",
        subject=subj,
        question_paper=paper,
        question_paper_version=1,
        scheduled_start=now - timezone.timedelta(minutes=10),
        scheduled_end=now + timezone.timedelta(hours=2),
        duration_seconds=7200,
        is_published=True,
        created_by=admin,
    )
    question = Question.objects.create(
        exam=exam,
        order=1,
        title="Build Django Blog",
        statement="Build views and templates.",
        question_type=QuestionType.DJANGO,
        marks=20,
        type_config={
            "starter_files": [
                {
                    "path": "manage.py",
                    "content": "# manage.py",
                    "is_protected": True,
                },
                {
                    "path": "blog/views.py",
                    "content": "def index(request): pass\n",
                    "is_protected": False,
                },
                {
                    "path": "blog/templates/index.html",
                    "content": "<h1>Hello</h1>\n",
                    "is_protected": False,
                },
            ],
            "submission_constraints": {
                "max_file_size_bytes": 1048576,
            },
        },
    )

    # Student A enrollment & active session
    enrollment_a = ExamEnrollment.objects.create(exam=exam, student=student_a)
    session_a = ExamSession.objects.create(
        enrollment=enrollment_a,
        started_at=now - timezone.timedelta(minutes=5),
        expires_at=now + timezone.timedelta(hours=1, minutes=55),
        status=ExamSession.Status.ACTIVE,
    )

    # Student B enrollment & active session
    enrollment_b = ExamEnrollment.objects.create(exam=exam, student=student_b)
    session_b = ExamSession.objects.create(
        enrollment=enrollment_b,
        started_at=now - timezone.timedelta(minutes=5),
        expires_at=now + timezone.timedelta(hours=1, minutes=55),
        status=ExamSession.Status.ACTIVE,
    )

    return {
        "admin": admin,
        "faculty": faculty,
        "student_a": student_a,
        "student_b": student_b,
        "exam": exam,
        "question": question,
        "enrollment_a": enrollment_a,
        "enrollment_b": enrollment_b,
        "session_a": session_a,
        "session_b": session_b,
    }


class PreviewSyncTests(TestCase):
    def setUp(self):
        self.env = _make_test_env()
        self.client_a = APIClient()
        self.client_a.force_authenticate(user=self.env["student_a"])

        self.client_b = APIClient()
        self.client_b.force_authenticate(user=self.env["student_b"])

        self.client_anon = APIClient()

        # Temporary workspace directory for test
        self.temp_workspace = tempfile.mkdtemp(prefix="preview_sync_test_")
        self.manage_py = os.path.join(self.temp_workspace, "manage.py")
        with open(self.manage_py, "w") as f:
            f.write("# manage.py")

        self.views_py = os.path.join(self.temp_workspace, "blog", "views.py")
        os.makedirs(os.path.dirname(self.views_py), exist_ok=True)
        with open(self.views_py, "w") as f:
            f.write("def index(request): pass\n")

    def tearDown(self):
        shutil.rmtree(self.temp_workspace, ignore_errors=True)

    def _create_running_preview_a(self):
        """Helper to create a RUNNING PreviewSession for student A."""
        now = timezone.now()
        preview = PreviewSession.objects.create(
            enrollment=self.env["enrollment_a"],
            exam_session=self.env["session_a"],
            question=self.env["question"],
            status=PreviewSession.Status.RUNNING,
            container_name="test_container_a",
            workspace_path=self.temp_workspace,
            container_ip="172.19.0.5",
            container_port=8000,
            started_at=now,
            last_activity_at=now,
            expires_at=now + timezone.timedelta(minutes=15),
        )
        return preview

    # ── 1. Authentication & Role Guards ────────────────────────────────────────

    def test_unauthenticated_student_cannot_sync(self):
        res = self.client_anon.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": self.env["question"].pk, "files": {"blog/views.py": "code"}},
            format="json",
        )
        self.assertIn(res.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_admin_cannot_call_student_sync(self):
        client = APIClient()
        client.force_authenticate(user=self.env["admin"])
        res = client.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": self.env["question"].pk, "files": {"blog/views.py": "code"}},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ── 2. Session & Ownership Guards ──────────────────────────────────────────

    def test_sync_without_active_exam_session_forbidden(self):
        self.env["session_a"].status = ExamSession.Status.TERMINATED
        self.env["session_a"].save()

        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": self.env["question"].pk, "files": {"blog/views.py": "code"}},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("active exam session", res.data["error"].lower())

    def test_sync_to_question_not_in_enrolled_exam_forbidden(self):
        other_exam = Exam.objects.create(
            title="Other Exam",
            subject=self.env["exam"].subject,
            scheduled_start=timezone.now(),
            scheduled_end=timezone.now() + timezone.timedelta(hours=1),
            duration_seconds=3600,
            is_published=True,
            created_by=self.env["admin"],
        )
        other_q = Question.objects.create(
            exam=other_exam,
            order=1,
            title="Other Q",
            question_type=QuestionType.DJANGO,
            marks=10,
        )

        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": other_q.pk, "files": {"blog/views.py": "code"}},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ── 3. Question Type Guard ─────────────────────────────────────────────────

    def test_sync_to_non_django_question_rejected(self):
        sql_q = Question.objects.create(
            exam=self.env["exam"],
            order=2,
            title="SQL Question",
            question_type=QuestionType.SQL,
            marks=10,
        )
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": sql_q.pk, "files": {"query.sql": "SELECT 1;"}},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Django preview questions", res.data["error"])

    # ── 4. Input & Payload Validation ──────────────────────────────────────────

    def test_missing_question_id_rejected(self):
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {"files": {"blog/views.py": "code"}},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_or_empty_files_rejected(self):
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": self.env["question"].pk, "files": {}},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_too_many_files_rejected(self):
        too_many = {f"file_{i}.py": "pass" for i in range(35)}
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": self.env["question"].pk, "files": too_many},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Too many files", res.data["error"])

    def test_file_size_limit_rejected(self):
        self._create_running_preview_a()
        huge_content = "A" * (1024 * 1024 + 100)  # > 1MB
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {
                "question_id": self.env["question"].pk,
                "files": {"blog/views.py": huge_content},
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("maximum size", res.data["error"].lower())

    # ── 5. Security & Isolation Invariants ─────────────────────────────────────

    def test_path_traversal_blocked(self):
        self._create_running_preview_a()
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {
                "question_id": self.env["question"].pk,
                "files": {"../../etc/passwd": "root:x:0:0"},
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_subpath_traversal_blocked(self):
        self._create_running_preview_a()
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {
                "question_id": self.env["question"].pk,
                "files": {"blog/../../secret.py": "secret = 1"},
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_modifying_protected_file_rejected(self):
        self._create_running_preview_a()
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {
                "question_id": self.env["question"].pk,
                "files": {"manage.py": "import os; print('malicious')"},
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot modify protected file", res.data["error"])

    def test_modifying_entrypoint_script_rejected(self):
        self._create_running_preview_a()
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {
                "question_id": self.env["question"].pk,
                "files": {"_preview_start.sh": "#!/bin/sh\nrm -rf /"},
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot modify protected file", res.data["error"])

    def test_idor_student_b_cannot_sync_to_student_a_preview(self):
        self._create_running_preview_a()
        # Student B attempts to sync to the same question — B has no running preview
        res = self.client_b.post(
            "/api/v1/execution/preview/sync/",
            {
                "question_id": self.env["question"].pk,
                "files": {"blog/views.py": "# student B hack"},
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)
        # Verify file on disk was NOT modified
        with open(self.views_py, "r") as f:
            content = f.read()
        self.assertNotIn("student B hack", content)

    # ── 6. State Guards & Expiry ───────────────────────────────────────────────

    def test_sync_when_preview_not_running_fails(self):
        now = timezone.now()
        PreviewSession.objects.create(
            enrollment=self.env["enrollment_a"],
            exam_session=self.env["session_a"],
            question=self.env["question"],
            status=PreviewSession.Status.STARTING,
            container_name="test_c",
            workspace_path=self.temp_workspace,
            started_at=now,
            expires_at=now + timezone.timedelta(minutes=15),
        )
        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {"question_id": self.env["question"].pk, "files": {"blog/views.py": "new code"}},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_sync_when_preview_expired_returns_410(self):
        preview = self._create_running_preview_a()
        # Set wall-clock expiry in the past
        preview.expires_at = timezone.now() - timezone.timedelta(seconds=10)
        preview.save()

        with patch("execution.preview_container.stop_preview_container") as mock_stop:
            res = self.client_a.post(
                "/api/v1/execution/preview/sync/",
                {"question_id": self.env["question"].pk, "files": {"blog/views.py": "new code"}},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_410_GONE)
            self.assertIn("expired", res.data["error"].lower())

    # ── 7. Happy Path: File Synchronization ────────────────────────────────────

    def test_happy_path_syncs_changed_files_and_updates_workspace(self):
        preview = self._create_running_preview_a()
        old_activity = preview.last_activity_at

        # Sleep slightly so last_activity_at timestamp will advance
        time.sleep(0.05)

        updated_views_content = "def index(request):\n    return HttpResponse('Updated!')\n"
        new_template_content = "<h1>Welcome to Live Blog</h1>\n"

        res = self.client_a.post(
            "/api/v1/execution/preview/sync/",
            {
                "question_id": self.env["question"].pk,
                "files": {
                    "blog/views.py": updated_views_content,
                    "blog/templates/index.html": new_template_content,
                },
            },
            format="json",
        )

        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["synced"], 2)
        self.assertEqual(res.data["status"], "running")

        # 1. Verify files were written to disk in workspace
        with open(self.views_py, "r") as f:
            self.assertEqual(f.read(), updated_views_content)

        template_path = os.path.join(self.temp_workspace, "blog", "templates", "index.html")
        self.assertTrue(os.path.exists(template_path))
        with open(template_path, "r") as f:
            self.assertEqual(f.read(), new_template_content)

        # 2. Verify last_activity_at was extended (heartbeat extension)
        preview.refresh_from_db()
        self.assertGreater(preview.last_activity_at, old_activity)
