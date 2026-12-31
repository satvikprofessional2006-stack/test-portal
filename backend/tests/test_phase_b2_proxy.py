"""
Phase B2 Regression Tests: Authenticated Reverse Proxy + Per-Session Network Isolation.
"""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from exams.models import Exam, ExamEnrollment, Question, QuestionType
from execution.vscode_container import (
    ensure_vscode_session_network,
    get_vscode_network_name,
    remove_vscode_session_network,
)
from execution.vscode_tasks import (
    VSCODE_IP_CACHE_KEY,
    VSCODE_PORT_CACHE_KEY,
    VSCODE_STATUS_CACHE_KEY,
    VSCODE_TOKEN_CACHE_KEY,
)
from sessions.models import ExamSession

User = get_user_model()


class PhaseB2ProxyAuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        now = timezone.now()

        self.admin = User.objects.create_user(
            email="b2_admin@test.edu", password="pw", role="admin", full_name="Admin"
        )
        self.student1 = User.objects.create_user(
            email="b2_s1@test.edu", password="pw", role="student", full_name="Student One"
        )
        self.student2 = User.objects.create_user(
            email="b2_s2@test.edu", password="pw", role="student", full_name="Student Two"
        )

        self.exam = Exam.objects.create(
            title="B2 Exam",
            created_by=self.admin,
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(hours=2),
            duration_seconds=3600,
            is_published=True,
        )
        self.q = Question.objects.create(
            exam=self.exam,
            order=1,
            title="Django Q",
            statement="Build app",
            question_type=QuestionType.DJANGO,
            type_config={"scaffold_mode": "multi_file"},
            marks=Decimal("20.00"),
        )
        self.e1 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student1, status=ExamEnrollment.Status.STARTED
        )
        self.s1 = ExamSession.objects.create(
            enrollment=self.e1,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(minutes=55),
        )
        self.e2 = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student2, status=ExamEnrollment.Status.STARTED
        )
        self.s2 = ExamSession.objects.create(
            enrollment=self.e2,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(minutes=55),
        )
        self.tok1 = f"exam_{self.s1.pk}_q_{self.q.pk}"
        cache.set(VSCODE_STATUS_CACHE_KEY.format(session_token=self.tok1), "running", 300)
        cache.set(VSCODE_IP_CACHE_KEY.format(session_token=self.tok1), "172.22.0.2", 300)
        cache.set(VSCODE_PORT_CACHE_KEY.format(session_token=self.tok1), 0, 300)
        cache.set(VSCODE_TOKEN_CACHE_KEY.format(session_token=self.tok1), "secret-tkn", 300)

    def test_auth_check_allows_owning_student_and_sets_upstream_header(self):
        self.client.force_authenticate(user=self.student1)
        res = self.client.get(
            "/api/v1/execution/vscode/auth-check/",
            HTTP_X_ORIGINAL_URI=f"/ws-proxy/vscode/{self.tok1}/?folder=/workspace",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["X-Upstream-Target"], "172.22.0.2:3000")
        # Never expose connection token in auth-check body
        self.assertNotIn(b"secret-tkn", res.content)

    def test_auth_check_rejects_unauthenticated_and_non_student(self):
        url = "/api/v1/execution/vscode/auth-check/"
        hdr = {"HTTP_X_ORIGINAL_URI": f"/ws-proxy/vscode/{self.tok1}/"}
        self.assertEqual(self.client.get(url, **hdr).status_code, 401)
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.get(url, **hdr).status_code, 403)

    def test_auth_check_blocks_cross_student_and_invalid_token(self):
        self.client.force_authenticate(user=self.student2)
        res = self.client.get(
            "/api/v1/execution/vscode/auth-check/",
            HTTP_X_ORIGINAL_URI=f"/ws-proxy/vscode/{self.tok1}/",
        )
        self.assertEqual(res.status_code, 404)

        self.client.force_authenticate(user=self.student1)
        res_bad = self.client.get(
            "/api/v1/execution/vscode/auth-check/",
            HTTP_X_ORIGINAL_URI="/ws-proxy/vscode/not_a_valid_token/",
        )
        self.assertEqual(res_bad.status_code, 404)

    def test_auth_check_rejects_expired_terminated_and_ssrf_ips(self):
        self.client.force_authenticate(user=self.student1)
        url = "/api/v1/execution/vscode/auth-check/"
        hdr = {"HTTP_X_ORIGINAL_URI": f"/ws-proxy/vscode/{self.tok1}/"}

        # Reject loopback / link-local SSRF IP
        for bad_ip in ("127.0.0.1", "169.254.169.254", "8.8.8.8"):
            cache.set(VSCODE_IP_CACHE_KEY.format(session_token=self.tok1), bad_ip, 300)
            self.assertEqual(self.client.get(url, **hdr).status_code, 503)

        cache.set(VSCODE_IP_CACHE_KEY.format(session_token=self.tok1), "172.22.0.2", 300)

        # Expired session
        self.s1.expires_at = timezone.now() - timedelta(seconds=5)
        self.s1.save(update_fields=["expires_at"])
        self.assertEqual(self.client.get(url, **hdr).status_code, 403)

        # Terminated session
        self.s1.expires_at = timezone.now() + timedelta(minutes=30)
        self.s1.status = ExamSession.Status.TERMINATED
        self.s1.save(update_fields=["expires_at", "status"])
        self.assertEqual(self.client.get(url, **hdr).status_code, 403)

    @patch("execution.vscode_container.subprocess.run")
    def test_per_session_network_create_and_remove(self, mock_run):
        mock_run.side_effect = [
            MagicMock(returncode=1),  # inspect: does not exist
            MagicMock(returncode=0),  # network create
            MagicMock(returncode=0),  # network connect proxy
            MagicMock(returncode=0),  # disconnect proxy 1
            MagicMock(returncode=0),  # disconnect proxy 2
            MagicMock(returncode=0),  # disconnect proxy 3
            MagicMock(returncode=0),  # network rm
        ]
        net = ensure_vscode_session_network("docker", self.tok1)
        self.assertEqual(net, get_vscode_network_name(self.tok1))
        create_cmd = mock_run.call_args_list[1].args[0]
        self.assertIn("--internal", create_cmd)
        self.assertIn("com.examportal.purpose=vscode_net", create_cmd)

        remove_vscode_session_network("docker", self.tok1)
        rm_cmd = mock_run.call_args_list[-1].args[0]
        self.assertEqual(rm_cmd[:3], ["docker", "network", "rm"])
