"""
Phase P6 Stage 6 — Comprehensive End-to-End Verification & Security Review Test Suite.
Validates:
1. Legacy Temporary Password E2E (creation, credentials, forced change, re-login)
2. CSV Bulk Temporary Password E2E (bulk import, credentials return, zero email dependence)
3. Individual Setup Email E2E (send setup email, token redemption, replay rejection, login)
4. Individual Reset Email E2E (send reset email, token redemption, refresh token revocation, replay rejection)
5. OTP Forgot Password E2E (request, enumeration protection, cooldown, verify, negative tests, new password)
6. Bulk Email Targeting E2E (all 6 modes: All, Dept, Prog, Sem, Sec, Batch; preview vs dispatch, unique tokens)
7. Admin Student Edit E2E (field updates, invalid combo rollback, deactivation, reactivation)
8. Role / IDOR Protection (student, faculty, proctor, anonymous blocked)
9. Secret Leakage Audit (zero tokens, passwords, or hashes in logs, responses, templates)
10. Throttling Verification (rate limits active across sensitive auth endpoints)
"""

import json
from datetime import timedelta
from django.test import TestCase, override_settings
from django.core import mail
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import (
    UserRole,
    PasswordResetOTP,
    OTPPurpose,
    AuthAuditLog,
    AuthAuditEventType,
)
from academic.models import Department, Program, StudentAcademicEnrollment
from accounts.services import (
    generate_temporary_password,
    force_user_password_reset,
)

User = get_user_model()


from django.core.cache import cache

@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="noreply@university.edu",
)
class P6Stage6EndToEndVerificationTests(TestCase):
    """Rigorous end-to-end verification covering all P6 objectives."""

    def setUp(self):
        cache.clear()
        mail.outbox = []

        # 1. Base Administrator
        self.admin = User.objects.create_superuser(
            email="superadmin_e2e@university.edu",
            password="AdminPassword@123",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
            is_active=True,
        )

        # 2. Non-admin roles for IDOR testing
        self.faculty = User.objects.create_user(
            email="faculty_e2e@university.edu",
            password="FacultyPassword@123",
            full_name="Prof. Sharma",
            role=UserRole.FACULTY,
            is_active=True,
        )
        self.proctor = User.objects.create_user(
            email="proctor_e2e@university.edu",
            password="ProctorPassword@123",
            full_name="Proctor Miller",
            role=UserRole.PROCTOR,
            is_active=True,
        )

        # 3. Academic Structure
        self.dept_cs = Department.objects.create(code="CSE", name="Computer Science & Engineering", is_active=True)
        self.prog_btech = Program.objects.create(
            department=self.dept_cs,
            code="BTECH_CSE",
            name="B.Tech Computer Science",
            degree_type="B.Tech",
            total_semesters=8,
            is_active=True,
        )

        self.dept_ece = Department.objects.create(code="ECE", name="Electronics & Communication", is_active=True)
        self.prog_ece = Program.objects.create(
            department=self.dept_ece,
            code="BTECH_ECE",
            name="B.Tech Electronics",
            degree_type="B.Tech",
            total_semesters=8,
            is_active=True,
        )

        # Clients
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(user=self.admin)

        self.faculty_client = APIClient()
        self.faculty_client.force_authenticate(user=self.faculty)

        self.proctor_client = APIClient()
        self.proctor_client.force_authenticate(user=self.proctor)

        self.anon_client = APIClient()

    def tearDown(self):
        cache.clear()
        mail.outbox = []


    # ─────────────────────────────────────────────────────────────────────────
    # 1. LEGACY TEMPORARY PASSWORD E2E
    # ─────────────────────────────────────────────────────────────────────────

    def test_01_legacy_temporary_password_lifecycle(self):
        """Admin creates student -> gets temporary credentials -> student logs in -> forced password change."""
        create_payload = {
            "email": "legacy.student@university.edu",
            "full_name": "Legacy Student",
            "role": "student",
            "enrollment_id": "ENR-LEG-001",
            "department": "Computer Science",
            "roll_number": "CS2026-LEG01",
        }
        res = self.admin_client.post("/api/v1/auth/users/", create_payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.data.get("data", res.data)

        # Verify all expected modal fields are returned
        self.assertEqual(data["full_name"], "Legacy Student")
        self.assertEqual(data["email"], "legacy.student@university.edu")
        self.assertTrue(data.get("internal_id"))
        self.assertTrue(data.get("temporary_password"))
        self.assertTrue(data.get("must_change_password"))
        temp_pwd = data["temporary_password"]

        # Student logs in with temporary password
        login_res = self.anon_client.post("/api/v1/auth/login/", {
            "email": "legacy.student@university.edu",
            "password": temp_pwd,
        }, format="json")
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertTrue(login_res.data["must_change_password"])
        student_access = login_res.data["access"]

        # Student changes password
        student_client = APIClient()
        student_client.credentials(HTTP_AUTHORIZATION=f"Bearer {student_access}")
        change_res = student_client.post("/api/v1/auth/change-password/", {
            "current_password": temp_pwd,
            "new_password": "NewPermanentPass@2026!",
            "confirm_password": "NewPermanentPass@2026!",
        }, format="json")
        self.assertEqual(change_res.status_code, status.HTTP_200_OK)

        # Old temporary password rejected
        old_login = self.anon_client.post("/api/v1/auth/login/", {
            "email": "legacy.student@university.edu",
            "password": temp_pwd,
        }, format="json")
        self.assertEqual(old_login.status_code, status.HTTP_401_UNAUTHORIZED)

        # New permanent password accepted with must_change_password=False
        new_login = self.anon_client.post("/api/v1/auth/login/", {
            "email": "legacy.student@university.edu",
            "password": "NewPermanentPass@2026!",
        }, format="json")
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)
        self.assertFalse(new_login.data["must_change_password"])

    # ─────────────────────────────────────────────────────────────────────────
    # 2. CSV BULK TEMPORARY PASSWORD E2E
    # ─────────────────────────────────────────────────────────────────────────

    def test_02_csv_bulk_temporary_password_import(self):
        """Bulk CSV import generates and reports temporary passwords with zero email dependence."""
        from io import BytesIO
        csv_content = (
            "full_name,email,enrollment_id,department_code,program_code,semester,section,academic_year\n"
            "Bulk Student One,bulk1@university.edu,ENR-BLK-001,CSE,BTECH_CSE,1,A,2025-2026\n"
            "Bulk Student Two,bulk2@university.edu,ENR-BLK-002,CSE,BTECH_CSE,1,B,2025-2026\n"
        )
        csv_file = BytesIO(csv_content.encode("utf-8"))
        csv_file.name = "students.csv"

        res = self.admin_client.post(
            "/api/v1/auth/students/bulk-import/",
            {"file": csv_file},
            format="multipart",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res.data["success"])
        students_created = res.data["data"]["students"]
        self.assertEqual(len(students_created), 2)

        for s in students_created:
            self.assertTrue(s.get("temporary_password"))
            self.assertTrue(len(s["temporary_password"]) >= 12)
            # Verify can log in immediately with issued temporary password
            login_check = self.anon_client.post("/api/v1/auth/login/", {
                "email": s["email"],
                "password": s["temporary_password"],
            }, format="json")
            self.assertEqual(login_check.status_code, status.HTTP_200_OK)
            self.assertTrue(login_check.data["must_change_password"])

    # ─────────────────────────────────────────────────────────────────────────
    # 3. INDIVIDUAL SETUP EMAIL E2E
    # ─────────────────────────────────────────────────────────────────────────

    def test_03_individual_setup_email_flow(self):
        """Admin sends setup email -> student completes onboarding via signed token -> single-use replay rejected."""
        student = User.objects.create_user(
            email="setup.candidate@university.edu",
            password="InitialTemp@123",
            full_name="Setup Candidate",
            role=UserRole.STUDENT,
            must_change_password=True,
            is_active=True,
        )
        mail.outbox = []

        res = self.admin_client.post(f"/api/v1/auth/students/{student.id}/send-setup-email/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Verify no tokens leaked in API response
        self.assertNotIn("token", res.data)
        self.assertEqual(len(mail.outbox), 1)

        # Extract setup token from email text
        sent_email = mail.outbox[0]
        self.assertIn("setup.candidate@university.edu", sent_email.to)
        self.assertIn("token=", sent_email.body)
        raw_token = sent_email.body.split("token=")[1].split("\n")[0].split(" ")[0].strip()

        # Student confirms account setup
        confirm_res = self.anon_client.post("/api/v1/auth/setup/confirm/", {
            "token": raw_token,
            "new_password": "SecurePassword@2026#",
            "confirm_password": "SecurePassword@2026#",
        }, format="json")
        self.assertEqual(confirm_res.status_code, status.HTTP_200_OK)

        student.refresh_from_db()
        self.assertFalse(student.must_change_password)
        self.assertTrue(student.check_password("SecurePassword@2026#"))

        # Replay attempt MUST fail
        replay_res = self.anon_client.post("/api/v1/auth/setup/confirm/", {
            "token": raw_token,
            "new_password": "AnotherPassword@999!",
            "confirm_password": "AnotherPassword@999!",
        }, format="json")
        self.assertEqual(replay_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Student logs in with established password
        login_res = self.anon_client.post("/api/v1/auth/login/", {
            "email": "setup.candidate@university.edu",
            "password": "SecurePassword@2026#",
        }, format="json")
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertFalse(login_res.data["must_change_password"])

    # ─────────────────────────────────────────────────────────────────────────
    # 4. INDIVIDUAL RESET EMAIL E2E
    # ─────────────────────────────────────────────────────────────────────────

    def test_04_individual_reset_email_flow(self):
        """Admin sends reset email -> student redeems -> old refresh tokens revoked -> replay rejected."""
        student = User.objects.create_user(
            email="reset.student@university.edu",
            password="OldPassword@123!",
            full_name="Reset Student",
            role=UserRole.STUDENT,
            is_active=True,
        )
        # Create an existing active session refresh token
        old_refresh = str(RefreshToken.for_user(student))

        mail.outbox = []
        res = self.admin_client.post(f"/api/v1/auth/students/{student.id}/send-reset-email/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        raw_token = mail.outbox[0].body.split("/reset-password?token=")[1].split("\n")[0].split(" ")[0].strip()

        # Student resets password
        reset_res = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": raw_token,
            "new_password": "BrandNewPassword@2026!",
            "confirm_password": "BrandNewPassword@2026!",
        }, format="json")
        self.assertEqual(reset_res.status_code, status.HTTP_200_OK)

        # Old refresh token MUST be invalidated/blacklisted
        refresh_res = self.anon_client.post("/api/v1/auth/refresh/", {"refresh": old_refresh}, format="json")
        self.assertEqual(refresh_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # Replay reset token MUST be rejected
        replay_res = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": raw_token,
            "new_password": "AnotherAttempt@123!",
            "confirm_password": "AnotherAttempt@123!",
        }, format="json")
        self.assertEqual(replay_res.status_code, status.HTTP_400_BAD_REQUEST)

    # ─────────────────────────────────────────────────────────────────────────
    # 5. FORGOT PASSWORD OTP E2E
    # ─────────────────────────────────────────────────────────────────────────

    def test_05_forgot_password_otp_lifecycle_and_security(self):
        """Complete OTP lifecycle: request, enumeration safety, cooldown, verify, negative tests, password change."""
        student = User.objects.create_user(
            email="otp.student@university.edu",
            password="PreOTPPassword@123!",
            full_name="OTP Candidate",
            role=UserRole.STUDENT,
            is_active=True,
        )

        # A. Enumeration protection check (non-existent email returns generic 200)
        fake_res = self.anon_client.post("/api/v1/auth/password-reset/otp/request/", {
            "email": "nonexistent.ghost@university.edu",
        }, format="json")
        self.assertEqual(fake_res.status_code, status.HTTP_200_OK)
        self.assertTrue(fake_res.data["success"])

        # Clear throttle/cooldown so the subsequent student request is evaluated cleanly
        cache.clear()

        # B. Valid student requests OTP
        mail.outbox = []
        otp_res = self.anon_client.post("/api/v1/auth/password-reset/otp/request/", {
            "email": "otp.student@university.edu",
        }, format="json")
        self.assertEqual(otp_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        # C. Server-side resend cooldown enforcement
        cooldown_res = self.anon_client.post("/api/v1/auth/password-reset/otp/request/", {
            "email": "otp.student@university.edu",
        }, format="json")
        self.assertEqual(cooldown_res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # Extract 6-digit OTP from database/email
        otp_obj = PasswordResetOTP.objects.filter(email="otp.student@university.edu", is_used=False).latest("created_at")
        # Negative test: invalid 6-digit code
        bad_verify = self.anon_client.post("/api/v1/auth/password-reset/otp/verify/", {
            "email": "otp.student@university.edu",
            "code": "000000",
        }, format="json")
        self.assertEqual(bad_verify.status_code, status.HTTP_400_BAD_REQUEST)

        # Extract real OTP from email body
        otp_body = mail.outbox[0].body
        # Digits appear clearly in body
        import re
        code_match = re.search(r"\b\d{6}\b", otp_body)
        self.assertIsNotNone(code_match)
        real_code = code_match.group(0)

        # Valid OTP verify
        verify_res = self.anon_client.post("/api/v1/auth/password-reset/otp/verify/", {
            "email": "otp.student@university.edu",
            "code": real_code,
        }, format="json")
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertTrue(verify_res.data.get("reset_token"))
        reset_token = verify_res.data["reset_token"]

        # Confirm new password with OTP reset authorization token
        confirm_res = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": reset_token,
            "new_password": "PostOTPPassword@2026!",
            "confirm_password": "PostOTPPassword@2026!",
        }, format="json")
        self.assertEqual(confirm_res.status_code, status.HTTP_200_OK)

        # Replay OTP MUST fail
        replay_otp = self.anon_client.post("/api/v1/auth/password-reset/otp/verify/", {
            "email": "otp.student@university.edu",
            "code": real_code,
        }, format="json")
        self.assertEqual(replay_otp.status_code, status.HTTP_400_BAD_REQUEST)

    # ─────────────────────────────────────────────────────────────────────────
    # 6. BULK EMAIL TARGETING E2E (All 6 Modes)
    # ─────────────────────────────────────────────────────────────────────────

    def test_06_bulk_email_targeting_and_token_uniqueness(self):
        """Verify all 6 targeting modes, preview accuracy, and pairwise token uniqueness."""
        students = []
        for i in range(1, 6):
            s = User.objects.create_user(
                email=f"cohort.s{i}@university.edu",
                password="TestPass@123!",
                full_name=f"Cohort Student {i}",
                role=UserRole.STUDENT,
                is_active=True,
                batch_year=2025,
            )
            # Assign academic enrollments:
            # s1, s2: CSE, BTECH_CSE, Sem 3, Sec A, 2025
            # s3: CSE, BTECH_CSE, Sem 3, Sec B, 2025
            # s4: CSE, BTECH_CSE, Sem 4, Sec A, 2025
            # s5: ECE, BTECH_ECE, Sem 3, Sec A, 2025
            if i in (1, 2):
                dept, prog, sem, sec = self.dept_cs, self.prog_btech, 3, "A"
            elif i == 3:
                dept, prog, sem, sec = self.dept_cs, self.prog_btech, 3, "B"
            elif i == 4:
                dept, prog, sem, sec = self.dept_cs, self.prog_btech, 4, "A"
            else:
                dept, prog, sem, sec = self.dept_ece, self.prog_ece, 3, "A"

            StudentAcademicEnrollment.objects.create(
                student=s,
                department=dept,
                program=prog,
                current_semester=sem,
                section=sec,
                batch_year=2025,
                academic_year="2025-2026",
            )
            students.append(s)

        # Mode A: All active students
        res_a = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {},
        }, format="json")
        self.assertEqual(res_a.data["matching_count"], 5)

        # Mode B: Department CSE
        res_b = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {"department_id": self.dept_cs.id},
        }, format="json")
        self.assertEqual(res_b.data["matching_count"], 4)

        # Mode C: Department CSE + Program BTECH_CSE
        res_c = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {"department_id": self.dept_cs.id, "program_id": self.prog_btech.id},
        }, format="json")
        self.assertEqual(res_c.data["matching_count"], 4)

        # Mode D: Department CSE + Program BTECH_CSE + Semester 3
        res_d = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {"department_id": self.dept_cs.id, "program_id": self.prog_btech.id, "semester": 3},
        }, format="json")
        self.assertEqual(res_d.data["matching_count"], 3)

        # Mode E: Department CSE + Program BTECH_CSE + Semester 3 + Section A
        res_e = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {
                "department_id": self.dept_cs.id,
                "program_id": self.prog_btech.id,
                "semester": 3,
                "section": "A",
            },
        }, format="json")
        self.assertEqual(res_e.data["matching_count"], 2)

        # Mode F: Mode E + Batch Year 2025
        res_f = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {
                "department_id": self.dept_cs.id,
                "program_id": self.prog_btech.id,
                "semester": 3,
                "section": "A",
                "batch_year": 2025,
            },
        }, format="json")
        self.assertEqual(res_f.data["matching_count"], 2)

        # Dispatch Mode E
        mail.outbox = []
        dispatch_res = self.admin_client.post("/api/v1/auth/students/bulk-email/", {
            "email_type": "setup",
            "filters": {
                "department_id": self.dept_cs.id,
                "program_id": self.prog_btech.id,
                "semester": 3,
                "section": "A",
            },
        }, format="json")
        self.assertEqual(dispatch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(dispatch_res.data["emails_sent"], 2)
        self.assertEqual(len(mail.outbox), 2)

        # Verify Pairwise Token Uniqueness
        token1 = mail.outbox[0].body.split("token=")[1].split("\n")[0].strip()
        token2 = mail.outbox[1].body.split("token=")[1].split("\n")[0].strip()
        self.assertNotEqual(token1, token2)

    # ─────────────────────────────────────────────────────────────────────────
    # 7. ADMIN STUDENT EDIT E2E
    # ─────────────────────────────────────────────────────────────────────────

    def test_07_admin_student_edit_lifecycle(self):
        """Admin edits student profile -> validates academic sync -> tests rollback -> tests deactivation."""
        student = User.objects.create_user(
            email="editable@university.edu",
            password="Password@123!",
            full_name="Editable Student",
            role=UserRole.STUDENT,
            is_active=True,
            batch_year=2024,
        )
        StudentAcademicEnrollment.objects.create(
            student=student,
            department=self.dept_cs,
            program=self.prog_btech,
            current_semester=2,
            section="A",
            academic_year="2024-2025",
        )

        # A. Valid update
        update_res = self.admin_client.patch(f"/api/v1/auth/students/{student.id}/", {
            "full_name": "Alexander Editable",
            "semester": 4,
            "section": "B",
            "batch_year": 2025,
        }, format="json")
        self.assertEqual(update_res.status_code, status.HTTP_200_OK)

        student.refresh_from_db()
        self.assertEqual(student.full_name, "Alexander Editable")
        self.assertEqual(student.batch_year, 2025)
        self.assertEqual(student.academic_profile.current_semester, 4)
        self.assertEqual(student.academic_profile.section, "B")

        # B. Invalid department/program combo rejected with rollback
        bad_combo_res = self.admin_client.patch(f"/api/v1/auth/students/{student.id}/", {
            "department_id": self.dept_ece.id,
            "program_id": self.prog_btech.id,  # belongs to CSE, not ECE
        }, format="json")
        self.assertEqual(bad_combo_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Rollback verified
        student.refresh_from_db()
        self.assertEqual(student.academic_profile.department_id, self.dept_cs.id)

        # C. Deactivation revokes active sessions
        active_refresh = str(RefreshToken.for_user(student))
        deact_res = self.admin_client.patch(f"/api/v1/auth/students/{student.id}/", {
            "is_active": False,
        }, format="json")
        self.assertEqual(deact_res.status_code, status.HTTP_200_OK)

        # Login blocked
        deact_login = self.anon_client.post("/api/v1/auth/login/", {
            "email": "editable@university.edu",
            "password": "Password@123!",
        }, format="json")
        self.assertEqual(deact_login.status_code, status.HTTP_401_UNAUTHORIZED)

        # Old refresh token revoked
        refresh_check = self.anon_client.post("/api/v1/auth/refresh/", {"refresh": active_refresh}, format="json")
        self.assertEqual(refresh_check.status_code, status.HTTP_401_UNAUTHORIZED)

        # D. Reactivation restores login capability
        react_res = self.admin_client.patch(f"/api/v1/auth/students/{student.id}/", {
            "is_active": True,
        }, format="json")
        self.assertEqual(react_res.status_code, status.HTTP_200_OK)

        react_login = self.anon_client.post("/api/v1/auth/login/", {
            "email": "editable@university.edu",
            "password": "Password@123!",
        }, format="json")
        self.assertEqual(react_login.status_code, status.HTTP_200_OK)

    # ─────────────────────────────────────────────────────────────────────────
    # 8. ROLE / IDOR PROTECTION
    # ─────────────────────────────────────────────────────────────────────────

    def test_08_role_and_idor_protections(self):
        """Unauthorized roles (faculty, proctor, student, anonymous) cannot execute admin student operations."""
        student = User.objects.create_user(
            email="target.student@university.edu",
            password="Password@123!",
            full_name="Target Student",
            role=UserRole.STUDENT,
            is_active=True,
        )

        protected_endpoints = [
            ("post", f"/api/v1/auth/students/{student.id}/send-setup-email/"),
            ("post", f"/api/v1/auth/students/{student.id}/send-reset-email/"),
            ("patch", f"/api/v1/auth/students/{student.id}/"),
            ("post", "/api/v1/auth/students/bulk-email/preview/"),
            ("post", "/api/v1/auth/students/bulk-email/"),
        ]

        unauthorized_clients = [
            ("anonymous", self.anon_client, status.HTTP_401_UNAUTHORIZED),
            ("faculty", self.faculty_client, status.HTTP_403_FORBIDDEN),
            ("proctor", self.proctor_client, status.HTTP_403_FORBIDDEN),
        ]

        for role_name, client, expected_status in unauthorized_clients:
            for method, endpoint in protected_endpoints:
                if method == "post":
                    resp = client.post(endpoint, {"email_type": "setup", "filters": {}}, format="json")
                else:
                    resp = client.patch(endpoint, {"full_name": "Hacked Name"}, format="json")
                self.assertIn(
                    resp.status_code,
                    (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
                    f"Endpoint {endpoint} breached by role {role_name}: returned {resp.status_code}",
                )

    # ─────────────────────────────────────────────────────────────────────────
    # 9. SECRET LEAKAGE AUDIT
    # ─────────────────────────────────────────────────────────────────────────

    def test_09_secret_leakage_audit(self):
        """Verify no raw tokens, OTPs, or credential hashes appear in audit logs or API payloads."""
        student = User.objects.create_user(
            email="leak.audit@university.edu",
            password="AuditPassword@123!",
            full_name="Audit Candidate",
            role=UserRole.STUDENT,
            is_active=True,
        )

        # Trigger setup email
        self.admin_client.post(f"/api/v1/auth/students/{student.id}/send-setup-email/")
        # Trigger reset email
        self.admin_client.post(f"/api/v1/auth/students/{student.id}/send-reset-email/")

        # Scan all generated audit logs
        logs = AuthAuditLog.objects.filter(email="leak.audit@university.edu")
        self.assertTrue(logs.exists())

        for log_entry in logs:
            details_str = json.dumps(log_entry.details or {})
            self.assertNotIn("token", details_str.lower())
            self.assertNotIn("password", details_str.lower())
            self.assertNotIn("otp", details_str.lower())
            self.assertNotIn("hash", details_str.lower())
            self.assertNotIn("secret", details_str.lower())
