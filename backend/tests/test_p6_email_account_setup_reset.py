"""
Phase P6 Stage 4 — Email Account Setup + Admin Reset + Filtered Bulk Email Test Suite.

Verifies:
INDIVIDUAL:
 1. Admin can send setup email.
 2. Admin can send reset email.
 3. Student target validation (non-student rejected; 404 for missing).
 4. Non-admin denied (student, faculty, proctor, unauthenticated).
 5. Missing/invalid email handled safely.
 6. Setup token is unique.
 7. Reset token is unique.
 8. Token expiry works.
 9. Token single-use works.
10. Token is bound to correct account.
11. Raw token never appears in API response.
12. Raw token never appears in logs.

BULK:
13. All-student filtering works.
14. Department filtering works.
15. Program filtering works.
16. Department + program filtering works.
17. Semester filtering works.
18. Section filtering works.
19. Batch-year filtering works.
20. Combined filters use AND logic.
21. Program/department mismatch is rejected.
22. Invalid filter is rejected.
23. Preview count matches actual target set.
24. Bulk setup sends independent tokens per student.
25. Bulk reset sends independent tokens per student.
26. Faculty/admin/proctor accounts are excluded.
27. Students without valid email are handled safely.
28. No common/shared token exists between students.
29. Bulk endpoint is admin-only.
30. Invalid bulk request does not partially dispatch.

LEGACY COMPATIBILITY:
31. Individual temporary-password creation still works.
32. Bulk CSV temporary-password behavior still works.
33. Admin force-password-reset temporary-password behavior still works.
34. Existing temporary-password tests remain valid.
"""

from datetime import timedelta
import json
import re
from unittest.mock import patch

from django.test import TestCase
from django.core.cache import cache
from django.core import mail
from django.utils import timezone
from django.db import connections
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import (
    User,
    UserRole,
    AuthAuditLog,
    AuthAuditEventType,
    OTPPurpose,
)
from accounts.services import (
    generate_temporary_password,
    create_student_account,
    force_user_password_reset,
    confirm_password_reset,
    create_setup_authorization_token,
    create_reset_authorization_token,
    confirm_account_setup,
    send_student_setup_email,
    send_student_reset_email,
    validate_bulk_email_filters,
    get_bulk_email_targets,
    dispatch_bulk_student_emails,
)
from academic.models import Department, Program, StudentAcademicEnrollment


class P6EmailSetupResetTests(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []

        # Setup Academic Entities
        self.dept_cs = Department.objects.create(name="Computer Science & Eng", code="CSE", is_active=True)
        self.dept_ece = Department.objects.create(name="Electronics & Comm Eng", code="ECE", is_active=True)

        self.prog_btech_cs = Program.objects.create(
            department=self.dept_cs,
            name="B.Tech Computer Science",
            code="BTECH_CSE",
            total_semesters=8,
            is_active=True,
        )
        self.prog_mtech_cs = Program.objects.create(
            department=self.dept_cs,
            name="M.Tech Computer Science",
            code="MTECH_CSE",
            total_semesters=4,
            is_active=True,
        )
        self.prog_btech_ece = Program.objects.create(
            department=self.dept_ece,
            name="B.Tech Electronics",
            code="BTECH_ECE",
            total_semesters=8,
            is_active=True,
        )

        # Users
        self.admin = User.objects.create_user(
            email="admin@university.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Chief Admin",
            is_active=True,
        )
        self.faculty = User.objects.create_user(
            email="faculty@university.edu",
            password="FacultyPassword123!",
            role=UserRole.FACULTY,
            full_name="Prof Faculty",
            is_active=True,
        )
        self.proctor = User.objects.create_user(
            email="proctor@university.edu",
            password="ProctorPassword123!",
            role=UserRole.PROCTOR,
            full_name="Exam Proctor",
            is_active=True,
        )
        self.student1 = User.objects.create_user(
            email="student1@university.edu",
            password="Student1Password123!",
            role=UserRole.STUDENT,
            full_name="Student One",
            enrollment_id="ENR-2026-0001",
            is_active=True,
        )
        self.enr1 = StudentAcademicEnrollment.objects.create(
            student=self.student1,
            department=self.dept_cs,
            program=self.prog_btech_cs,
            current_semester=3,
            section="A",
            batch_year=2026,
            is_active=True,
        )

        self.student2 = User.objects.create_user(
            email="student2@university.edu",
            password="Student2Password123!",
            role=UserRole.STUDENT,
            full_name="Student Two",
            enrollment_id="ENR-2026-0002",
            is_active=True,
        )
        self.enr2 = StudentAcademicEnrollment.objects.create(
            student=self.student2,
            department=self.dept_cs,
            program=self.prog_btech_cs,
            current_semester=3,
            section="B",
            batch_year=2026,
            is_active=True,
        )

        self.student3 = User.objects.create_user(
            email="student3@university.edu",
            password="Student3Password123!",
            role=UserRole.STUDENT,
            full_name="Student Three",
            enrollment_id="ENR-2026-0003",
            is_active=True,
        )
        self.enr3 = StudentAcademicEnrollment.objects.create(
            student=self.student3,
            department=self.dept_ece,
            program=self.prog_btech_ece,
            current_semester=5,
            section="A",
            batch_year=2025,
            is_active=True,
        )

        # Clients
        self.admin_client = APIClient()
        self.admin_client.force_authenticate(user=self.admin)

        self.student_client = APIClient()
        self.student_client.force_authenticate(user=self.student1)

        self.faculty_client = APIClient()
        self.faculty_client.force_authenticate(user=self.faculty)

        self.proctor_client = APIClient()
        self.proctor_client.force_authenticate(user=self.proctor)

        self.anon_client = APIClient()

    def tearDown(self):
        cache.clear()
        mail.outbox = []

    # ──────────────────────────────────────────────────────────────────────────
    # INDIVIDUAL TESTS (1 - 12)
    # ──────────────────────────────────────────────────────────────────────────

    def test_01_admin_can_send_setup_email(self):
        """Admin can trigger an account setup email for a student."""
        resp = self.admin_client.post(f"/api/v1/auth/students/{self.student1.id}/send-setup-email/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("message", resp.json())
        self.assertIn("setup instructions", resp.json()["message"].lower())

        # Email was dispatched
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, [self.student1.email])
        self.assertIn("Account Setup", sent.subject)
        self.assertIn("DHRONA Exam Portal", sent.subject)
        self.assertIn("/setup-password?token=", sent.body)
        # Opaque token verification: visible URL does not expose user_id, purpose, nonce
        self.assertNotIn('"user_id"', sent.body)
        self.assertNotIn('"purpose"', sent.body)
        self.assertNotIn('"nonce"', sent.body)

    def test_02_admin_can_send_reset_email(self):
        """Admin can trigger a password reset email for a student."""
        resp = self.admin_client.post(f"/api/v1/auth/students/{self.student1.id}/send-reset-email/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("message", resp.json())
        self.assertIn("reset instructions", resp.json()["message"].lower())

        # Email was dispatched
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, [self.student1.email])
        self.assertIn("Password Reset", sent.subject)
        self.assertIn("DHRONA Exam Portal", sent.subject)
        self.assertIn("/reset-password?token=", sent.body)
        # Opaque token verification: visible URL does not expose user_id, purpose, nonce
        self.assertNotIn('"user_id"', sent.body)
        self.assertNotIn('"purpose"', sent.body)
        self.assertNotIn('"nonce"', sent.body)

    def test_03_student_target_validation(self):
        """Endpoint validates target user: 404 for missing, 400 for non-student."""
        # Non-existent user
        resp404 = self.admin_client.post("/api/v1/auth/students/999999/send-setup-email/")
        self.assertEqual(resp404.status_code, status.HTTP_404_NOT_FOUND)

        # Faculty target rejected
        resp_fac = self.admin_client.post(f"/api/v1/auth/students/{self.faculty.id}/send-setup-email/")
        self.assertEqual(resp_fac.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not a student", str(resp_fac.json()).lower())

        # Admin target rejected for reset
        resp_admin = self.admin_client.post(f"/api/v1/auth/students/{self.admin.id}/send-reset-email/")
        self.assertEqual(resp_admin.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not a student", str(resp_admin.json()).lower())

    def test_04_non_admin_denied(self):
        """Student, Faculty, Proctor, and Unauthenticated actors are denied."""
        url_setup = f"/api/v1/auth/students/{self.student1.id}/send-setup-email/"
        url_reset = f"/api/v1/auth/students/{self.student1.id}/send-reset-email/"

        for url in (url_setup, url_reset):
            # Student
            self.assertEqual(self.student_client.post(url).status_code, status.HTTP_403_FORBIDDEN)
            # Faculty
            self.assertEqual(self.faculty_client.post(url).status_code, status.HTTP_403_FORBIDDEN)
            # Proctor
            self.assertEqual(self.proctor_client.post(url).status_code, status.HTTP_403_FORBIDDEN)
            # Anonymous
            self.assertEqual(self.anon_client.post(url).status_code, status.HTTP_401_UNAUTHORIZED)

    def test_05_missing_invalid_email_handled_safely(self):
        """Students without valid email addresses fail cleanly with 400."""
        student_no_mail = User.objects.create_user(
            email="invalid_syntax",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Bad Email",
            is_active=True,
        )
        resp = self.admin_client.post(f"/api/v1/auth/students/{student_no_mail.id}/send-setup-email/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", str(resp.json()).lower())
        self.assertEqual(len(mail.outbox), 0)

    def test_06_setup_token_is_unique(self):
        """Multiple setup tokens generated for same or different users are cryptographically unique."""
        tokens = [create_setup_authorization_token(self.student1) for _ in range(20)]
        self.assertEqual(len(tokens), len(set(tokens)), "Setup tokens must be pairwise unique")

    def test_07_reset_token_is_unique(self):
        """Multiple reset tokens generated for same or different users are cryptographically unique."""
        tokens = [create_reset_authorization_token(self.student1) for _ in range(20)]
        self.assertEqual(len(tokens), len(set(tokens)), "Reset tokens must be pairwise unique")

    def test_08_token_expiry_works(self):
        """Expired setup and reset tokens fail verification."""
        # Expired setup token
        token_setup = create_setup_authorization_token(self.student1, validity_seconds=-1)
        resp = self.anon_client.post("/api/v1/auth/setup/confirm/", {
            "token": token_setup,
            "new_password": "NewSecurePassword123!",
        })
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expired", str(resp.json()).lower())

        # Expired reset token
        token_reset = create_reset_authorization_token(self.student1, validity_seconds=-1)
        resp_reset = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": token_reset,
            "new_password": "NewSecurePassword123!",
        })
        self.assertEqual(resp_reset.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expired", str(resp_reset.json()).lower())

    def test_09_token_single_use_works(self):
        """Tokens are burned immediately upon first use and cannot be replayed."""
        # Setup token
        token_setup = create_setup_authorization_token(self.student1)
        new_pwd = "BrandNewPassword123!"
        resp1 = self.anon_client.post("/api/v1/auth/setup/confirm/", {
            "token": token_setup,
            "new_password": new_pwd,
        })
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)

        # Replay attempt fails
        resp2 = self.anon_client.post("/api/v1/auth/setup/confirm/", {
            "token": token_setup,
            "new_password": "AnotherPassword123!",
        })
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("invalid", str(resp2.json()).lower())

        # Reset token
        token_reset = create_reset_authorization_token(self.student1)
        resp_reset1 = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": token_reset,
            "new_password": "ResetSuccessPassword123!",
        })
        self.assertEqual(resp_reset1.status_code, status.HTTP_200_OK)

        # Replay reset attempt fails
        resp_reset2 = self.anon_client.post("/api/v1/auth/password-reset/confirm/", {
            "token": token_reset,
            "new_password": "AnotherResetPassword123!",
        })
        self.assertEqual(resp_reset2.status_code, status.HTTP_400_BAD_REQUEST)

    def test_10_token_is_bound_to_correct_account(self):
        """Setup/Reset authorization token operates exclusively on the bound user."""
        token = create_setup_authorization_token(self.student1)
        new_pwd = "StudentOneUpdatedPwd123!"

        confirm_account_setup(token, new_pwd)

        self.student1.refresh_from_db()
        self.student2.refresh_from_db()
        self.assertTrue(self.student1.check_password(new_pwd))
        self.assertFalse(self.student2.check_password(new_pwd))

    def test_11_raw_token_never_appears_in_api_response(self):
        """Raw setup or reset authorization tokens are never leaked in API response payloads."""
        resp_setup = self.admin_client.post(f"/api/v1/auth/students/{self.student1.id}/send-setup-email/")
        resp_reset = self.admin_client.post(f"/api/v1/auth/students/{self.student1.id}/send-reset-email/")

        for r in (resp_setup, resp_reset):
            body_str = json.dumps(r.json())
            self.assertNotIn("token", body_str.lower())
            self.assertNotIn("otp", body_str.lower())
            self.assertNotIn("temporary_password", body_str.lower())

    def test_12_raw_token_never_appears_in_logs(self):
        """Audit log metadata never stores raw tokens, token hashes, or passwords."""
        self.admin_client.post(f"/api/v1/auth/students/{self.student1.id}/send-setup-email/")
        self.admin_client.post(f"/api/v1/auth/students/{self.student1.id}/send-reset-email/")

        logs = AuthAuditLog.objects.filter(email=self.student1.email)
        self.assertGreaterEqual(logs.count(), 2)
        for log in logs:
            details_str = json.dumps(log.details)
            self.assertNotIn("token", details_str.lower())
            self.assertNotIn("hash", details_str.lower())
            self.assertNotIn("password", details_str.lower())

    # ──────────────────────────────────────────────────────────────────────────
    # BULK TESTS (13 - 30)
    # ──────────────────────────────────────────────────────────────────────────

    def test_13_all_student_filtering_works(self):
        """Empty filters {} matches all active students."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertEqual(data["count"], 3)  # student1, student2, student3

    def test_14_department_filtering_works(self):
        """Filtering by department_id returns only students enrolled in that department."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "reset",
            "filters": {"department_id": self.dept_cs.id},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["count"], 2)  # student1, student2

    def test_15_program_filtering_works(self):
        """Filtering by program_id returns only students in that program."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {"program_id": self.prog_btech_ece.id},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["count"], 1)  # student3

    def test_16_department_and_program_filtering_works(self):
        """Filtering by both department_id and matching program_id works cleanly."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {"department_id": self.dept_cs.id, "program_id": self.prog_btech_cs.id},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["count"], 2)

    def test_17_semester_filtering_works(self):
        """Filtering by semester targets students in that semester."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "reset",
            "filters": {"semester": 5},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["count"], 1)  # student3 is sem 5

    def test_18_section_filtering_works(self):
        """Filtering by section isolates students in Section B."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {"section": "B"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["count"], 1)  # student2 is Sec B

    def test_19_batch_year_filtering_works(self):
        """Filtering by batch_year matches enrolled students for that year."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "reset",
            "filters": {"batch_year": 2025},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["count"], 1)  # student3 is 2025

    def test_20_combined_filters_use_and_logic(self):
        """All filters compose with AND logic."""
        # Dept CS + Prog CS + Sem 3 + Sec A + Batch 2026 -> exactly student1
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {
                "department_id": self.dept_cs.id,
                "program_id": self.prog_btech_cs.id,
                "semester": 3,
                "section": "A",
                "batch_year": 2026,
            },
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()["count"], 1)

        # Mismatch in section -> 0 students
        resp_empty = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {
                "department_id": self.dept_cs.id,
                "program_id": self.prog_btech_cs.id,
                "semester": 3,
                "section": "Z",
            },
        }, format="json")
        self.assertEqual(resp_empty.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_empty.json()["count"], 0)

    def test_21_program_department_mismatch_is_rejected(self):
        """Specifying a Program that belongs to a different Department returns 400 validation error."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {
                "department_id": self.dept_cs.id,
                "program_id": self.prog_btech_ece.id,  # Belongs to ECE, not CS
            },
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("program_id", str(resp.json()).lower())

    def test_22_invalid_filter_is_rejected(self):
        """Unsupported filter keys or invalid values (e.g. negative semester) are rejected."""
        # Unsupported filter key
        resp1 = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {"unsupported_key": 123},
        }, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_400_BAD_REQUEST)

        # Semester exceeding program limit
        resp2 = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {
                "program_id": self.prog_mtech_cs.id,  # total 4 semesters
                "semester": 7,
            },
        }, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("semester", str(resp2.json()).lower())

    def test_23_preview_count_matches_actual_target_set(self):
        """Preview recipient count precisely equals the dispatched count."""
        payload = {
            "email_type": "setup",
            "filters": {"department_id": self.dept_cs.id},
        }
        preview_resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", payload, format="json")
        expected_count = preview_resp.json()["count"]

        dispatch_resp = self.admin_client.post("/api/v1/auth/students/bulk-email/", payload, format="json")
        self.assertEqual(dispatch_resp.status_code, status.HTTP_200_OK)
        data = dispatch_resp.json()
        self.assertEqual(data["emails_sent"], expected_count)
        self.assertEqual(data["eligible"], expected_count)

    def test_24_bulk_setup_sends_independent_tokens_per_student(self):
        """Bulk setup dispatches separate emails each with a distinct unique token."""
        mail.outbox = []
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/", {
            "email_type": "setup",
            "filters": {"department_id": self.dept_cs.id},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 2)

        tokens = []
        for sent in mail.outbox:
            match = re.search(r"token=([^\s\n\r]+)", sent.body)
            self.assertIsNotNone(match)
            tokens.append(match.group(1))

        self.assertEqual(len(tokens), 2)
        self.assertNotEqual(tokens[0], tokens[1])

    def test_25_bulk_reset_sends_independent_tokens_per_student(self):
        """Bulk reset dispatches separate emails each with a distinct unique reset token."""
        mail.outbox = []
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/", {
            "email_type": "reset",
            "filters": {"department_id": self.dept_cs.id},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 2)

        tokens = []
        for sent in mail.outbox:
            match = re.search(r"token=([^\s\n\r]+)", sent.body)
            self.assertIsNotNone(match)
            tokens.append(match.group(1))

        self.assertEqual(len(tokens), 2)
        self.assertNotEqual(tokens[0], tokens[1])

    def test_26_faculty_admin_proctor_accounts_are_excluded(self):
        """Non-student accounts are never included in bulk recipient targeting."""
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/preview/", {
            "email_type": "setup",
            "filters": {},
        }, format="json")
        # 3 students exist; admin, faculty, proctor are excluded
        self.assertEqual(resp.json()["count"], 3)

    def test_27_students_without_valid_email_handled_safely(self):
        """Students with invalid/empty emails are excluded from eligible counts and sending."""
        # Create student with invalid email
        User.objects.create_user(
            email="invalid-student-email",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="No Valid Email",
            is_active=True,
        )
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/", {
            "email_type": "reset",
            "filters": {},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertEqual(data["requested"], 4)
        self.assertEqual(data["eligible"], 3)
        self.assertEqual(data["emails_sent"], 3)

    def test_28_no_common_or_shared_token_exists_between_students(self):
        """Tokens generated across students in bulk operations are strictly pairwise disjoint."""
        mail.outbox = []
        self.admin_client.post("/api/v1/auth/students/bulk-email/", {
            "email_type": "setup",
            "filters": {},
        }, format="json")
        tokens = [re.search(r"token=([^\s\n\r]+)", m.body).group(1) for m in mail.outbox]
        self.assertEqual(len(tokens), len(set(tokens)))

    def test_29_bulk_endpoint_is_admin_only(self):
        """Non-admin actors are forbidden from calling bulk email endpoints."""
        url_preview = "/api/v1/auth/students/bulk-email/preview/"
        url_dispatch = "/api/v1/auth/students/bulk-email/"

        for url in (url_preview, url_dispatch):
            self.assertEqual(self.student_client.post(url, {"email_type": "setup"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.faculty_client.post(url, {"email_type": "setup"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.proctor_client.post(url, {"email_type": "setup"}, format="json").status_code, status.HTTP_403_FORBIDDEN)
            self.assertEqual(self.anon_client.post(url, {"email_type": "setup"}, format="json").status_code, status.HTTP_401_UNAUTHORIZED)

    def test_30_invalid_bulk_request_does_not_partially_dispatch(self):
        """Validation failures abort execution completely before sending any emails."""
        mail.outbox = []
        resp = self.admin_client.post("/api/v1/auth/students/bulk-email/", {
            "email_type": "invalid_type",
            "filters": {},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(len(mail.outbox), 0)

    # ──────────────────────────────────────────────────────────────────────────
    # LEGACY COMPATIBILITY TESTS (31 - 34)
    # ──────────────────────────────────────────────────────────────────────────

    def test_31_individual_temporary_password_creation_still_works(self):
        """Existing student creation with temporary password continues to function without email."""
        temp_pwd = generate_temporary_password(12)
        self.assertGreaterEqual(len(temp_pwd), 12)

        student, pwd, enr = create_student_account(
            admin_user=self.admin,
            email="temp_student@university.edu",
            full_name="Temp Student",
            enrollment_id="ENR-2026-TEMP",
        )
        self.assertEqual(len(pwd), 12)
        self.assertTrue(student.check_password(pwd))
        self.assertTrue(student.must_change_password)

    def test_32_bulk_csv_temporary_password_behavior_still_works(self):
        """CSV bulk import generation of temporary passwords remains untouched."""
        from accounts.services import execute_student_bulk_import

        csv_content = (
            "full_name,email,enrollment_id,department,program,semester,section,batch_year\n"
            "Bulk Student 1,bulk1@univ.edu,ENR-2026-9991,CSE,BTECH_CSE,1,A,2026\n"
        )
        result = execute_student_bulk_import(admin_user=self.admin, file_or_content=csv_content)
        self.assertEqual(result["data"]["created_count"], 1)
        self.assertIn("temporary_password", result["data"]["students"][0])
        self.assertIsNotNone(result["data"]["students"][0]["temporary_password"])

    def test_33_admin_force_password_reset_temporary_password_behavior_still_works(self):
        """Admin force-password-reset issuing a temporary password remains untouched."""
        resp = self.admin_client.post(f"/api/v1/auth/users/{self.student1.id}/force-password-reset/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertIn("temporary_password", data["data"])
        new_temp_pwd = data["data"]["temporary_password"]

        self.student1.refresh_from_db()
        self.assertTrue(self.student1.check_password(new_temp_pwd))
        self.assertTrue(self.student1.must_change_password)

    def test_34_existing_temporary_password_tests_remain_valid(self):
        """Verification that legacy credential issue audit events and user fields are preserved."""
        student, pwd, enr = create_student_account(
            admin_user=self.admin,
            email="legacy_test@university.edu",
            full_name="Legacy Test",
            enrollment_id="ENR-2026-LEGACY",
        )
        self.assertTrue(student.must_change_password)
        audit = AuthAuditLog.objects.filter(
            email=student.email,
            event_type=AuthAuditEventType.TEMP_CREDENTIAL_ISSUED,
        ).first()
        self.assertIsNotNone(audit)
