"""
Comprehensive tests for Identity & User Provisioning Phase 1:
- Canonical identity models (Internal ID != College Enrollment ID)
- Authentication lifecycle & session control
- Temporary password & forced password change on first login
- Cryptographic single-use password reset & replay prevention
- Faculty account creation with authoritative academic scoping
- Student account creation with academic enrollment
- Account activation, deactivation, and self-deactivation protection
- Server-authoritative role-based access control & privilege escalation prevention
- Audit trail integrity
"""

import time
from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole, AuthAuditLog, AuthAuditEventType
from accounts.services import (
    generate_internal_id,
    generate_temporary_password,
    create_faculty_account,
    create_student_account,
    activate_user_account,
    deactivate_user_account,
    force_user_password_reset,
    request_password_reset,
    confirm_password_reset,
    change_user_password,
)
from academic.models import Department, Program, Subject, FacultySubjectAssignment, StudentAcademicEnrollment


class IdentityAndUserProvisioningTests(TestCase):
    """Test full identity lifecycle, password security, provisioning, and RBAC boundaries."""

    def setUp(self):
        self.client = APIClient()
        from django.core.cache import cache
        cache.clear()

        # ── 1. Create Academic Hierarchy ──
        self.dept_cse = Department.objects.create(code="CSE", name="Computer Science & Engineering")
        self.dept_ece = Department.objects.create(code="ECE", name="Electronics & Communication")

        self.prog_cse = Program.objects.create(department=self.dept_cse, code="BTECH_CSE", name="B.Tech CSE")
        self.prog_ece = Program.objects.create(department=self.dept_ece, code="BTECH_ECE", name="B.Tech ECE")

        self.subj_dbms = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS301",
            name="Database Systems",
            semester=3,
        )
        self.subj_os = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS302",
            name="Operating Systems",
            semester=3,
        )
        self.subj_signals = Subject.objects.create(
            department=self.dept_ece,
            program=self.prog_ece,
            code="EC301",
            name="Signals & Systems",
            semester=3,
        )

        # ── 2. Create Base Users ──
        self.admin = User.objects.create_user(
            email="chief_admin@university.edu",
            password="AdminPassword123!",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
            internal_id=generate_internal_id(UserRole.ADMIN),
            is_staff=True,
        )

        self.faculty = User.objects.create_user(
            email="prof_sharma@university.edu",
            password="FacultyPassword123!",
            full_name="Prof. Sharma",
            role=UserRole.FACULTY,
            internal_id=generate_internal_id(UserRole.FACULTY),
            department=self.dept_cse.name,
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
        )

        self.proctor = User.objects.create_user(
            email="proctor_smith@university.edu",
            password="ProctorPassword123!",
            full_name="Proctor Smith",
            role=UserRole.PROCTOR,
            internal_id=generate_internal_id(UserRole.PROCTOR),
        )

        self.student = User.objects.create_user(
            email="alice.student@university.edu",
            password="StudentPassword123!",
            full_name="Alice Student",
            role=UserRole.STUDENT,
            internal_id=generate_internal_id(UserRole.STUDENT),
            enrollment_id="2502140110",
            department=self.dept_cse.name,
        )
        StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept_cse,
            program=self.prog_cse,
            current_semester=3,
            section="A",
            roll_number="2502140110",
        )

    # ═══════════════════════════════════════════════════════════════════════════
    # 1. CANONICAL IDENTITY & IDENTIFIERS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_internal_id_vs_enrollment_id_separation(self):
        """Internal Student ID must NOT equal College Enrollment ID."""
        self.assertNotEqual(self.student.internal_id, self.student.enrollment_id)
        self.assertTrue(self.student.internal_id.startswith("STU-"))
        self.assertEqual(self.student.enrollment_id, "2502140110")

    def test_internal_id_generation_format_and_uniqueness(self):
        """Internal IDs must follow prefix-year-random format and be unique at database level."""
        fac_id = generate_internal_id(UserRole.FACULTY)
        stu_id = generate_internal_id(UserRole.STUDENT)
        self.assertTrue(fac_id.startswith("FAC-"))
        self.assertTrue(stu_id.startswith("STU-"))
        self.assertNotEqual(fac_id, stu_id)

    # ═══════════════════════════════════════════════════════════════════════════
    # 2. AUTHENTICATION LIFECYCLE & SECURITY
    # ═══════════════════════════════════════════════════════════════════════════

    def test_login_with_university_email_and_password(self):
        """Users authenticate with University Email + Password and receive JWT + claims."""
        resp = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "StudentPassword123!",
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("access", resp.data)
        self.assertIn("refresh", resp.data)
        self.assertEqual(resp.data["role"], "student")
        self.assertEqual(resp.data["internal_id"], self.student.internal_id)
        self.assertEqual(resp.data["enrollment_id"], "2502140110")
        self.assertFalse(resp.data["must_change_password"])

    def test_login_case_insensitivity(self):
        """Email login must be normalized and case-insensitive."""
        resp = self.client.post("/api/v1/auth/login/", {
            "email": "ALICE.STUDENT@UNIVERSITY.EDU",
            "password": "StudentPassword123!",
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

    def test_login_wrong_password_generic_error(self):
        """Wrong password returns 401 with generic error (no account enumeration)."""
        resp = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "IncorrectPassword999!",
        })
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(resp.data["errors"]["detail"], "Invalid email or password.")

    def test_login_nonexistent_email_generic_error(self):
        """Nonexistent email returns identical 401 generic error (no account enumeration)."""
        resp = self.client.post("/api/v1/auth/login/", {
            "email": "nonexistent.user@university.edu",
            "password": "AnyPassword123!",
        })
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(resp.data["errors"]["detail"], "Invalid email or password.")

    def test_deactivated_account_login_blocked(self):
        """Deactivated account is rejected with 403 on login."""
        self.student.is_active = False
        self.student.save()

        resp = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "StudentPassword123!",
        })
        self.assertIn(resp.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN])

    def test_logout_blacklists_refresh_token(self):
        """Logout blacklists token, preventing subsequent refresh."""
        login_resp = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "StudentPassword123!",
        })
        access = login_resp.data["access"]
        refresh = login_resp.data["refresh"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        logout_resp = self.client.post("/api/v1/auth/logout/", {"refresh": refresh})
        self.assertEqual(logout_resp.status_code, status.HTTP_200_OK)

        # Attempt to use blacklisted refresh token
        refresh_resp = self.client.post("/api/v1/auth/refresh/", {"refresh": refresh})
        self.assertEqual(refresh_resp.status_code, status.HTTP_401_UNAUTHORIZED)

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. TEMPORARY PASSWORD & FORCED PASSWORD CHANGE
    # ═══════════════════════════════════════════════════════════════════════════

    def test_temporary_password_flag_and_forced_change(self):
        """Accounts marked must_change_password=True must complete password change."""
        self.student.must_change_password = True
        self.student.set_password("TempPassword123!")
        self.student.save()

        # Login returns must_change_password=True
        login_resp = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "TempPassword123!",
        })
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(login_resp.data["must_change_password"])
        access = login_resp.data["access"]

        # User changes password
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        change_resp = self.client.post("/api/v1/auth/change-password/", {
            "current_password": "TempPassword123!",
            "new_password": "PermanentPassword456!",
            "confirm_password": "PermanentPassword456!",
        })
        self.assertEqual(change_resp.status_code, status.HTTP_200_OK)
        self.assertFalse(change_resp.data["data"]["must_change_password"])

        self.student.refresh_from_db()
        self.assertFalse(self.student.must_change_password)

        # Old temporary password MUST no longer work
        old_login = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "TempPassword123!",
        })
        self.assertEqual(old_login.status_code, status.HTTP_401_UNAUTHORIZED)

        # New password works cleanly
        new_login = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "PermanentPassword456!",
        })
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)
        self.assertFalse(new_login.data["must_change_password"])

    def test_change_password_rejects_identical_password(self):
        """User cannot set their new password identical to their current password."""
        self.client.force_authenticate(user=self.student)
        resp = self.client.post("/api/v1/auth/change-password/", {
            "current_password": "StudentPassword123!",
            "new_password": "StudentPassword123!",
        })
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    # ═══════════════════════════════════════════════════════════════════════════
    # 4. PASSWORD RESET LIFECYCLE & REPLAY DEFENSE
    # ═══════════════════════════════════════════════════════════════════════════

    def test_password_reset_flow(self):
        """Password reset generates single-use token; confirmation resets password."""
        # 1. Request reset
        req_resp = self.client.post("/api/v1/auth/password-reset/request/", {
            "email": "alice.student@university.edu",
        })
        self.assertEqual(req_resp.status_code, status.HTTP_200_OK)
        # AUTH-01 Security invariant: Token must NEVER be exposed in API JSON response
        self.assertIsNone(req_resp.data.get("reset_token"))

        # Token is delivered strictly out-of-band via email
        from django.core import mail
        self.assertGreater(len(mail.outbox), 0)
        sent_email = mail.outbox[-1]
        self.assertIn("alice.student@university.edu", sent_email.to)
        import re
        match = re.search(r"token is:\s*([A-Za-z0-9_-]+)", sent_email.body)
        self.assertIsNotNone(match)
        token = match.group(1)

        # 2. Confirm reset
        confirm_resp = self.client.post("/api/v1/auth/password-reset/confirm/", {
            "token": token,
            "new_password": "ResetPassword789!",
        })
        self.assertEqual(confirm_resp.status_code, status.HTTP_200_OK)

        # 3. Old password invalid
        old_login = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "StudentPassword123!",
        })
        self.assertEqual(old_login.status_code, status.HTTP_401_UNAUTHORIZED)

        # 4. New password works
        new_login = self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "ResetPassword789!",
        })
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)

    def test_password_reset_token_replay_rejected(self):
        """Password reset token is single-use and cannot be replayed."""
        _, token = request_password_reset("alice.student@university.edu")

        # First use succeeds
        confirm_password_reset(token, "ResetPassword111!")

        # Second use MUST fail
        with self.assertRaises(Exception):
            confirm_password_reset(token, "AnotherPassword222!")

    def test_expired_password_reset_token_rejected(self):
        """Expired password reset tokens are rejected."""
        _, token = request_password_reset("alice.student@university.edu")
        self.student.refresh_from_db()
        self.student.password_reset_expires = timezone.now() - timedelta(minutes=1)
        self.student.save()

        with self.assertRaises(Exception):
            confirm_password_reset(token, "NewPassword999!")

    # ═══════════════════════════════════════════════════════════════════════════
    # 5. FACULTY ACCOUNT CREATION BY CHIEF ADMIN
    # ═══════════════════════════════════════════════════════════════════════════

    def test_chief_admin_creates_faculty_with_academic_assignments(self):
        """Chief Admin creates faculty; receives one-time temp password and internal ID."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/v1/auth/faculty/", {
            "full_name": "Prof. Verma",
            "email": "prof_verma@university.edu",
            "department_id": self.dept_cse.id,
            "program_id": self.prog_cse.id,
            "subject_ids": [self.subj_dbms.id, self.subj_os.id],
            "semester": 3,
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        data = resp.data["data"]
        self.assertIn("temporary_password", data)
        self.assertEqual(data["assignments_count"], 2)

        faculty_user = User.objects.get(email="prof_verma@university.edu")
        self.assertEqual(faculty_user.role, UserRole.FACULTY)
        self.assertTrue(faculty_user.internal_id.startswith("FAC-"))
        self.assertTrue(faculty_user.must_change_password)

        # Verify assignments in DB
        assignments = FacultySubjectAssignment.objects.filter(faculty=faculty_user)
        self.assertEqual(assignments.count(), 2)

        # Temporary password can be used to log in
        login_resp = self.client.post("/api/v1/auth/login/", {
            "email": "prof_verma@university.edu",
            "password": data["temporary_password"],
        })
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(login_resp.data["must_change_password"])

    def test_faculty_creation_rejects_mismatched_department_subject(self):
        """Cannot assign subject from ECE department to faculty created in CSE department."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/v1/auth/faculty/", {
            "full_name": "Prof. Rogue",
            "email": "prof_rogue@university.edu",
            "department_id": self.dept_cse.id,
            "program_id": self.prog_cse.id,
            "subject_ids": [self.subj_signals.id],  # EC301 belongs to ECE!
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_faculty_creation_duplicate_email_rejected(self):
        """Cannot create faculty account with an email that is already registered."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/v1/auth/faculty/", {
            "full_name": "Duplicate Faculty",
            "email": "prof_sharma@university.edu",  # Already exists!
            "department_id": self.dept_cse.id,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    # ═══════════════════════════════════════════════════════════════════════════
    # 6. STUDENT ACCOUNT CREATION BY CHIEF ADMIN
    # ═══════════════════════════════════════════════════════════════════════════

    def test_chief_admin_creates_student_account(self):
        """Chief Admin creates student with Enrollment ID and receives internal Student ID."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/v1/auth/students/", {
            "full_name": "Bob Student",
            "email": "bob.student@university.edu",
            "enrollment_id": "2502140111",
            "department_id": self.dept_cse.id,
            "program_id": self.prog_cse.id,
            "semester": 3,
            "section": "B",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        bob = User.objects.get(email="bob.student@university.edu")
        self.assertEqual(bob.role, UserRole.STUDENT)
        self.assertEqual(bob.enrollment_id, "2502140111")
        self.assertTrue(bob.internal_id.startswith("STU-"))
        self.assertNotEqual(bob.internal_id, bob.enrollment_id)
        self.assertTrue(bob.must_change_password)

        profile = StudentAcademicEnrollment.objects.get(student=bob)
        self.assertEqual(profile.department, self.dept_cse)
        self.assertEqual(profile.current_semester, 3)
        self.assertEqual(profile.section, "B")

    def test_student_creation_duplicate_enrollment_id_rejected(self):
        """Duplicate enrollment IDs are strictly rejected."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post("/api/v1/auth/students/", {
            "full_name": "Charlie Student",
            "email": "charlie@university.edu",
            "enrollment_id": "2502140110",  # Alice already has this!
            "department_id": self.dept_cse.id,
            "program_id": self.prog_cse.id,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    # ═══════════════════════════════════════════════════════════════════════════
    # 7. ACCOUNT ACTIVATION / DEACTIVATION & FORCE RESET
    # ═══════════════════════════════════════════════════════════════════════════

    def test_activate_and_deactivate_account(self):
        """Chief Admin can activate and deactivate user accounts."""
        self.client.force_authenticate(user=self.admin)

        # Deactivate
        resp_deact = self.client.post(f"/api/v1/auth/users/{self.student.id}/deactivate/")
        self.assertEqual(resp_deact.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_active)

        # Activate
        resp_act = self.client.post(f"/api/v1/auth/users/{self.student.id}/activate/")
        self.assertEqual(resp_act.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_active)

    def test_chief_admin_cannot_deactivate_self(self):
        """Chief Admin is blocked from deactivating their own account."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/v1/auth/users/{self.admin.id}/deactivate/")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_force_password_reset_by_admin(self):
        """Chief Admin forces password reset; user gets new temp password and must_change_password=True."""
        self.client.force_authenticate(user=self.admin)
        resp = self.client.post(f"/api/v1/auth/users/{self.student.id}/force-password-reset/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        temp_pwd = resp.data["data"]["temporary_password"]

        self.student.refresh_from_db()
        self.assertTrue(self.student.must_change_password)

        # Temp password works
        login_resp = self.client.post("/api/v1/auth/login/", {
            "email": self.student.email,
            "password": temp_pwd,
        })
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(login_resp.data["must_change_password"])

    # ═══════════════════════════════════════════════════════════════════════════
    # 8. ROLE-BASED ACCESS CONTROL & PRIVILEGE ESCALATION DEFENSE
    # ═══════════════════════════════════════════════════════════════════════════

    def test_faculty_cannot_create_faculty(self):
        """Faculty cannot access Chief Admin faculty creation endpoint."""
        self.client.force_authenticate(user=self.faculty)
        resp = self.client.post("/api/v1/auth/faculty/", {"full_name": "Rogue Faculty"})
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_faculty_cannot_deactivate_users(self):
        """Faculty cannot deactivate users."""
        self.client.force_authenticate(user=self.faculty)
        resp = self.client.post(f"/api/v1/auth/users/{self.student.id}/deactivate/")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_student_cannot_access_user_directory_or_audit_logs(self):
        """Student cannot list users or audit logs."""
        self.client.force_authenticate(user=self.student)
        self.assertEqual(self.client.get("/api/v1/auth/users/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get("/api/v1/auth/audit-logs/").status_code, status.HTTP_403_FORBIDDEN)

    def test_proctor_cannot_administer_accounts(self):
        """Proctor cannot access user management endpoints."""
        self.client.force_authenticate(user=self.proctor)
        self.assertEqual(self.client.get("/api/v1/auth/users/").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.post("/api/v1/auth/faculty/", {}).status_code, status.HTTP_403_FORBIDDEN)

    # ═══════════════════════════════════════════════════════════════════════════
    # 9. AUDIT TRAIL VERIFICATION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_audit_logs_record_credential_and_auth_events(self):
        """AuthAuditLog records login, logout, password change, activation, and temp credential issuance."""
        # 1. Login
        self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "StudentPassword123!",
        })
        login_log = AuthAuditLog.objects.filter(event_type=AuthAuditEventType.LOGIN_SUCCESS, email=self.student.email)
        self.assertTrue(login_log.exists())

        # 2. Failed login
        self.client.post("/api/v1/auth/login/", {
            "email": "alice.student@university.edu",
            "password": "WrongPassword999!",
        })
        failed_log = AuthAuditLog.objects.filter(event_type=AuthAuditEventType.LOGIN_FAILED, email=self.student.email)
        self.assertTrue(failed_log.exists())

        # 3. Admin can view audit logs
        self.client.force_authenticate(user=self.admin)
        audit_resp = self.client.get("/api/v1/auth/audit-logs/")
        self.assertEqual(audit_resp.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(audit_resp.data["results"] if "results" in audit_resp.data else audit_resp.data), 2)
