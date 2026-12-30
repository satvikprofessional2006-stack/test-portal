"""
Phase P3 Security, Auth Abuse Protection & API Throttling Test Suite.

Validates:
1. Login rate limiting and brute force abuse protection (HTTP 429).
2. Non-enumeration of accounts on failed login and password reset.
3. Dedicated endpoint throttles:
   - Login (IP + Email)
   - Password reset
   - Code execution run requests
   - Submissions
   - High-ceiling heartbeats and autosaves
4. Security headers (X-Content-Type-Options, Referrer-Policy, X-Frame-Options).
5. CORS/CSRF origin protections (wildcard rejection).
6. IDOR and student ownership enforcement on submission/execution status.
"""

from datetime import timedelta
from django.core.cache import cache
from django.test import TestCase, Client, override_settings
from django.utils import timezone
from rest_framework import status

from accounts.models import User, UserRole
from exams.models import Exam, ExamEnrollment, Question, QuestionType
from sessions.models import ExamSession
from submissions.models import Submission, RunRequest


class AuthAbuseAndThrottlingTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.password = "Secur3P@ssw0rd!2026"
        self.user = User.objects.create_user(
            email="student_test@institution.edu",
            password=self.password,
            role=UserRole.STUDENT,
            full_name="Test Student",
            is_active=True,
        )

    def tearDown(self):
        cache.clear()

    def test_failed_login_does_not_leak_account_existence(self):
        # Existing email, wrong password
        resp_existing = self.client.post(
            "/api/v1/auth/login/",
            {"email": "student_test@institution.edu", "password": "WrongPassword123!"},
            content_type="application/json",
        )
        self.assertEqual(resp_existing.status_code, status.HTTP_401_UNAUTHORIZED)
        data_existing = resp_existing.json()

        # Non-existent email, wrong password
        resp_nonexistent = self.client.post(
            "/api/v1/auth/login/",
            {"email": "nobody_exists@institution.edu", "password": "WrongPassword123!"},
            content_type="application/json",
        )
        self.assertEqual(resp_nonexistent.status_code, status.HTTP_401_UNAUTHORIZED)
        data_nonexistent = resp_nonexistent.json()

        # Error detail must be identical to prevent user enumeration
        self.assertEqual(data_existing["errors"]["detail"], data_nonexistent["errors"]["detail"])
        self.assertEqual(data_existing["errors"]["detail"], "Invalid email or password.")

    def test_password_reset_request_does_not_leak_account_existence(self):
        resp_existing = self.client.post(
            "/api/v1/auth/password-reset/request/",
            {"email": "student_test@institution.edu"},
            content_type="application/json",
        )
        self.assertEqual(resp_existing.status_code, status.HTTP_200_OK)

        resp_nonexistent = self.client.post(
            "/api/v1/auth/password-reset/request/",
            {"email": "ghost_student@institution.edu"},
            content_type="application/json",
        )
        self.assertEqual(resp_nonexistent.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_existing.json()["message"], resp_nonexistent.json()["message"])

    def test_login_rate_limiting_triggers_429(self):
        # Login rate limit is 10/minute by default
        for i in range(10):
            resp = self.client.post(
                "/api/v1/auth/login/",
                {"email": "target_brute_force@institution.edu", "password": f"Attempt_{i}"},
                content_type="application/json",
                HTTP_X_FORWARDED_FOR="198.51.100.42",
            )
            self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

        # 11th request must be throttled with HTTP 429
        throttled_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "target_brute_force@institution.edu", "password": "Attempt_11"},
            content_type="application/json",
            HTTP_X_FORWARDED_FOR="198.51.100.42",
        )
        self.assertEqual(throttled_resp.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        resp_data = throttled_resp.json()
        error_detail = resp_data.get("errors", {}).get("detail", "")
        self.assertIn("Request was throttled", error_detail)

    def test_login_throttle_does_not_block_different_student_on_same_ip(self):
        # Fill quota for student A on institutional NAT IP
        for i in range(10):
            self.client.post(
                "/api/v1/auth/login/",
                {"email": "student_a@institution.edu", "password": f"Pass_{i}"},
                content_type="application/json",
                HTTP_X_FORWARDED_FOR="203.0.113.10",
            )

        # Student A is throttled
        resp_a = self.client.post(
            "/api/v1/auth/login/",
            {"email": "student_a@institution.edu", "password": "Pass_11"},
            content_type="application/json",
            HTTP_X_FORWARDED_FOR="203.0.113.10",
        )
        self.assertEqual(resp_a.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # Student B on the SAME campus NAT IP can still attempt login without lockout
        resp_b = self.client.post(
            "/api/v1/auth/login/",
            {"email": "student_b@institution.edu", "password": "WrongPassword"},
            content_type="application/json",
            HTTP_X_FORWARDED_FOR="203.0.113.10",
        )
        self.assertEqual(resp_b.status_code, status.HTTP_401_UNAUTHORIZED)


class SecurityHeadersAndCorsTest(TestCase):
    def setUp(self):
        self.client = Client()

    def test_security_headers_present(self):
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        # Nosniff and X-Frame-Options
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")

    @override_settings(
        DEBUG=False,
        CORS_ALLOW_ALL_ORIGINS=False,
        CORS_ALLOWED_ORIGINS=["https://exam.institution.edu"],
    )
    def test_cors_safeguards_in_production(self):
        # Legitimate origin
        resp_valid = self.client.get(
            "/healthz",
            HTTP_ORIGIN="https://exam.institution.edu",
        )
        self.assertEqual(resp_valid.status_code, 200)

        # Untrusted origin does not receive Access-Control-Allow-Origin
        resp_invalid = self.client.get(
            "/healthz",
            HTTP_ORIGIN="https://malicious-attacker.com",
        )
        self.assertNotIn("Access-Control-Allow-Origin", resp_invalid.headers)


class IDORAndOwnershipSecurityTest(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()
        self.student1 = User.objects.create_user(
            email="s1@test.com", password="Password123!", role=UserRole.STUDENT, full_name="Student One",
        )
        self.student2 = User.objects.create_user(
            email="s2@test.com", password="Password123!", role=UserRole.STUDENT, full_name="Student Two",
        )

        now = timezone.now()
        self.exam = Exam.objects.create(
            title="Final Coding Exam",
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(hours=2),
            duration_seconds=3600,
        )
        self.enrollment1 = ExamEnrollment.objects.create(exam=self.exam, student=self.student1)
        self.enrollment2 = ExamEnrollment.objects.create(exam=self.exam, student=self.student2)

        self.session1 = ExamSession.objects.create(
            enrollment=self.enrollment1,
            status=ExamSession.Status.ACTIVE,
            started_at=now,
            expires_at=now + timedelta(minutes=60),
        )
        self.session2 = ExamSession.objects.create(
            enrollment=self.enrollment2,
            status=ExamSession.Status.ACTIVE,
            started_at=now,
            expires_at=now + timedelta(minutes=60),
        )

        self.question = Question.objects.create(
            exam=self.exam,
            title="Two Sum",
            question_type=QuestionType.CODING,
            order=1,
            marks=10,
        )

        self.sub1 = Submission.objects.create(
            session=self.session1,
            question=self.question,
            language="python3",
            code="print(42)",
        )
        self.run1 = RunRequest.objects.create(
            session=self.session1,
            question=self.question,
            language="python3",
            code="print(42)",
            stdin="",
        )

        from rest_framework_simplejwt.tokens import RefreshToken
        self.token2 = str(RefreshToken.for_user(self.student2).access_token)
        self.auth_headers2 = {"HTTP_AUTHORIZATION": f"Bearer {self.token2}"}

    def test_student_cannot_view_another_students_submission(self):
        resp = self.client.get(
            f"/api/v1/submissions/{self.sub1.pk}/",
            **self.auth_headers2,
        )
        # Must return 404 rather than 200 or 403 to prevent object existence enumeration
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_student_cannot_view_another_students_run_request(self):
        resp = self.client.get(
            f"/api/v1/submissions/run/{self.run1.pk}/",
            **self.auth_headers2,
        )
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_student_cannot_autosave_to_another_students_session(self):
        resp = self.client.post(
            f"/api/v1/sessions/{self.session1.pk}/answers/draft/",
            {"question_id": self.question.pk, "answer": {"code": "exploit"}},
            content_type="application/json",
            **self.auth_headers2,
        )
        # Forbidden / 403 or 404
        self.assertIn(resp.status_code, [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND])


class ThrottleMatrixAndLimitsTest(TestCase):
    def test_throttle_matrix_rates_configured(self):
        from django.conf import settings
        rates = settings.REST_FRAMEWORK.get("DEFAULT_THROTTLE_RATES", {})
        self.assertEqual(rates.get("login"), "10/minute")
        self.assertEqual(rates.get("login_ip"), "30/minute")
        self.assertEqual(rates.get("password_reset"), "5/minute")
        self.assertEqual(rates.get("code_run"), "30/minute")
        self.assertEqual(rates.get("submission"), "15/minute")
        self.assertEqual(rates.get("preview_start"), "10/minute")
        self.assertEqual(rates.get("heartbeat"), "120/minute")
        self.assertEqual(rates.get("autosave"), "120/minute")
        self.assertEqual(rates.get("results"), "60/minute")
        self.assertEqual(rates.get("device_enrollment"), "30/minute")

    def test_payload_limits_configured(self):
        from django.conf import settings
        self.assertGreaterEqual(settings.DATA_UPLOAD_MAX_MEMORY_SIZE, 10 * 1024 * 1024)
        self.assertGreaterEqual(settings.FILE_UPLOAD_MAX_MEMORY_SIZE, 10 * 1024 * 1024)
        self.assertGreaterEqual(settings.DATA_UPLOAD_MAX_NUMBER_FIELDS, 1000)


class ContentSecurityPolicyTest(TestCase):
    def setUp(self):
        self.client = Client()

    def test_csp_on_api_endpoints(self):
        resp = self.client.get("/api/v1/auth/login/")
        self.assertIn("Content-Security-Policy", resp.headers)
        csp = resp.headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)

    def test_csp_on_admin_endpoints(self):
        resp = self.client.get("/admin/login/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Content-Security-Policy", resp.headers)
        csp = resp.headers["Content-Security-Policy"]
        self.assertIn("default-src 'self'", csp)
        self.assertIn("'unsafe-inline'", csp)
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertIn("object-src 'none'", csp)

    def test_csp_on_preview_proxy_endpoint(self):
        fake_uuid = "00000000-0000-0000-0000-000000000000"
        resp = self.client.get(f"/api/v1/preview/proxy/{fake_uuid}/")
        self.assertIn("Content-Security-Policy", resp.headers)
        csp = resp.headers["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'self'", csp)
        # Crucial: Preview proxy does NOT restrict script-src to 'none' or block student scripts
        self.assertNotIn("default-src 'none'", csp)

    @override_settings(ENABLE_CSP=False)
    def test_csp_disabled_when_setting_false(self):
        resp = self.client.get("/admin/login/")
        self.assertNotIn("Content-Security-Policy", resp.headers)


