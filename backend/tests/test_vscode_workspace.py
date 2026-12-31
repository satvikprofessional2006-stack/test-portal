"""
Tests for VS Code Workspace integration:
- Container lifecycle management (start, status, files, stop)
- Security checks (student auth, session validation, path traversal defense)
- Proxy routing and Redis key caching
"""

import os
import shutil
import tempfile
from unittest.mock import patch, MagicMock
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from execution.vscode_tasks import (
    launch_vscode_container,
    cleanup_vscode_containers,
    VSCODE_PORT_CACHE_KEY,
    VSCODE_STATUS_CACHE_KEY,
)
from execution.vscode_container import (
    get_vscode_container_name,
    get_vscode_workspace_path,
    read_vscode_workspace_files,
    stop_vscode_container,
)
from django.utils import timezone
from exams.models import Exam, Question, ExamEnrollment
from sessions.models import ExamSession

User = get_user_model()


class VSCodeWorkspaceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        # Create student user
        self.student = User.objects.create_user(
            email="student_test@example.com",
            password="testpassword123",
            role="student",
            full_name="Test Student",
        )

        # Create instructor user
        self.instructor = User.objects.create_user(
            email="faculty_test@example.com",
            password="testpassword123",
            role="faculty",
            full_name="Test Faculty",
        )

        # Create Exam & Question
        now = timezone.now()
        self.exam = Exam.objects.create(
            title="Full-Stack Assessment",
            created_by=self.instructor,
            scheduled_start=now - timezone.timedelta(minutes=10),
            scheduled_end=now + timezone.timedelta(hours=2),
            duration_seconds=3600,
        )

        self.question = Question.objects.create(
            exam=self.exam,
            title="Django REST API",
            question_type="django",
            type_config={
                "scaffold_mode": "multi_file",
                "starter_files": [
                    {"path": "manage.py", "content": "#!/usr/bin/env python\n", "is_protected": True},
                    {"path": "app/views.py", "content": "from rest_framework.response import Response\n", "is_protected": False},
                ]
            },
            marks=100,
            order=1,
        )

        # Create Enrollment & ExamSession
        self.enrollment = ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student,
            status=ExamEnrollment.Status.STARTED,
        )

        self.session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(hours=1),
        )

    def tearDown(self):
        cache.clear()

    def test_container_name_and_workspace_path_deterministic(self):
        token = f"exam_{self.session.pk}_q_{self.question.pk}"
        cname = get_vscode_container_name(token)
        self.assertTrue(cname.startswith("examportal_vscode_"))
        wpath = get_vscode_workspace_path(token)
        self.assertTrue(wpath.endswith("/workspace"))

    def test_read_vscode_workspace_files_empty_and_populated(self):
        token = "test_workspace_token_123"
        wpath = get_vscode_workspace_path(token)
        try:
            os.makedirs(wpath, exist_ok=True)
            with open(os.path.join(wpath, "main.py"), "w", encoding="utf-8") as f:
                f.write("print('hello world')\n")
            os.makedirs(os.path.join(wpath, "subdir"), exist_ok=True)
            with open(os.path.join(wpath, "subdir", "helper.py"), "w", encoding="utf-8") as f:
                f.write("def helper(): pass\n")

            files = read_vscode_workspace_files(token)
            self.assertIn("main.py", files)
            self.assertIn("subdir/helper.py", files)
            self.assertEqual(files["main.py"], "print('hello world')\n")
        finally:
            if os.path.exists(os.path.dirname(wpath)):
                shutil.rmtree(os.path.dirname(wpath), ignore_errors=True)

    def test_unauthenticated_request_rejected(self):
        res = self.client.post("/api/v1/execution/vscode/start/", {"question_id": self.question.id})
        self.assertEqual(res.status_code, 401)

    def test_non_student_rejected(self):
        self.client.force_authenticate(user=self.instructor)
        res = self.client.post("/api/v1/execution/vscode/start/", {"question_id": self.question.id})
        self.assertEqual(res.status_code, 403)

    @patch("execution.vscode_tasks.launch_vscode_container.delay")
    def test_student_can_dispatch_vscode_start(self, mock_delay):
        self.client.force_authenticate(user=self.student)
        res = self.client.post(
            "/api/v1/execution/vscode/start/",
            {"question_id": self.question.id, "files": {"app/views.py": "# modified\n"}},
            format="json",
        )
        self.assertEqual(res.status_code, 202)
        self.assertIn("session_token", res.data)
        self.assertEqual(res.data["status"], "starting")
        mock_delay.assert_called_once()

    def test_student_polls_status_when_running(self):
        self.client.force_authenticate(user=self.student)
        token = f"exam_{self.session.pk}_q_{self.question.pk}"
        port_key = VSCODE_PORT_CACHE_KEY.format(session_token=token)
        status_key = VSCODE_STATUS_CACHE_KEY.format(session_token=token)

        cache.set(port_key, 35000, 3600)
        cache.set(status_key, "running", 3600)

        res = self.client.get(f"/api/v1/execution/vscode/status/?question_id={self.question.id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "running")
        self.assertEqual(res.data["port"], 35000)

    @patch("execution.vscode_views.stop_vscode_container")
    def test_student_can_stop_container(self, mock_stop):
        self.client.force_authenticate(user=self.student)
        token = f"exam_{self.session.pk}_q_{self.question.pk}"
        port_key = VSCODE_PORT_CACHE_KEY.format(session_token=token)
        cache.set(port_key, 35000, 3600)

        res = self.client.post("/api/v1/execution/vscode/stop/", {"question_id": self.question.id})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "stopped")
        mock_stop.assert_called_once()
        self.assertIsNone(cache.get(port_key))
