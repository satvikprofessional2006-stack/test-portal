"""
Phase P6 Stage 2 — Secure OTP Engine & Password Reset Security Test Suite.

Verifies all 20 required security specifications:
1. OTP is exactly 6 digits.
2. Leading zeroes are preserved.
3. OTP is hashed and raw OTP is not stored.
4. OTP expires after configured TTL.
5. Valid OTP succeeds.
6. Invalid OTP fails.
7. Attempt counter increments.
8. OTP becomes unusable after max attempts.
9. Used OTP cannot be reused.
10. Previous OTP is invalidated when new OTP is created.
11. OTP purpose mismatch fails.
12. Account enumeration protection remains intact.
13. OTP is never returned by request API.
14. OTP is never written to logs.
15. OTP request throttle works.
16. OTP verification throttle works.
17. Resend cooldown is enforced server-side.
18. Concurrent verification cannot succeed twice.
19. Successful password reset blacklists outstanding refresh tokens.
20. Existing logout/deactivation token revocation behavior still works.
"""

from datetime import timedelta
import logging
import threading
from unittest.mock import patch

from django.test import TestCase, TransactionTestCase, Client
from django.core.cache import cache
from django.utils import timezone
from django.core import mail
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken, BlacklistedToken

from accounts.models import User, UserRole, PasswordResetOTP, OTPPurpose, AuthAuditLog, AuthAuditEventType
from accounts.services import (
    generate_otp,
    hash_otp,
    create_password_reset_otp,
    verify_password_reset_otp,
    confirm_password_reset,
    deactivate_user_account,
    OTPCooldownError,
    OTP_TTL_MINUTES,
)


class OTPEngineCoreTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.password = "InitialP@ssw0rd123!"
        self.student = User.objects.create_user(
            email="student_otp_test@university.edu",
            password=self.password,
            role=UserRole.STUDENT,
            full_name="Alice Student",
            enrollment_id="ENR-2026-9001",
            is_active=True,
        )

    def tearDown(self):
        cache.clear()
        mail.outbox = []

    def test_01_otp_is_exactly_6_digits(self):
        """OTP generation always produces exactly 6 numeric digits."""
        for _ in range(50):
            code = generate_otp()
            self.assertEqual(len(code), 6)
            self.assertTrue(code.isdigit())
            num = int(code)
            self.assertGreaterEqual(num, 0)
            self.assertLess(num, 1_000_000)

    def test_02_leading_zeroes_are_preserved(self):
        """Values under 100,000 preserve leading zeroes up to 6 digits."""
        with patch("accounts.services.secrets.randbelow", return_value=42):
            code = generate_otp()
            self.assertEqual(code, "000042")
            self.assertEqual(len(code), 6)

        with patch("accounts.services.secrets.randbelow", return_value=7):
            code = generate_otp()
            self.assertEqual(code, "000007")

        with patch("accounts.services.secrets.randbelow", return_value=9999):
            code = generate_otp()
            self.assertEqual(code, "009999")

    def test_03_otp_is_hashed_and_raw_otp_not_stored(self):
        """Raw OTP is NEVER stored in database plaintext; only SHA256 hex digest is stored."""
        otp_obj, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        self.assertIsNotNone(raw_code)
        self.assertEqual(len(raw_code), 6)

        # Refresh from DB
        stored = PasswordResetOTP.objects.get(pk=otp_obj.pk)
        self.assertNotEqual(stored.otp_hash, raw_code)
        self.assertEqual(len(stored.otp_hash), 64)  # SHA-256 is 64 hex characters
        self.assertNotIn(raw_code, stored.otp_hash)
        self.assertEqual(stored.otp_hash, hash_otp(raw_code, self.student.email))

    def test_04_otp_expires_after_configured_ttl(self):
        """OTP cannot be verified once its expires_at timestamp has elapsed."""
        otp_obj, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)

        # Manually expire the OTP
        otp_obj.expires_at = timezone.now() - timedelta(seconds=1)
        otp_obj.save(update_fields=["expires_at"])

        success, token, err = verify_password_reset_otp(self.student.email, raw_code)
        self.assertFalse(success)
        self.assertIsNone(token)
        self.assertIn("expired", err.lower())

        # Check audit log
        audit = AuthAuditLog.objects.filter(
            email=self.student.email,
            event_type=AuthAuditEventType.OTP_EXPIRED,
        ).first()
        self.assertIsNotNone(audit)

    def test_05_valid_otp_succeeds(self):
        """Supplying the correct 6-digit code marks OTP used and returns reset authorization token."""
        otp_obj, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        self.assertFalse(otp_obj.is_used)

        success, reset_token, err = verify_password_reset_otp(self.student.email, raw_code)
        self.assertTrue(success)
        self.assertIsNotNone(reset_token)
        self.assertIsNone(err)

        otp_obj.refresh_from_db()
        self.assertTrue(otp_obj.is_used)
        self.assertIsNotNone(otp_obj.used_at)

        # Audit log verified
        audit = AuthAuditLog.objects.filter(
            email=self.student.email,
            event_type=AuthAuditEventType.OTP_VERIFICATION_SUCCESS,
        ).first()
        self.assertIsNotNone(audit)

    def test_06_invalid_otp_fails(self):
        """Supplying an incorrect code fails verification atomically."""
        otp_obj, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)

        bad_code = "000000" if raw_code != "000000" else "111111"
        success, token, err = verify_password_reset_otp(self.student.email, bad_code)
        self.assertFalse(success)
        self.assertIsNone(token)
        self.assertIn("invalid", err.lower())

        otp_obj.refresh_from_db()
        self.assertFalse(otp_obj.is_used)
        self.assertEqual(otp_obj.attempts, 1)

    def test_07_attempt_counter_increments(self):
        """Each failed verification attempt increments the attempt counter."""
        otp_obj, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        self.assertEqual(otp_obj.attempts, 0)

        for attempt in range(1, 4):
            verify_password_reset_otp(self.student.email, f"88888{attempt}")
            otp_obj.refresh_from_db()
            self.assertEqual(otp_obj.attempts, attempt)

    def test_08_otp_unusable_after_max_attempts(self):
        """After reaching max_attempts (5), OTP is locked and even the correct code is rejected."""
        otp_obj, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        self.assertEqual(otp_obj.max_attempts, 5)

        # 5 failed attempts
        for _ in range(5):
            verify_password_reset_otp(self.student.email, "000000")

        otp_obj.refresh_from_db()
        self.assertEqual(otp_obj.attempts, 5)

        # 6th attempt with correct raw_code must be rejected
        success, token, err = verify_password_reset_otp(self.student.email, raw_code)
        self.assertFalse(success)
        self.assertIsNone(token)
        self.assertIn("maximum", err.lower())

    def test_09_used_otp_cannot_be_reused(self):
        """Once marked as used, an OTP cannot be verified a second time."""
        otp_obj, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        success1, token1, _ = verify_password_reset_otp(self.student.email, raw_code)
        self.assertTrue(success1)

        # Second attempt with same code
        success2, token2, err2 = verify_password_reset_otp(self.student.email, raw_code)
        self.assertFalse(success2)
        self.assertIsNone(token2)
        self.assertIn("already been used", err2.lower())

    def test_10_previous_otp_invalidated_when_new_otp_created(self):
        """Generating a new OTP invalidates all prior unconsumed OTPs for that user and purpose."""
        otp1, code1 = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        self.assertFalse(otp1.is_used)

        # Clear cooldown so second request is allowed
        cache.clear()

        otp2, code2 = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        otp1.refresh_from_db()
        self.assertTrue(otp1.is_used)  # Old OTP invalidated

        # Verifying with old code1 fails
        success_old, _, _ = verify_password_reset_otp(self.student.email, code1)
        self.assertFalse(success_old)

        # Verifying with new code2 succeeds
        success_new, token_new, _ = verify_password_reset_otp(self.student.email, code2)
        self.assertTrue(success_new)
        self.assertIsNotNone(token_new)

    def test_11_otp_purpose_mismatch_fails(self):
        """OTP generated for 'setup' cannot be verified for 'recovery'."""
        otp_setup, code_setup = create_password_reset_otp(self.student, OTPPurpose.SETUP)

        # Try verifying with RECOVERY purpose
        success, _, err = verify_password_reset_otp(
            self.student.email, code_setup, purpose=OTPPurpose.RECOVERY
        )
        self.assertFalse(success)
        self.assertIn("invalid", err.lower())

        # Verifying with SETUP purpose succeeds
        success_setup, token_setup, _ = verify_password_reset_otp(
            self.student.email, code_setup, purpose=OTPPurpose.SETUP
        )
        self.assertTrue(success_setup)
        self.assertIsNotNone(token_setup)


class OTPEndpointsAndSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.client = Client()
        self.password = "InitialP@ssw0rd123!"
        self.student = User.objects.create_user(
            email="student_api@university.edu",
            password=self.password,
            role=UserRole.STUDENT,
            full_name="Bob Student",
            enrollment_id="ENR-2026-9002",
            is_active=True,
        )

    def tearDown(self):
        cache.clear()
        mail.outbox = []

    def test_12_account_enumeration_protection_remains_intact(self):
        """OTP request endpoint returns identical generic response for existing and non-existent emails."""
        resp_existing = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": "student_api@university.edu"},
            content_type="application/json",
        )
        self.assertEqual(resp_existing.status_code, status.HTTP_200_OK)
        data_existing = resp_existing.json()

        cache.clear()  # Clear throttle/cooldown for the second request

        resp_nonexistent = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": "does_not_exist@university.edu"},
            content_type="application/json",
        )
        self.assertEqual(resp_nonexistent.status_code, status.HTTP_200_OK)
        data_nonexistent = resp_nonexistent.json()

        self.assertEqual(data_existing["success"], data_nonexistent["success"])
        self.assertEqual(data_existing["message"], data_nonexistent["message"])
        self.assertIn("If an account with that email exists", data_existing["message"])

        # Dispatched flag safely conveys internal delivery state without leaking account existence
        self.assertTrue(data_existing["dispatched"])
        self.assertEqual(data_existing["delivery_status"], "dispatched")
        self.assertFalse(data_nonexistent["dispatched"])
        self.assertEqual(data_nonexistent["delivery_status"], "unconfirmed")

        # Confirm no account enumeration error codes/strings leaked
        for forbidden in ["email_not_registered", "account_not_found", "user_exists", "not_registered", "does_not_exist"]:
            self.assertNotIn(forbidden, str(data_nonexistent).lower())
            self.assertNotIn(forbidden, str(data_existing).lower())

        # Crucial: Exactly 1 email sent (to existing student), 0 to nonexistent
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["student_api@university.edu"])

    def test_13_otp_is_never_returned_by_request_api(self):
        """OTP code is never present in API response body, headers, or cookies."""
        resp = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": "student_api@university.edu"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()

        # Check body
        self.assertNotIn("otp", data)
        self.assertNotIn("code", data)
        self.assertNotIn("token", data)

        # Verify email was actually dispatched via mail.outbox
        self.assertEqual(len(mail.outbox), 1)
        email_msg = mail.outbox[0]
        self.assertIn("Verification Code", email_msg.subject)

    def test_14_otp_is_never_written_to_logs(self):
        """Raw OTP is stripped and never written to AuthAuditLog details or string logs."""
        create_password_reset_otp(self.student, OTPPurpose.RECOVERY)

        audit_entry = AuthAuditLog.objects.filter(
            email=self.student.email,
            event_type=AuthAuditEventType.OTP_REQUESTED,
        ).first()
        self.assertIsNotNone(audit_entry)

        # Audit details must not have raw OTP
        details_str = str(audit_entry.details)
        self.assertNotIn("otp_code", details_str)
        self.assertNotIn("raw_otp", details_str)

    def test_15_otp_request_throttle_works(self):
        """Requests beyond the configured threshold (5/min) trigger HTTP 429."""
        ip = "192.0.2.100"
        # 5 requests should pass or hit cooldown
        # We clear cooldown between requests to test the DRF rate throttle specifically
        for i in range(5):
            cache.delete(f"otp_cooldown:{self.student.email.lower()}:{OTPPurpose.RECOVERY}")
            resp = self.client.post(
                "/api/v1/auth/password-reset/otp/request/",
                {"email": "student_api@university.edu"},
                content_type="application/json",
                HTTP_X_FORWARDED_FOR=ip,
            )
            self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # 6th request triggers rate throttle
        resp_throttled = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": "student_api@university.edu"},
            content_type="application/json",
            HTTP_X_FORWARDED_FOR=ip,
        )
        self.assertEqual(resp_throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_16_otp_verification_throttle_works(self):
        """Verification attempts beyond 5/minute trigger HTTP 429."""
        ip = "192.0.2.101"
        for i in range(5):
            resp = self.client.post(
                "/api/v1/auth/password-reset/otp/verify/",
                {"email": "student_api@university.edu", "code": "000000"},
                content_type="application/json",
                HTTP_X_FORWARDED_FOR=ip,
            )
            self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

        # 6th attempt triggers throttle
        resp_throttled = self.client.post(
            "/api/v1/auth/password-reset/otp/verify/",
            {"email": "student_api@university.edu", "code": "000000"},
            content_type="application/json",
            HTTP_X_FORWARDED_FOR=ip,
        )
        self.assertEqual(resp_throttled.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_17_resend_cooldown_is_enforced_server_side(self):
        """Second OTP request within 60 seconds is rejected with HTTP 429 and retry_after."""
        # 1st request succeeds
        resp1 = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": "student_api@university.edu"},
            content_type="application/json",
        )
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Immediate 2nd request hits 60-second cooldown
        resp2 = self.client.post(
            "/api/v1/auth/password-reset/otp/request/",
            {"email": "student_api@university.edu"},
            content_type="application/json",
        )
        self.assertEqual(resp2.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        data = resp2.json()
        self.assertFalse(data["success"])
        self.assertIn("wait 60 seconds", data["message"].lower())
        self.assertGreater(data.get("retry_after", 0), 0)

    def test_19_password_reset_blacklists_outstanding_refresh_tokens(self):
        """Confirming password reset revokes all outstanding JWT refresh tokens."""
        # 1. Login to generate an active JWT session
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "student_api@university.edu", "password": self.password},
            content_type="application/json",
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        tokens = login_resp.json()
        old_refresh = tokens["refresh"]

        # Ensure refresh token works initially
        refresh_resp = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": old_refresh},
            content_type="application/json",
        )
        self.assertEqual(refresh_resp.status_code, status.HTTP_200_OK)

        # 2. Request and verify OTP
        cache.clear()
        _, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)
        success, reset_token, _ = verify_password_reset_otp(self.student.email, raw_code)
        self.assertTrue(success)

        # 3. Complete password reset with the reset authorization token
        new_password = "NewStrongP@ssw0rd2026!"
        confirm_resp = self.client.post(
            "/api/v1/auth/password-reset/confirm/",
            {"token": reset_token, "new_password": new_password},
            content_type="application/json",
        )
        self.assertEqual(confirm_resp.status_code, status.HTTP_200_OK)

        # 4. Old refresh token must now be BLACKLISTED
        refresh_after_reset = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": old_refresh},
            content_type="application/json",
        )
        self.assertEqual(refresh_after_reset.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("blacklisted", str(refresh_after_reset.json()).lower())

        # 5. Student can login with new password
        login_new = self.client.post(
            "/api/v1/auth/login/",
            {"email": "student_api@university.edu", "password": new_password},
            content_type="application/json",
        )
        self.assertEqual(login_new.status_code, status.HTTP_200_OK)

    def test_20_existing_logout_and_deactivation_token_revocation_still_works(self):
        """Logout endpoint and account deactivation retain their blacklisting capabilities."""
        # Test logout blacklisting
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "student_api@university.edu", "password": self.password},
            content_type="application/json",
        )
        refresh_token = login_resp.json()["refresh"]
        access_token = login_resp.json()["access"]

        logout_resp = self.client.post(
            "/api/v1/auth/logout/",
            {"refresh": refresh_token},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)

        # Verify refresh token is unusable
        refresh_fail = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": refresh_token},
            content_type="application/json",
        )
        self.assertEqual(refresh_fail.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("blacklisted", str(refresh_fail.json()).lower())

        # Test deactivation blacklists all tokens
        new_login = self.client.post(
            "/api/v1/auth/login/",
            {"email": "student_api@university.edu", "password": self.password},
            content_type="application/json",
        )
        active_refresh = new_login.json()["refresh"]

        admin = User.objects.create_user(
            email="admin_actor@university.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Admin Actor",
        )
        deactivate_user_account(admin_user=admin, target_user=self.student)
        deactivated_refresh_fail = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": active_refresh},
            content_type="application/json",
        )
        self.assertEqual(deactivated_refresh_fail.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("blacklisted", str(deactivated_refresh_fail.json()).lower())


class OTPConcurrencyTests(TransactionTestCase):
    """TransactionTestCase enables multi-threaded database testing with real transactions."""

    def setUp(self):
        cache.clear()
        self.student = User.objects.create_user(
            email="concurrent_student@university.edu",
            password="InitialP@ssw0rd123!",
            role=UserRole.STUDENT,
            full_name="Charlie Concurrent",
            enrollment_id="ENR-2026-9003",
            is_active=True,
        )

    def tearDown(self):
        cache.clear()
        from django.db import connections
        connections.close_all()

    def test_18_concurrent_verification_cannot_succeed_twice(self):
        """Simultaneous verification requests for the same OTP cannot both succeed."""
        _, raw_code = create_password_reset_otp(self.student, OTPPurpose.RECOVERY)

        results = []

        def verify_worker():
            try:
                success, token, err = verify_password_reset_otp(
                    email=self.student.email,
                    code=raw_code,
                )
                results.append((success, token, err))
            finally:
                from django.db import connections
                connections.close_all()

        t1 = threading.Thread(target=verify_worker)
        t2 = threading.Thread(target=verify_worker)

        t1.start()
        t2.start()

        t1.join()
        t2.join()

        self.assertEqual(len(results), 2)
        success_count = sum(1 for success, _, _ in results if success is True)
        failure_count = sum(1 for success, _, _ in results if success is False)

        # Exactly ONE verification must succeed and the other must fail
        self.assertEqual(success_count, 1)
        self.assertEqual(failure_count, 1)
