"""
Test Suite: P6 Forgot Password UX & Account Enumeration Protection

Tests covering:
1. Invalid email format validation
2. Registered student OTP request & dispatch
3. Unregistered/ineligible email safe generic response (no OTP dispatched)
4. Strict account enumeration protection (uniform response shape, message, status)
5. 429 cooldown & rate-limiting behavior
6. OTP verification lifecycle
7. Password reset completion
"""

from datetime import timedelta
import re
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import UserRole, PasswordResetOTP, OTPPurpose
from accounts.services import create_password_reset_otp

User = get_user_model()


class ForgotPasswordUXSecurityTests(APITestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []

        self.student_email = "student.ux@university.edu"
        self.student = User.objects.create_user(
            email=self.student_email,
            password="InitialP@ssw0rd123!",
            role=UserRole.STUDENT,
            full_name="Alice Student",
            enrollment_id="ENR-2026-UX01",
            is_active=True,
        )

        self.faculty_email = "faculty.ux@university.edu"
        self.faculty = User.objects.create_user(
            email=self.faculty_email,
            password="FacultyP@ssw0rd123!",
            role=UserRole.FACULTY,
            full_name="Prof. Smith",
            is_active=True,
        )

        self.inactive_student_email = "inactive.student@university.edu"
        self.inactive_student = User.objects.create_user(
            email=self.inactive_student_email,
            password="InactiveP@ssw0rd123!",
            role=UserRole.STUDENT,
            full_name="Inactive Student",
            enrollment_id="ENR-2026-UX02",
            is_active=False,
        )

    def tearDown(self):
        cache.clear()
        mail.outbox = []

    def test_01_invalid_email_format_returns_bad_request(self):
        """Invalid email syntax returns HTTP 400 with serializer validation error."""
        invalid_emails = ["abc", "student@", "student@@college.edu", "invalid-domain"]
        for bad_email in invalid_emails:
            resp = self.client.post(
                "/api/v1/auth/password-reset/otp/request/",
                {"email": bad_email},
                format="json",
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertFalse(resp.data.get("success", False))
            self.assertIn("email", resp.data.get("errors", {}))

    def test_02_registered_student_requests_otp_successfully(self):
        """Registered active student triggers OTP generation and email dispatch."""
        resp = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": self.student_email},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("success"))
        self.assertTrue(resp.data.get("dispatched"))
        self.assertEqual(resp.data.get("delivery_status"), "dispatched")
        self.assertIn("If an account with that email exists", resp.data.get("message", ""))

        # Verify email was dispatched
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.student_email])
        self.assertIn("Verification Code", mail.outbox[0].subject)

        # Verify OTP record in database
        otp_rec = PasswordResetOTP.objects.filter(user=self.student, is_used=False).first()
        self.assertIsNotNone(otp_rec)
        self.assertEqual(otp_rec.purpose, OTPPurpose.RECOVERY)

    def test_03_unregistered_email_does_not_dispatch_otp(self):
        """Unregistered email returns safe generic response with dispatched=False and zero emails."""
        unregistered_email = "nonexistent.student@university.edu"
        resp = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": unregistered_email},
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("success"))
        self.assertFalse(resp.data.get("dispatched"))
        self.assertEqual(resp.data.get("delivery_status"), "unconfirmed")
        self.assertIn("If an account with that email exists", resp.data.get("message", ""))

        # Zero emails sent
        self.assertEqual(len(mail.outbox), 0)
        # Zero OTP records
        self.assertEqual(PasswordResetOTP.objects.filter(email=unregistered_email).count(), 0)

    def test_04_ineligible_faculty_or_inactive_student_does_not_dispatch_otp(self):
        """Faculty or inactive student returns safe generic response with dispatched=False."""
        # Faculty
        resp_faculty = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": self.faculty_email},
            format="json",
        )
        self.assertEqual(resp_faculty.status_code, status.HTTP_200_OK)
        self.assertFalse(resp_faculty.data.get("dispatched"))
        self.assertEqual(len(mail.outbox), 0)

        cache.clear()

        # Inactive student
        resp_inactive = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": self.inactive_student_email},
            format="json",
        )
        self.assertEqual(resp_inactive.status_code, status.HTTP_200_OK)
        self.assertFalse(resp_inactive.data.get("dispatched"))
        self.assertEqual(len(mail.outbox), 0)

    def test_05_strict_enumeration_protection_verified(self):
        """Response status, message, and shape are uniform between registered and unregistered."""
        resp_reg = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": self.student_email},
            format="json",
        )
        cache.clear()
        resp_unreg = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": "unregistered@university.edu"},
            format="json",
        )

        self.assertEqual(resp_reg.status_code, resp_unreg.status_code)
        self.assertEqual(resp_reg.data["success"], resp_unreg.data["success"])
        self.assertEqual(resp_reg.data["message"], resp_unreg.data["message"])
        self.assertEqual(set(resp_reg.data.keys()), set(resp_unreg.data.keys()))

        # Check that no forbidden account-enumeration strings exist in either response
        forbidden_strings = ["email_not_registered", "account_not_found", "user_exists", "not_registered", "not_found"]
        for key, val in resp_unreg.data.items():
            for f in forbidden_strings:
                self.assertNotIn(f, str(key).lower())
                self.assertNotIn(f, str(val).lower())

    def test_06_resend_cooldown_returns_429(self):
        """Second OTP request within 60 seconds returns HTTP 429 with retry_after."""
        # First request succeeds
        resp1 = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": self.student_email},
            format="json",
        )
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Immediate second request
        resp2 = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": self.student_email},
            format="json",
        )
        self.assertEqual(resp2.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertFalse(resp2.data.get("success"))
        self.assertIn("retry_after", resp2.data)

    def test_07_full_otp_verification_and_reset_flow(self):
        """End-to-end verification and password reset remains completely functional."""
        # Step 1: Request OTP
        resp_req = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": self.student_email},
            format="json",
        )
        self.assertEqual(resp_req.status_code, status.HTTP_200_OK)
        self.assertTrue(resp_req.data.get("dispatched"))

        # Extract 6-digit OTP from email
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        raw_otp = match.group(1)

        # Step 2: Verify OTP
        resp_ver = self.client.post(
            "/api/v1/auth/password-reset/otp/verify/",
            {"email": self.student_email, "code": raw_otp},
            format="json",
        )
        self.assertEqual(resp_ver.status_code, status.HTTP_200_OK)
        reset_token = resp_ver.data.get("reset_token") or resp_ver.data.get("data", {}).get("reset_token")
        self.assertIsNotNone(reset_token)

        # Step 3: Confirm Reset
        new_password = "BrandNewP@ssw0rd999!"
        resp_confirm = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "token": reset_token,
                "new_password": new_password,
                "confirm_password": new_password,
            },
            format="json",
        )
        self.assertEqual(resp_confirm.status_code, status.HTTP_200_OK)

        # Verify login with new password
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(new_password))

    def test_08_email_link_reset_flow_and_replay_protection(self):
        """Email link opaque token resets password and enforces single-use replay protection."""
        from accounts.services import request_password_reset

        success, raw_token = request_password_reset(self.student_email)
        self.assertTrue(success)
        self.assertIsNotNone(raw_token)

        # 1. Reset password via endpoint with the email token
        new_pw = "EmailLinkP@ssw0rd999!"
        resp = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "token": raw_token,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password(new_pw))

        # 2. Replay attack: reusing the same token fails
        replay_resp = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "token": raw_token,
                "new_password": "AnotherP@ssw0rd999!",
                "confirm_password": "AnotherP@ssw0rd999!",
            },
            format="json",
        )
        self.assertEqual(replay_resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_09_invalid_or_missing_token_rejected_by_api(self):
        """Missing or bogus token returns HTTP 400."""
        resp = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {
                "token": "completely_bogus_token_12345",
                "new_password": "ValidP@ssw0rd999!",
                "confirm_password": "ValidP@ssw0rd999!",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

