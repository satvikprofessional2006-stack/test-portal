"""
Test Suite: Phase 15 Stage 4 — Secure Django Preview HTTP Proxy.

Covers all 21 security and functional invariants specified in the Stage 4 requirements:
  1.  Authenticated student can access own preview.
  2.  Unauthenticated request rejected (401).
  3.  Student A cannot access Student B preview (404, no leakage).
  4.  Student cannot use another exam session's token (403).
  5.  Student cannot use another question's preview token (403).
  6.  Expired preview rejected (410).
  7.  Stopped preview rejected (410).
  8.  User-supplied destination host ignored/rejected.
  9.  SSRF-style destination manipulation blocked.
  10. Path traversal blocked (400).
  11. Encoded path traversal blocked (400).
  12. Direct container IP is never exposed in response.
  13. Location redirect rewriting works.
  14. Cookie isolation works (path-scoped, domain stripped, parent secrets filtered).
  15. POST requests work where Django requires them.
  16. CSRF behavior remains secure (origin/referer translated).
  17. Static assets load correctly (CSS/JS/images).
  18. JSON/API responses load correctly.
  19. Iframe compatibility headers work (X-Frame-Options DENY -> SAMEORIGIN).
  20. Timeout is enforced.
  21. Container failure is handled safely (clean 502 without stack traces).
"""

import datetime
import json
import socket
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from academic.models import Department, Program, StudentAcademicEnrollment, Subject
from accounts.models import User
from exams.models import Exam, ExamEnrollment, Question, QuestionPaper, QuestionType
from execution.models import PreviewSession
from sessions.models import ExamSession


class PreviewProxySecurityTests(TestCase):
    """
    Comprehensive test suite for the Stage 4 Preview HTTP Proxy.
    """

    def setUp(self):
        self.now = timezone.now()

        # Admin & Faculty
        self.admin = User.objects.create_superuser(
            email="admin_proxy@test.local", password="testpassword123"
        )
        self.faculty = User.objects.create_user(
            email="faculty_proxy@test.local", password="testpassword123", role="faculty"
        )

        # Student A
        self.student_a = User.objects.create_user(
            email="student_a_proxy@test.local", password="testpassword123", role="student"
        )
        # Student B
        self.student_b = User.objects.create_user(
            email="student_b_proxy@test.local", password="testpassword123", role="student"
        )

        # Academic hierarchy
        self.dept = Department.objects.create(name="CS Dept Proxy", code="CS_P")
        self.prog = Program.objects.create(name="BTech Proxy", code="BT_P", department=self.dept)
        self.subj = Subject.objects.create(name="Web Dev Proxy", code="WD_P", department=self.dept)

        StudentAcademicEnrollment.objects.create(
            student=self.student_a, department=self.dept, program=self.prog,
            current_semester=3, is_active=True,
        )
        StudentAcademicEnrollment.objects.create(
            student=self.student_b, department=self.dept, program=self.prog,
            current_semester=3, is_active=True,
        )

        # Exam 1
        self.paper = QuestionPaper.objects.create(
            title="Django Paper Proxy",
            subject=self.subj,
            department=self.dept,
            program=self.prog,
            created_by=self.faculty,
            version=1,
        )
        self.exam = Exam.objects.create(
            title="Django Exam Proxy",
            subject=self.subj,
            question_paper=self.paper,
            question_paper_version=1,
            scheduled_start=self.now - timezone.timedelta(minutes=10),
            scheduled_end=self.now + timezone.timedelta(hours=2),
            duration_seconds=7200,
            is_published=True,
            created_by=self.admin,
        )
        self.question = Question.objects.create(
            exam=self.exam,
            order=1,
            title="Build Django REST API",
            statement="Implement API endpoints.",
            question_type=QuestionType.DJANGO,
            marks=10,
        )

        # Enrollments & Sessions
        self.enrollment_a = ExamEnrollment.objects.create(exam=self.exam, student=self.student_a)
        self.session_a = ExamSession.objects.create(
            enrollment=self.enrollment_a,
            started_at=self.now - timezone.timedelta(minutes=5),
            expires_at=self.now + timezone.timedelta(hours=1, minutes=55),
            status=ExamSession.Status.ACTIVE,
        )

        self.enrollment_b = ExamEnrollment.objects.create(exam=self.exam, student=self.student_b)
        self.session_b = ExamSession.objects.create(
            enrollment=self.enrollment_b,
            started_at=self.now - timezone.timedelta(minutes=5),
            expires_at=self.now + timezone.timedelta(hours=1, minutes=55),
            status=ExamSession.Status.ACTIVE,
        )

        # Active Preview for Student A
        self.preview_a = PreviewSession.objects.create(
            enrollment=self.enrollment_a,
            exam_session=self.session_a,
            question=self.question,
            status=PreviewSession.Status.RUNNING,
            container_id="dummy_container_id_a",
            container_name="examportal_preview_dummy_a",
            workspace_path="/tmp/dummy_workspace_a",
            container_ip="172.19.0.2",
            expires_at=self.now + timezone.timedelta(hours=1),
        )

        # API Clients
        self.client_a = APIClient()
        self.client_a.force_authenticate(user=self.student_a)

        self.client_b = APIClient()
        self.client_b.force_authenticate(user=self.student_b)

        self.anon_client = APIClient()

    # ──────────────────────────────────────────────────────────────────────────
    # 1. Authenticated student can access own preview
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_01_authenticated_student_can_access_own_preview(self, mock_socket):
        mock_socket.return_value = (
            200,
            [("Content-Type", "text/html; charset=utf-8")],
            b"<h1>Django Welcome</h1>",
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_a.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Django Welcome", response.content)
        mock_socket.assert_called_once()

    # ──────────────────────────────────────────────────────────────────────────
    # 2. Unauthenticated request rejected (401)
    # ──────────────────────────────────────────────────────────────────────────
    def test_02_unauthenticated_request_rejected(self):
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.anon_client.get(url)
        self.assertEqual(response.status_code, 401)

    # ──────────────────────────────────────────────────────────────────────────
    # 3. Student A cannot access Student B preview (404, no leakage)
    # ──────────────────────────────────────────────────────────────────────────
    def test_03_student_cannot_access_other_student_preview(self):
        # Student B attempts to access Student A's preview token
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_b.get(url)

        # Must return 404 to avoid leaking existence of student A's preview
        self.assertEqual(response.status_code, 404)
        data = response.json()
        self.assertIn("not found", data["error"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # 4. Student cannot use another exam session's token (403)
    # ──────────────────────────────────────────────────────────────────────────
    def test_04_student_cannot_use_another_exam_session_token(self):
        # Create a second, older exam session for student A
        old_session = ExamSession.objects.create(
            enrollment=self.enrollment_a,
            started_at=self.now - timezone.timedelta(hours=5),
            expires_at=self.now - timezone.timedelta(hours=3),
            status=ExamSession.Status.TERMINATED,
        )
        q2 = Question.objects.create(
            exam=self.exam,
            order=2,
            title="Second Q",
            statement="...",
            question_type=QuestionType.DJANGO,
            marks=10,
        )
        old_preview = PreviewSession.objects.create(
            enrollment=self.enrollment_a,
            exam_session=old_session,
            question=q2,
            status=PreviewSession.Status.RUNNING,
            container_ip="172.19.0.3",
            expires_at=self.now + timezone.timedelta(hours=1),
        )

        url = f"/api/v1/preview/proxy/{old_preview.token}/"
        response = self.client_a.get(url)
        self.assertEqual(response.status_code, 403)
        self.assertIn("active exam session", response.json()["error"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # 5. Student cannot use another question's preview token (403)
    # ──────────────────────────────────────────────────────────────────────────
    def test_05_student_cannot_use_different_exam_question_token(self):
        # Create another exam with a different question
        other_exam = Exam.objects.create(
            title="Other Exam",
            subject=self.subj,
            question_paper=self.paper,
            question_paper_version=1,
            scheduled_start=self.now,
            scheduled_end=self.now + timezone.timedelta(hours=1),
            duration_seconds=3600,
            created_by=self.admin,
        )
        other_question = Question.objects.create(
            exam=other_exam,
            order=1,
            title="Different Exam Question",
            statement="...",
            question_type=QuestionType.DJANGO,
            marks=10,
        )
        mismatched_preview = PreviewSession.objects.create(
            enrollment=self.enrollment_a,
            exam_session=self.session_a,
            question=other_question,
            status=PreviewSession.Status.RUNNING,
            container_ip="172.19.0.4",
            expires_at=self.now + timezone.timedelta(hours=1),
        )

        url = f"/api/v1/preview/proxy/{mismatched_preview.token}/"
        response = self.client_a.get(url)
        self.assertEqual(response.status_code, 403)
        self.assertIn("active exam", response.json()["error"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # 6. Expired preview rejected (410)
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy_views.stop_preview_container")
    def test_06_expired_preview_rejected(self, mock_stop):
        self.preview_a.expires_at = self.now - timezone.timedelta(minutes=1)
        self.preview_a.save()

        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_a.get(url)
        self.assertEqual(response.status_code, 410)
        self.assertEqual(response.json().get("status"), "expired")
        mock_stop.assert_called_once()

    # ──────────────────────────────────────────────────────────────────────────
    # 7. Stopped preview rejected (410)
    # ──────────────────────────────────────────────────────────────────────────
    def test_07_stopped_preview_rejected(self):
        self.preview_a.status = PreviewSession.Status.STOPPED
        self.preview_a.save()

        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_a.get(url)
        self.assertEqual(response.status_code, 410)
        self.assertEqual(response.json().get("status"), "stopped")

    # ──────────────────────────────────────────────────────────────────────────
    # 8. User-supplied destination host ignored/rejected
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_08_user_supplied_host_header_ignored(self, mock_socket):
        mock_socket.return_value = (200, [], b"OK")

        # Client tries to pass spoofed target headers or query parameters
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/?host=evil.attacker.com&target_host=evil.attacker.com"
        self.client_a.get(
            url,
            HTTP_X_TARGET_HOST="evil.attacker.com",
            HTTP_X_FORWARDED_SERVER="evil.attacker.com",
        )

        # In _forward_via_direct_socket, verify the target host sent was strictly 172.19.0.2:8000
        mock_socket.assert_called_once()
        args, kwargs = mock_socket.call_args
        forwarded_headers = kwargs.get("headers", {})
        self.assertEqual(forwarded_headers.get("Host"), f"{self.preview_a.container_ip}:8000")
        self.assertEqual(kwargs.get("target_ip"), self.preview_a.container_ip)
        self.assertEqual(kwargs.get("target_port"), 8000)

    # ──────────────────────────────────────────────────────────────────────────
    # 9. SSRF-style destination manipulation blocked
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_09_ssrf_destination_manipulation_blocked(self, mock_socket):
        mock_socket.return_value = (200, [], b"OK")

        # Attacker tries query parameters or headers to target AWS metadata service
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/?target=http://169.254.169.254/latest/meta-data/"
        self.client_a.get(
            url,
            HTTP_X_TARGET_URL="http://169.254.169.254",
            HTTP_DESTINATION="169.254.169.254",
        )

        args, kwargs = mock_socket.call_args
        # Destination MUST remain the preview container IP and port 8000
        self.assertEqual(kwargs.get("target_ip"), "172.19.0.2")
        self.assertEqual(kwargs.get("target_port"), 8000)

    # ──────────────────────────────────────────────────────────────────────────
    # 10. Path traversal blocked (400)
    # ──────────────────────────────────────────────────────────────────────────
    def test_10_path_traversal_blocked(self):
        bad_paths = [
            f"/api/v1/preview/proxy/{self.preview_a.token}/../../etc/passwd",
            f"/api/v1/preview/proxy/{self.preview_a.token}/foo/../../secret",
            f"/api/v1/preview/proxy/{self.preview_a.token}/..\\..\\windows\\system32",
        ]
        for p in bad_paths:
            response = self.client_a.get(p)
            self.assertEqual(response.status_code, 400, f"Expected 400 for traversal path {p}")
            self.assertIn("traversal", response.json()["error"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # 11. Encoded path traversal blocked (400)
    # ──────────────────────────────────────────────────────────────────────────
    def test_11_encoded_path_traversal_blocked(self):
        encoded_paths = [
            f"/api/v1/preview/proxy/{self.preview_a.token}/%2e%2e/%2e%2e/etc/shadow",
            f"/api/v1/preview/proxy/{self.preview_a.token}/%252e%252e/%252e%252e/",
            f"/api/v1/preview/proxy/{self.preview_a.token}/foo%2f..%2f..%2fbar",
        ]
        for p in encoded_paths:
            response = self.client_a.get(p)
            self.assertEqual(response.status_code, 400, f"Expected 400 for encoded path {p}")

    # ──────────────────────────────────────────────────────────────────────────
    # 12. Direct container IP is never exposed in response
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_12_direct_container_ip_never_exposed(self, mock_socket):
        # Container sends response mentioning its internal IP in headers
        mock_socket.return_value = (
            200,
            [
                ("Content-Type", "text/plain"),
                ("Location", f"http://{self.preview_a.container_ip}:8000/dashboard/"),
            ],
            b"Welcome to container",
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_a.get(url)

        self.assertEqual(response.status_code, 200)
        # IP must NOT be in Location header
        loc = response.headers.get("Location", "")
        self.assertNotIn("172.19.0.2", loc)
        self.assertTrue(loc.startswith(f"/api/v1/preview/proxy/{self.preview_a.token}/"))

    # ──────────────────────────────────────────────────────────────────────────
    # 13. Location redirect rewriting works
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_13_location_redirect_rewriting(self, mock_socket):
        test_cases = [
            # Relative redirect
            ("/admin/login/?next=/admin/", f"/api/v1/preview/proxy/{self.preview_a.token}/admin/login/?next=/admin/"),
            # Absolute internal loopback
            ("http://127.0.0.1:8000/items/", f"/api/v1/preview/proxy/{self.preview_a.token}/items/"),
            # Absolute internal container IP
            (f"http://{self.preview_a.container_ip}:8000/profile/", f"/api/v1/preview/proxy/{self.preview_a.token}/profile/"),
        ]

        for orig_loc, expected_rewritten in test_cases:
            mock_socket.return_value = (
                302,
                [("Location", orig_loc)],
                b"",
            )
            url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
            response = self.client_a.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.headers.get("Location"), expected_rewritten)

    # ──────────────────────────────────────────────────────────────────────────
    # 14. Cookie isolation works
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_14_cookie_isolation(self, mock_socket):
        # Container sets cookies
        mock_socket.return_value = (
            200,
            [
                ("Set-Cookie", "sessionid=test_preview_session_123; Path=/; Domain=test.local; SameSite=Lax"),
                ("Set-Cookie", "csrftoken=test_csrf_token_abc; Path=/"),
            ],
            b"Cookie set test",
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        # Browser also has a parent jwt_access_token that must NOT be sent to container
        response = self.client_a.get(
            url,
            HTTP_COOKIE="jwt_access_token=super_secret_parent_jwt; preview_input_cookie=user_val",
        )

        self.assertEqual(response.status_code, 200)

        # 14a: Verify forwarded cookies stripped parent secret
        args, kwargs = mock_socket.call_args
        forwarded_cookie = kwargs.get("headers", {}).get("Cookie", "")
        self.assertNotIn("jwt_access_token", forwarded_cookie)
        self.assertNotIn("super_secret_parent_jwt", forwarded_cookie)
        self.assertIn("preview_input_cookie=user_val", forwarded_cookie)

        # 14b: Verify outgoing cookies have Path scoped to preview proxy and Domain is empty
        expected_path = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        self.assertIn("sessionid", response.cookies)
        self.assertEqual(response.cookies["sessionid"]["path"], expected_path)
        self.assertEqual(response.cookies["sessionid"]["domain"], "")

        self.assertIn("csrftoken", response.cookies)
        self.assertEqual(response.cookies["csrftoken"]["path"], expected_path)
        self.assertEqual(response.cookies["csrftoken"]["domain"], "")

    # ──────────────────────────────────────────────────────────────────────────
    # 15. POST requests work where Django requires them
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_15_post_requests_forwarded_correctly(self, mock_socket):
        mock_socket.return_value = (
            201,
            [("Content-Type", "application/json")],
            b'{"created": true}',
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/api/items/"
        post_data = {"name": "Test Item", "price": 49.99}
        response = self.client_a.post(
            url,
            data=json.dumps(post_data),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 201)
        args, kwargs = mock_socket.call_args
        self.assertEqual(kwargs.get("method"), "POST")
        self.assertEqual(kwargs.get("target_path"), "/api/items/")
        self.assertIn(b"Test Item", kwargs.get("body", b""))

    # ──────────────────────────────────────────────────────────────────────────
    # 16. CSRF behavior remains secure
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_16_csrf_origin_and_referer_translation(self, mock_socket):
        mock_socket.return_value = (200, [], b"Form submitted")

        url = f"/api/v1/preview/proxy/{self.preview_a.token}/feedback/"
        self.client_a.post(
            url,
            data={"comment": "Great exam"},
            HTTP_ORIGIN="http://localhost:3000",
            HTTP_REFERER="http://localhost:3000/student/exam/1/",
            HTTP_X_CSRFTOKEN="valid_csrf_token",
        )

        args, kwargs = mock_socket.call_args
        forwarded_headers = kwargs.get("headers", {})
        target_host = f"{self.preview_a.container_ip}:8000"

        # Origin & Referer translated to target host so container's CsrfViewMiddleware succeeds
        self.assertEqual(forwarded_headers.get("Origin"), f"http://{target_host}")
        self.assertEqual(forwarded_headers.get("Referer"), f"http://{target_host}/feedback/")
        self.assertEqual(forwarded_headers.get("X-CSRFToken"), "valid_csrf_token")

    # ──────────────────────────────────────────────────────────────────────────
    # 17. Static assets load correctly
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_17_static_assets_load_correctly(self, mock_socket):
        mock_socket.return_value = (
            200,
            [("Content-Type", "text/css")],
            b"body { background: #000; }",
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/static/css/styles.css"
        response = self.client_a.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/css")
        self.assertEqual(response.content, b"body { background: #000; }")

    # ──────────────────────────────────────────────────────────────────────────
    # 18. JSON / API responses load correctly
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_18_json_api_responses_load_correctly(self, mock_socket):
        mock_socket.return_value = (
            200,
            [("Content-Type", "application/json")],
            b'{"status": "ok", "items": [1, 2, 3]}',
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/api/v1/items/"
        response = self.client_a.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(response.json(), {"status": "ok", "items": [1, 2, 3]})

    # ──────────────────────────────────────────────────────────────────────────
    # 19. Iframe compatibility headers work
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_19_iframe_compatibility_headers_work(self, mock_socket):
        # Container dev server sets X-Frame-Options: DENY by default
        mock_socket.return_value = (
            200,
            [
                ("Content-Type", "text/html"),
                ("X-Frame-Options", "DENY"),
            ],
            b"<html>Frame test</html>",
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_a.get(url)

        self.assertEqual(response.status_code, 200)
        # In proxy response, DENY must be replaced with SAMEORIGIN for preview pane iframe
        self.assertEqual(response.headers.get("X-Frame-Options"), "SAMEORIGIN")

    # ──────────────────────────────────────────────────────────────────────────
    # 20. Timeout is enforced
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_docker_exec")
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_20_timeout_is_enforced(self, mock_socket, mock_exec):
        mock_socket.side_effect = socket.timeout("Connection timed out")
        mock_exec.side_effect = TimeoutError("Exec timeout")

        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_a.get(url)

        self.assertEqual(response.status_code, 502)
        self.assertIn("unreachable", response.json()["error"].lower())

    # ──────────────────────────────────────────────────────────────────────────
    # 21. Container failure is handled safely
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_docker_exec")
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_21_container_failure_handled_safely(self, mock_socket, mock_exec):
        mock_socket.side_effect = ConnectionRefusedError("Connection refused")
        mock_exec.side_effect = RuntimeError("docker exec failed: container not running")

        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.client_a.get(url)

        self.assertEqual(response.status_code, 502)
        data = response.json()
        self.assertIn("error", data)
        # Must NOT leak internal traceback or docker daemon internals
        self.assertNotIn("Traceback", data["error"])
        self.assertNotIn("docker exec failed", data["error"])

    # ──────────────────────────────────────────────────────────────────────────
    # 22. Unauthenticated returns 401 JSON, NEVER DRF browsable API HTML
    # ──────────────────────────────────────────────────────────────────────────
    def test_22_unauthenticated_returns_json_not_html(self):
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        response = self.anon_client.get(url)
        self.assertEqual(response.status_code, 401)
        self.assertIn("application/json", response.headers.get("Content-Type", ""))
        self.assertNotIn(b"Django REST framework", response.content)
        self.assertNotIn(b"BrowsableAPI", response.content)

    # ──────────────────────────────────────────────────────────────────────────
    # 23. Cookie-based JWT authentication works for iframe proxy requests
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_23_cookie_based_jwt_auth_works(self, mock_socket):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(self.student_a).access_token)
        mock_socket.return_value = (
            200,
            [("Content-Type", "text/html; charset=utf-8")],
            b"<h1>App from Cookie Auth</h1>",
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/"
        client = APIClient()
        response = client.get(url, HTTP_COOKIE=f"jwt_access_token={token}")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"App from Cookie Auth", response.content)

    # ──────────────────────────────────────────────────────────────────────────
    # 24. Query parameter ?auth=<token> works and is stripped from container target
    # ──────────────────────────────────────────────────────────────────────────
    @patch("execution.preview_proxy._forward_via_direct_socket")
    def test_24_query_param_jwt_auth_works_and_is_stripped(self, mock_socket):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(self.student_a).access_token)
        mock_socket.return_value = (
            200,
            [("Content-Type", "text/html; charset=utf-8")],
            b"<h1>App from Param Auth</h1>",
        )
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/?auth={token}&page=1"
        client = APIClient()
        response = client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"App from Param Auth", response.content)

        # Verify that ?auth was stripped and only ?page=1 was sent to container
        args, kwargs = mock_socket.call_args
        target_path = kwargs.get("target_path", "")
        self.assertNotIn("auth=", target_path)
        self.assertNotIn(token, target_path)
        self.assertIn("page=1", target_path)

    # ──────────────────────────────────────────────────────────────────────────
    # 25. Cross-student query param authentication rejected with 404 (no leak)
    # ──────────────────────────────────────────────────────────────────────────
    def test_25_cross_student_query_param_rejected_with_404(self):
        from rest_framework_simplejwt.tokens import RefreshToken

        token_b = str(RefreshToken.for_user(self.student_b).access_token)
        url = f"/api/v1/preview/proxy/{self.preview_a.token}/?auth={token_b}"
        client = APIClient()
        response = client.get(url)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.headers.get("Content-Type"), "application/json")
        self.assertEqual(response.json(), {"error": "Preview session not found."})
