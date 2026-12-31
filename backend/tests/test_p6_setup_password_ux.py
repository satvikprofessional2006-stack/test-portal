"""
Phase P6 — Account Setup Password UX & Security Verification Suite.

Verifies:
1. Valid setup authorization token permits student permanent password creation.
2. Token is strictly single-use and burned immediately upon completion.
3. Replaying the setup token is rejected.
4. Missing token is rejected.
5. Invalid or expired token is rejected safely without leaking internals.
6. Successful setup clears must_change_password (must_change_password=False).
7. Student can authenticate normally with the new password via /auth/login/.
8. Legacy temporary-password workflow remains intact (must_change_password=True).
"""

from django.test import TestCase
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User, UserRole
from accounts.services import (
    create_student_account,
    create_setup_authorization_token,
)


class SetupPasswordUXTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

        self.admin = User.objects.create_superuser(
            email="admin@university.edu",
            password="AdminPassword123!",
            full_name="Chief Admin",
        )

        self.student = User.objects.create_user(
            email="setup.student@university.edu",
            password="TemporaryPassword123!",
            role=UserRole.STUDENT,
            full_name="Setup Student",
            enrollment_id="STU-SETUP-001",
            must_change_password=True,
            is_active=True,
        )

    def test_valid_setup_token_creates_permanent_password_and_clears_flag(self):
        token = create_setup_authorization_token(self.student)

        resp = self.client.post(
            "/api/v1/auth/setup/confirm/",
            {
                "token": token,
                "new_password": "NewPermanentPass@2026",
                "confirm_password": "NewPermanentPass@2026",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data.get("success"))

        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("NewPermanentPass@2026"))
        self.assertFalse(self.student.must_change_password)

    def test_setup_token_is_single_use_and_replay_is_rejected(self):
        token = create_setup_authorization_token(self.student)

        # First usage succeeds
        resp1 = self.client.post(
            "/api/v1/auth/setup/confirm/",
            {
                "token": token,
                "new_password": "FirstPass@2026",
                "confirm_password": "FirstPass@2026",
            },
            format="json",
        )
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Replay attempt must fail
        resp2 = self.client.post(
            "/api/v1/auth/setup/confirm/",
            {
                "token": token,
                "new_password": "SecondPass@2026",
                "confirm_password": "SecondPass@2026",
            },
            format="json",
        )
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(resp2.data.get("success"))
        token_err = str(resp2.data.get("errors", {}))
        self.assertIn("Invalid or expired account setup token", token_err)

    def test_missing_token_rejected(self):
        resp = self.client.post(
            "/api/v1/auth/setup/confirm/",
            {
                "token": "",
                "new_password": "NewPermanentPass@2026",
                "confirm_password": "NewPermanentPass@2026",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(resp.data.get("success"))

    def test_invalid_or_expired_token_rejected_safely(self):
        resp = self.client.post(
            "/api/v1/auth/setup/confirm/",
            {
                "token": "invalid-opaque-token-12345",
                "new_password": "NewPermanentPass@2026",
                "confirm_password": "NewPermanentPass@2026",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(resp.data.get("success"))
        token_err = str(resp.data.get("errors", {}))
        self.assertIn("Invalid or expired account setup token", token_err)

    def test_student_can_login_normally_after_setup(self):
        token = create_setup_authorization_token(self.student)

        resp = self.client.post(
            "/api/v1/auth/setup/confirm/",
            {
                "token": token,
                "new_password": "SecurePassword#999",
                "confirm_password": "SecurePassword#999",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Authenticate via /auth/login/
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {
                "email": "setup.student@university.edu",
                "password": "SecurePassword#999",
            },
            format="json",
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertIn("access", login_resp.data)
        self.assertEqual(login_resp.data.get("email"), "setup.student@university.edu")
        self.assertFalse(login_resp.data.get("must_change_password"))

    def test_password_mismatch_rejected(self):
        token = create_setup_authorization_token(self.student)
        resp = self.client.post(
            "/api/v1/auth/setup/confirm/",
            {
                "token": token,
                "new_password": "SecurePassword#999",
                "confirm_password": "DifferentPassword#999",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(resp.data.get("success"))

    def test_legacy_temporary_password_workflow_intact(self):
        created_user, temp_pw, _ = create_student_account(
            admin_user=self.admin,
            full_name="Legacy Student",
            email="legacy.student@university.edu",
            enrollment_id="STU-LEGACY-001",
        )
        self.assertTrue(created_user.must_change_password)
        self.assertTrue(created_user.check_password(temp_pw))
