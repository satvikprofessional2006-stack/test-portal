"""
Phase P6 Final Email UX + Onboarding Rules Verification Suite.
DHRONA Exam Portal

Verifies all 27 requirements:
 1. Setup email branding
 2. Reset email branding
 3. OTP email branding
 4. Setup email contains no temporary password
 5. Reset email contains no temporary password
 6. Setup email states permanent password creation
 7. Setup email shows correct 24-hour expiry
 8. Reset email shows actual backend expiry
 9. OTP shows actual backend expiry
10. Setup URL uses opaque token
11. Reset URL uses opaque token
12. Setup URL does not expose user_id
13. Setup URL does not expose email
14. Setup URL does not expose purpose
15. Setup URL does not expose nonce
16. Reset URL does not expose user_id
17. Reset URL does not expose email
18. Reset URL does not expose purpose
19. Existing temporary-password creation still works
20. Existing credential modal still works
21. Copy Full Credentials payload fields complete
22. must_change_password behavior remains unchanged
23. Email setup clears must_change_password
24. Email setup student can log in normally afterward
25. Setup token replay remains blocked
26. Reset token replay remains blocked
27. OTP flow remains functional
"""

from django.test import TestCase
from django.core import mail
from django.core.cache import cache
from django.template.loader import render_to_string
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User, UserRole, PasswordResetOTP, OTPPurpose
from accounts.services import (
    generate_temporary_password,
    create_student_account,
    create_setup_authorization_token,
    create_reset_authorization_token,
    confirm_account_setup,
    confirm_password_reset,
    send_student_setup_email,
    send_student_reset_email,
    create_password_reset_otp,
    verify_password_reset_otp,
)
from accounts.email_service import (
    send_account_invitation_email,
    send_password_reset_email,
    send_password_reset_otp_email,
)
from academic.models import Department, Program


class P6FinalEmailUXAndOnboardingTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []

        self.dept = Department.objects.create(name="Computer Science & Eng", code="CSE", is_active=True)
        self.prog = Program.objects.create(
            department=self.dept,
            name="B.Tech Computer Science",
            code="BTECH_CSE",
            total_semesters=8,
            is_active=True,
        )

        self.admin = User.objects.create_user(
            email="admin@dhrona.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Chief Administrator",
        )

        self.admin_client = APIClient()
        self.admin_client.force_authenticate(user=self.admin)

        self.anon_client = APIClient()

        # Create student via standard provisioning (Flow B legacy compatibility)
        self.student, self.temp_pwd, _ = create_student_account(
            admin_user=self.admin,
            email="student.dhrona@university.edu",
            full_name="Arjun Sharma",
            enrollment_id="260BTE0001",
            department_id=self.dept.id,
            program_id=self.prog.id,
            semester=1,
        )

    # 1. Setup email branding
    def test_01_setup_email_branding(self):
        context = {
            "user_name": "Arjun Sharma",
            "setup_url": "http://localhost:3000/setup-password?token=opaque_abc_123",
            "institution_name": "DHRONA Exam Portal",
            "expires_hours": 24,
        }
        html_body = render_to_string("emails/account_invitation.html", context)
        txt_body = render_to_string("emails/account_invitation.txt", context)

        self.assertIn("DHRONA Exam Portal", html_body)
        self.assertIn("University Examination &amp; Assessment Platform", html_body)
        self.assertIn("DHRONA Exam Portal", txt_body)
        self.assertIn("University Examination & Assessment Platform", txt_body)

    # 2. Reset email branding
    def test_02_reset_email_branding(self):
        context = {
            "user_name": "Arjun Sharma",
            "reset_url": "http://localhost:3000/reset-password?token=opaque_xyz_789",
            "institution_name": "DHRONA Exam Portal",
            "expires_minutes": 30,
        }
        html_body = render_to_string("emails/password_reset_link.html", context)
        txt_body = render_to_string("emails/password_reset_link.txt", context)

        self.assertIn("DHRONA Exam Portal", html_body)
        self.assertIn("University Examination &amp; Assessment Platform", html_body)
        self.assertIn("DHRONA Exam Portal", txt_body)
        self.assertIn("University Examination & Assessment Platform", txt_body)

    # 3. OTP email branding
    def test_03_otp_email_branding(self):
        context = {
            "user_name": "Arjun Sharma",
            "otp": "654321",
            "institution_name": "DHRONA Exam Portal",
            "expires_minutes": 10,
        }
        html_body = render_to_string("emails/password_reset_otp.html", context)
        txt_body = render_to_string("emails/password_reset_otp.txt", context)

        self.assertIn("DHRONA Exam Portal", html_body)
        self.assertIn("University Examination &amp; Assessment Platform", html_body)
        self.assertIn("DHRONA Exam Portal", txt_body)
        self.assertIn("University Examination & Assessment Platform", txt_body)

    # 4. Setup email contains no temporary password
    def test_04_setup_email_contains_no_temporary_password(self):
        mail.outbox = []
        send_student_setup_email(self.admin, self.student)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertNotIn("temporary_password", msg.body.lower())
        self.assertNotIn(self.temp_pwd, msg.body)
        self.assertNotIn("temporary password:", msg.body.lower())
        self.assertNotIn("no temporary passwords have been stored or issued", msg.body.lower())

    # 5. Reset email contains no temporary password
    def test_05_reset_email_contains_no_temporary_password(self):
        mail.outbox = []
        send_student_reset_email(self.admin, self.student)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertNotIn("temporary_password", msg.body.lower())
        self.assertNotIn(self.temp_pwd, msg.body)

    # 6. Setup email states permanent password creation
    def test_06_setup_email_states_permanent_password_creation(self):
        context = {
            "user_name": "Arjun Sharma",
            "setup_url": "http://localhost:3000/setup-password?token=opaque_test",
            "institution_name": "DHRONA Exam Portal",
            "expires_hours": 24,
        }
        html_body = render_to_string("emails/account_invitation.html", context)
        txt_body = render_to_string("emails/account_invitation.txt", context)

        self.assertIn("create your permanent password", html_body.lower())
        self.assertIn("create your permanent password", txt_body.lower())
        self.assertIn("no temporary password is required for this setup", html_body.lower())
        self.assertIn("no temporary password is required for this setup", txt_body.lower())

    # 7. Setup email shows correct 24-hour expiry
    def test_07_setup_email_shows_correct_24_hour_expiry(self):
        mail.outbox = []
        send_student_setup_email(self.admin, self.student)
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        self.assertIn("24 hours", body)

    # 8. Reset email shows actual backend expiry
    def test_08_reset_email_shows_actual_backend_expiry(self):
        mail.outbox = []
        send_student_reset_email(self.admin, self.student)
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        self.assertIn("30 minutes", body)

    # 9. OTP shows actual backend expiry
    def test_09_otp_shows_actual_backend_expiry(self):
        mail.outbox = []
        create_password_reset_otp(self.student, purpose=OTPPurpose.RECOVERY)
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        self.assertIn("10 minutes", body)

    # 10. Setup URL uses opaque token
    def test_10_setup_url_uses_opaque_token(self):
        raw_token = create_setup_authorization_token(self.student)
        self.assertIsInstance(raw_token, str)
        self.assertGreater(len(raw_token), 20)
        self.assertNotIn("{", raw_token)
        self.assertNotIn("}", raw_token)

    # 11. Reset URL uses opaque token
    def test_11_reset_url_uses_opaque_token(self):
        raw_token = create_reset_authorization_token(self.student)
        self.assertIsInstance(raw_token, str)
        self.assertGreater(len(raw_token), 20)
        self.assertNotIn("{", raw_token)
        self.assertNotIn("}", raw_token)

    # 12. Setup URL does not expose user_id
    def test_12_setup_url_does_not_expose_user_id(self):
        mail.outbox = []
        send_student_setup_email(self.admin, self.student)
        body = mail.outbox[0].body
        self.assertNotIn('"user_id"', body)
        self.assertNotIn("user_id=", body)

    # 13. Setup URL does not expose email
    def test_13_setup_url_does_not_expose_email(self):
        mail.outbox = []
        send_student_setup_email(self.admin, self.student)
        body = mail.outbox[0].body
        # The URL query params should not contain email=
        self.assertNotIn("email=", body)
        self.assertNotIn('"email"', body)

    # 14. Setup URL does not expose purpose
    def test_14_setup_url_does_not_expose_purpose(self):
        mail.outbox = []
        send_student_setup_email(self.admin, self.student)
        body = mail.outbox[0].body
        self.assertNotIn('"purpose"', body)
        self.assertNotIn("purpose=", body)

    # 15. Setup URL does not expose nonce
    def test_15_setup_url_does_not_expose_nonce(self):
        mail.outbox = []
        send_student_setup_email(self.admin, self.student)
        body = mail.outbox[0].body
        self.assertNotIn('"nonce"', body)
        self.assertNotIn("nonce=", body)

    # 16. Reset URL does not expose user_id
    def test_16_reset_url_does_not_expose_user_id(self):
        mail.outbox = []
        send_student_reset_email(self.admin, self.student)
        body = mail.outbox[0].body
        self.assertNotIn('"user_id"', body)
        self.assertNotIn("user_id=", body)

    # 17. Reset URL does not expose email
    def test_17_reset_url_does_not_expose_email(self):
        mail.outbox = []
        send_student_reset_email(self.admin, self.student)
        body = mail.outbox[0].body
        self.assertNotIn("email=", body)
        self.assertNotIn('"email"', body)

    # 18. Reset URL does not expose purpose
    def test_18_reset_url_does_not_expose_purpose(self):
        mail.outbox = []
        send_student_reset_email(self.admin, self.student)
        body = mail.outbox[0].body
        self.assertNotIn('"purpose"', body)
        self.assertNotIn("purpose=", body)

    # 19. Existing temporary-password creation still works
    def test_19_existing_temporary_password_creation_still_works(self):
        temp_pwd = generate_temporary_password(12)
        self.assertGreaterEqual(len(temp_pwd), 12)
        stu, pwd, enr = create_student_account(
            admin_user=self.admin,
            email="flowb_student@university.edu",
            full_name="Flow B Student",
            enrollment_id="260BTE0002",
        )
        self.assertEqual(len(pwd), 12)
        self.assertTrue(stu.check_password(pwd))
        self.assertTrue(stu.must_change_password)

    # 20. Existing credential modal still works
    def test_20_existing_credential_modal_still_works(self):
        resp = self.admin_client.post("/api/v1/auth/students/", {
            "full_name": "Modal Student",
            "email": "modal_student@university.edu",
            "enrollment_id": "260BTE0003",
            "department_id": self.dept.id,
            "program_id": self.prog.id,
            "semester": 1,
        })
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.json()["data"]
        self.assertIn("temporary_password", data)
        self.assertIsNotNone(data["temporary_password"])

    # 21. Copy Full Credentials still works
    def test_21_copy_full_credentials_still_works(self):
        resp = self.admin_client.post("/api/v1/auth/students/", {
            "full_name": "Copy Student",
            "email": "copy_student@university.edu",
            "enrollment_id": "260BTE0004",
            "department_id": self.dept.id,
            "program_id": self.prog.id,
            "semester": 1,
        })
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.json()["data"]
        # Required modal fields: Full Name, Login Email, Internal ID, Enrollment ID, Temporary Password
        self.assertIn("full_name", data)
        self.assertIn("email", data)
        self.assertIn("internal_id", data)
        self.assertIn("enrollment_id", data)
        self.assertIn("temporary_password", data)

    # 22. must_change_password behavior remains unchanged
    def test_22_must_change_password_behavior_remains_unchanged(self):
        # When logging in with temporary password, must_change_password is true
        resp = self.anon_client.post("/api/v1/auth/login/", {
            "email": self.student.email,
            "password": self.temp_pwd,
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertTrue(data.get("must_change_password", False) or data["data"].get("must_change_password", False))

    # 23. Email setup clears must_change_password
    def test_23_email_setup_clears_must_change_password(self):
        self.assertTrue(self.student.must_change_password)
        token = create_setup_authorization_token(self.student)
        new_pwd = "PermanentSecurePwd999!"
        confirm_account_setup(token, new_pwd)

        self.student.refresh_from_db()
        self.assertFalse(self.student.must_change_password)
        self.assertTrue(self.student.check_password(new_pwd))

    # 24. Email setup student can log in normally afterward
    def test_24_email_setup_student_can_log_in_normally_afterward(self):
        token = create_setup_authorization_token(self.student)
        new_pwd = "NormalLoginPassword888!"
        confirm_account_setup(token, new_pwd)

        login_resp = self.anon_client.post("/api/v1/auth/login/", {
            "email": self.student.email,
            "password": new_pwd,
        })
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        data = login_resp.json()
        user_data = data.get("data", data)
        self.assertFalse(user_data.get("must_change_password", True))

    # 25. Setup token replay remains blocked
    def test_25_setup_token_replay_remains_blocked(self):
        token = create_setup_authorization_token(self.student)
        resp1 = self.anon_client.post("/api/v1/auth/setup/confirm/", {
            "token": token,
            "new_password": "NewPermanentPwd123!",
        })
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Replay attempt fails immediately
        resp2 = self.anon_client.post("/api/v1/auth/setup/confirm/", {
            "token": token,
            "new_password": "ReplayPermanentPwd456!",
        })
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)

    # 26. Reset token replay remains blocked
    def test_26_reset_token_replay_remains_blocked(self):
        token = create_reset_authorization_token(self.student)
        resp1 = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": token,
            "new_password": "ResetPassword123!",
        })
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Replay attempt fails immediately
        resp2 = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": token,
            "new_password": "ReplayResetPassword456!",
        })
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)

    # 27. OTP flow remains functional
    def test_27_otp_flow_remains_functional(self):
        mail.outbox = []
        # Request OTP
        req_resp = self.anon_client.post("/api/v1/auth/password-reset/otp/request/", {
            "email": self.student.email,
        })
        self.assertEqual(req_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        otp_record = PasswordResetOTP.objects.filter(user=self.student, is_used=False).latest("created_at")

        # We extract OTP from mock cache or verify via API using the known OTP
        # To test verification cleanly without brute forcing, use service verify
        # or grab the OTP sent in outbox body
        import re
        body = mail.outbox[0].body
        otp_match = re.search(r"\b(\d{6})\b", body)
        self.assertIsNotNone(otp_match)
        raw_otp = otp_match.group(1)

        verify_resp = self.anon_client.post("/api/v1/auth/password-reset/otp/verify/", {
            "email": self.student.email,
            "code": raw_otp,
        })
        self.assertEqual(verify_resp.status_code, status.HTTP_200_OK)
        res_data = verify_resp.json()
        reset_token = res_data.get("reset_token") or res_data.get("data", {}).get("reset_token")
        self.assertIsNotNone(reset_token)
        self.assertNotIn("{", reset_token)

        # Confirm password reset with the opaque token
        new_pwd = "OtpResetSuccessPwd999!"
        confirm_resp = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": reset_token,
            "new_password": new_pwd,
        })
        self.assertEqual(confirm_resp.status_code, status.HTTP_200_OK)

        # Login with newly established password
        login_resp = self.anon_client.post("/api/v1/auth/login/", {
            "email": self.student.email,
            "password": new_pwd,
        })
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
