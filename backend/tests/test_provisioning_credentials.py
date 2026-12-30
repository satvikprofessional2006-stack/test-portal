"""
Tests for Identity Provisioning: Internal System ID and Temporary Password Generation.

Validates the complete pipeline:
- Backend services generate unique internal IDs (FAC-YYYY-XXXXX, STU-YYYY-XXXXXX).
- Temporary passwords generated with high entropy, fulfilling complexity requirements.
- Temporary passwords are NEVER stored in plaintext (only cryptographic hash).
- Plaintext temporary password is returned in the immediate creation API response memory.
- Password change required (must_change_password=True).
- Temporary password successfully authenticates for first login.
- Forced password change works and invalidates temporary password.
- Subsequent user detail, user listing, and audit logs NEVER leak the temporary password.
- Transaction rollback guarantees no orphan user records on academic failure.
"""

import re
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
)
from academic.models import Department, Program, Subject, StudentAcademicEnrollment


class ProvisioningCredentialsPipelineTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Academic structure
        self.dept = Department.objects.create(code="CSE", name="Computer Science and Engineering")
        self.prog = Program.objects.create(department=self.dept, code="BT_CSE", name="B.Tech Computer Science")
        self.subj = Subject.objects.create(
            department=self.dept,
            program=self.prog,
            code="CS201",
            name="Data Structures",
            semester=3,
        )

        # Chief Admin
        self.admin = User.objects.create_user(
            email="chiefadmin@university.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Chief Administrator",
            internal_id="ADM-2026-ROOT1",
        )

    def test_internal_id_format_and_collision_avoidance(self):
        """Internal IDs follow FAC-YYYY-XXXXX and STU-YYYY-XXXXXX format and avoid collisions."""
        year = timezone.now().year
        fac_id = generate_internal_id(UserRole.FACULTY)
        stu_id = generate_internal_id(UserRole.STUDENT)

        self.assertTrue(re.match(rf"^FAC-{year}-[A-Z0-9]{{5}}$", fac_id), f"Invalid faculty ID: {fac_id}")
        self.assertTrue(re.match(rf"^STU-{year}-[A-Z0-9]{{6}}$", stu_id), f"Invalid student ID: {stu_id}")

        # Collision avoidance
        User.objects.create_user(
            email="collision_test@univ.edu",
            password="Password123!",
            role=UserRole.FACULTY,
            internal_id=fac_id,
        )
        new_fac_id = generate_internal_id(UserRole.FACULTY)
        self.assertNotEqual(fac_id, new_fac_id)

    def test_temporary_password_complexity(self):
        """Temporary passwords have length >= 12 and contain upper, lower, digits, symbols."""
        specials = "!@#$%^&*"
        for _ in range(10):
            pwd = generate_temporary_password(12)
            self.assertEqual(len(pwd), 12)
            self.assertTrue(any(c.isupper() for c in pwd))
            self.assertTrue(any(c.islower() for c in pwd))
            self.assertTrue(any(c.isdigit() for c in pwd))
            self.assertTrue(any(c in specials for c in pwd))

    def test_faculty_provisioning_returns_credentials_and_hashes_password(self):
        """Admin provisions faculty: API returns internal_id, temp_pwd, but DB only stores hash."""
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post("/api/v1/auth/faculty/", {
            "email": "dr.smith@university.edu",
            "full_name": "Dr. Alan Smith",
            "department_id": self.dept.id,
            "program_id": self.prog.id,
            "subject_ids": [self.subj.id],
            "semester": 3,
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        res_data = resp.data.get("data", {})

        # Top-level fields in data for frontend consumption
        self.assertEqual(res_data.get("email"), "dr.smith@university.edu")
        self.assertEqual(res_data.get("full_name"), "Dr. Alan Smith")
        self.assertEqual(res_data.get("user_name"), "Dr. Alan Smith")
        self.assertEqual(res_data.get("role"), UserRole.FACULTY)

        internal_id = res_data.get("internal_id")
        temp_pwd = res_data.get("temporary_password")

        self.assertIsNotNone(internal_id)
        self.assertTrue(internal_id.startswith("FAC-"))
        self.assertIsNotNone(temp_pwd)
        self.assertGreaterEqual(len(temp_pwd), 12)

        # Database verification: Plaintext password is NEVER stored
        user = User.objects.get(email="dr.smith@university.edu")
        self.assertNotEqual(user.password, temp_pwd)
        self.assertTrue(user.check_password(temp_pwd))
        self.assertTrue(user.must_change_password)
        self.assertEqual(user.internal_id, internal_id)

    def test_student_provisioning_returns_credentials_and_enrollment(self):
        """Admin provisions student: API returns internal_id, temp_pwd, enrollment_id."""
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post("/api/v1/auth/students/", {
            "email": "alice.wonder@university.edu",
            "full_name": "Alice Wonder",
            "enrollment_id": "ENROLL-2026-001",
            "department_id": self.dept.id,
            "program_id": self.prog.id,
            "semester": 1,
            "section": "A",
            "academic_year": "2026-27",
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        res_data = resp.data.get("data", {})

        self.assertEqual(res_data.get("email"), "alice.wonder@university.edu")
        self.assertEqual(res_data.get("enrollment_id"), "ENROLL-2026-001")
        self.assertEqual(res_data.get("role"), UserRole.STUDENT)

        internal_id = res_data.get("internal_id")
        temp_pwd = res_data.get("temporary_password")

        self.assertIsNotNone(internal_id)
        self.assertTrue(internal_id.startswith("STU-"))
        self.assertIsNotNone(temp_pwd)
        self.assertGreaterEqual(len(temp_pwd), 12)

        # DB check
        user = User.objects.get(email="alice.wonder@university.edu")
        self.assertTrue(user.check_password(temp_pwd))
        self.assertTrue(user.must_change_password)
        self.assertEqual(user.internal_id, internal_id)
        self.assertEqual(user.enrollment_id, "ENROLL-2026-001")

        enrollment = StudentAcademicEnrollment.objects.get(student=user)
        self.assertEqual(enrollment.department, self.dept)
        self.assertEqual(enrollment.program, self.prog)

    def test_legacy_users_api_generates_internal_id_and_temp_pwd_if_omitted(self):
        """POST /api/v1/auth/users/ without password auto-generates temp password and internal ID."""
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post("/api/v1/auth/users/", {
            "email": "bob.builder@university.edu",
            "full_name": "Bob Builder",
            "role": "student",
            "roll_number": "ROLL-099",
            "institution": "University Campus",
            "department": "CSE",
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        res_data = resp.data.get("data", {})

        internal_id = res_data.get("internal_id")
        temp_pwd = res_data.get("temporary_password")

        self.assertIsNotNone(internal_id)
        self.assertTrue(internal_id.startswith("STU-"))
        self.assertIsNotNone(temp_pwd)
        self.assertGreaterEqual(len(temp_pwd), 12)

        user = User.objects.get(email="bob.builder@university.edu")
        self.assertTrue(user.check_password(temp_pwd))
        self.assertTrue(user.must_change_password)

    def test_temporary_password_login_and_forced_password_change_flow(self):
        """Full login cycle: Login with temp pwd -> must_change_password flag -> set permanent pwd -> old pwd invalid."""
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post("/api/v1/auth/faculty/", {
            "email": "prof.clark@university.edu",
            "full_name": "Prof. Clark",
            "department_id": self.dept.id,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        temp_pwd = resp.data["data"]["temporary_password"]

        # Logout admin and login as faculty with temporary password
        self.client.logout()

        login_resp = self.client.post("/api/v1/auth/login/", {
            "email": "prof.clark@university.edu",
            "password": temp_pwd,
        }, format="json")

        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(login_resp.data.get("must_change_password"))
        self.assertIn("access", login_resp.data)

        # Faculty changes password to permanent one
        token = login_resp.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

        change_resp = self.client.post("/api/v1/auth/change-password/", {
            "current_password": temp_pwd,
            "new_password": "PermanentSecurePass2026!",
        }, format="json")
        self.assertEqual(change_resp.status_code, status.HTTP_200_OK)

        # Verify must_change_password is now False
        user = User.objects.get(email="prof.clark@university.edu")
        self.assertFalse(user.must_change_password)
        self.assertTrue(user.check_password("PermanentSecurePass2026!"))
        self.assertFalse(user.check_password(temp_pwd))

        # Old temporary password no longer works
        self.client.credentials()  # clear credentials
        relogin_resp = self.client.post("/api/v1/auth/login/", {
            "email": "prof.clark@university.edu",
            "password": temp_pwd,
        }, format="json")
        self.assertEqual(relogin_resp.status_code, status.HTTP_401_UNAUTHORIZED)

        # Permanent password works
        relogin_ok = self.client.post("/api/v1/auth/login/", {
            "email": "prof.clark@university.edu",
            "password": "PermanentSecurePass2026!",
        }, format="json")
        self.assertEqual(relogin_ok.status_code, status.HTTP_200_OK)

    def test_temporary_password_never_leaked_in_listings_or_details(self):
        """GET endpoints for users, faculty, students, and audit logs do NOT expose temporary passwords."""
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post("/api/v1/auth/faculty/", {
            "email": "prof.leakcheck@university.edu",
            "full_name": "Prof. Leak Check",
            "department_id": self.dept.id,
        }, format="json")
        temp_pwd = resp.data["data"]["temporary_password"]

        # Check GET /api/v1/auth/users/
        users_resp = self.client.get("/api/v1/auth/users/?search=leakcheck")
        self.assertNotIn(temp_pwd, str(users_resp.content))

        # Check GET /api/v1/auth/faculty/
        fac_resp = self.client.get("/api/v1/auth/faculty/?search=leakcheck")
        self.assertNotIn(temp_pwd, str(fac_resp.content))

        # Check GET /api/v1/auth/audit-logs/
        audit_resp = self.client.get("/api/v1/auth/audit-logs/")
        self.assertNotIn(temp_pwd, str(audit_resp.content))

    def test_transaction_rollback_prevents_orphan_accounts(self):
        """If academic assignment fails during faculty creation, user creation is cleanly rolled back."""
        self.client.force_authenticate(user=self.admin)

        # Non-existent department ID 99999
        resp = self.client.post("/api/v1/auth/faculty/", {
            "email": "orphan.check@university.edu",
            "full_name": "Orphan Check",
            "department_id": 99999,
        }, format="json")

        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(email="orphan.check@university.edu").exists())

    def test_faculty_credential_contract_and_copy_format(self):
        """Ensure response contains role and copyCredentials template executes without NoneType or crash."""
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post("/api/v1/auth/faculty/", {
            "email": "prof.format@university.edu",
            "full_name": "Prof. Format Check",
            "department_id": self.dept.id,
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        creds = resp.data["data"]
        # Contract assertions
        self.assertIn("role", creds)
        self.assertEqual(creds["role"], "faculty")
        self.assertIsNotNone(creds.get("role"))

        # Simulate exact frontend copyCredentials template logic
        role_str = creds["role"].upper()
        self.assertEqual(role_str, "FACULTY")

        copied_text = (
            f"RU Examination Portal Credentials:\n"
            f"Name: {creds['user_name']}\n"
            f"Role: {role_str}\n"
            f"Email: {creds['email']}\n"
            f"Internal ID: {creds['internal_id']}\n"
            f"{f'Enrollment ID: {creds.get('enrollment_id')}\\n' if creds.get('enrollment_id') else ''}"
            f"Temporary Password: {creds['temporary_password']}\n"
            f"(Password change required on first sign-in)"
        )
        self.assertIn("Role: FACULTY", copied_text)
        self.assertIn("Name: Prof. Format Check", copied_text)
        self.assertIn("Internal ID: FAC-", copied_text)
        self.assertNotIn("None", copied_text)

    def test_student_credential_contract_and_copy_format(self):
        """Ensure student response contains role, enrollment_id and copy text includes enrollment."""
        self.client.force_authenticate(user=self.admin)

        resp = self.client.post("/api/v1/auth/students/", {
            "email": "student.format@university.edu",
            "full_name": "Student Format Check",
            "enrollment_id": "ENROLL-2026-FMT",
            "department_id": self.dept.id,
            "program_id": self.prog.id,
            "semester": 1,
            "section": "B",
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)

        creds = resp.data["data"]
        # Contract assertions
        self.assertIn("role", creds)
        self.assertEqual(creds["role"], "student")
        self.assertIsNotNone(creds.get("role"))
        self.assertEqual(creds.get("enrollment_id"), "ENROLL-2026-FMT")

        # Simulate exact frontend copyCredentials template logic
        role_str = creds["role"].upper()
        self.assertEqual(role_str, "STUDENT")

        copied_text = (
            f"RU Examination Portal Credentials:\n"
            f"Name: {creds['user_name']}\n"
            f"Role: {role_str}\n"
            f"Email: {creds['email']}\n"
            f"Internal ID: {creds['internal_id']}\n"
            f"{f'Enrollment ID: {creds.get('enrollment_id')}\\n' if creds.get('enrollment_id') else ''}"
            f"Temporary Password: {creds['temporary_password']}\n"
            f"(Password change required on first sign-in)"
        )
        self.assertIn("Role: STUDENT", copied_text)
        self.assertIn("Name: Student Format Check", copied_text)
        self.assertIn("Enrollment ID: ENROLL-2026-FMT", copied_text)
        self.assertIn("Internal ID: STU-", copied_text)
        self.assertNotIn("None", copied_text)

    def test_force_password_reset_credential_contract(self):
        """Force password reset returns full normalized credential contract and can be copied without crash."""
        self.client.force_authenticate(user=self.admin)
        faculty = User.objects.create_user(
            email="fac.reset@univ.edu",
            password="InitialPassword123!",
            full_name="Prof. Reset Target",
            role=UserRole.FACULTY,
            internal_id="FAC-2026-RST01",
        )

        resp = self.client.post(f"/api/v1/auth/users/{faculty.id}/force-password-reset/")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        data = resp.data["data"]
        self.assertEqual(data["user_name"], "Prof. Reset Target")
        self.assertEqual(data["email"], "fac.reset@univ.edu")
        self.assertEqual(data["role"], "faculty")
        self.assertEqual(data["internal_id"], "FAC-2026-RST01")
        self.assertTrue(len(data["temporary_password"]) >= 12)
        self.assertTrue(data["must_change_password"])

        # Verify copy formatting works cleanly
        role_str = (data.get("role") or "User").upper()
        self.assertEqual(role_str, "FACULTY")
