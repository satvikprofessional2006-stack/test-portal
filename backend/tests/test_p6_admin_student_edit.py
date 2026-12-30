"""
Phase P6 Stage 3 — Admin Student Management & Editing API Test Suite.

Verifies:
1. Admin can update full name.
2. Admin can update email.
3. Admin can update department.
4. Admin can update program.
5. Admin can update semester.
6. Admin can update section.
7. Admin can update batch year.
8. Admin can activate/deactivate student.
9. Partial updates work.
10. Duplicate email is rejected.
11. Invalid department is rejected.
12. Invalid program is rejected.
13. Program from another department is rejected.
14. Invalid semester is rejected.
15. Invalid field types are rejected.
16. Non-admin student cannot update.
17. Faculty cannot update.
18. Proctor cannot update.
19. Unauthenticated request is rejected.
20. Non-student target cannot be changed through this endpoint.
21. Failed academic update rolls back completely.
22. Department/program/enrollment data remain synchronized.
23. Deactivation revokes outstanding refresh tokens.
24. Reactivation preserves account identity.
25. Password fields cannot be mass-assigned.
26. Role cannot be changed through this endpoint.
27. OTP/reset fields cannot be changed.
28. Audit event is generated.
29. Concurrent updates do not leave inconsistent academic state.
"""

import threading
from django.test import TestCase, TransactionTestCase, Client
from django.core.cache import cache
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import User, UserRole, AuthAuditLog, AuthAuditEventType
from academic.models import Department, Program, StudentAcademicEnrollment


class AdminStudentEditBase:
    """Shared fixture setup for student editing tests."""

    def create_fixtures(self):
        cache.clear()
        self.client = Client()
        self.password = "InitialPassw0rd123!"

        # Create academic departments
        self.dept_cse = Department.objects.create(
            code="CSE",
            name="Computer Science and Engineering",
            is_active=True,
        )
        self.dept_ece = Department.objects.create(
            code="ECE",
            name="Electronics and Communication Engineering",
            is_active=True,
        )

        # Create academic programs
        self.prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH_CSE",
            name="B.Tech Computer Science and Engineering",
            total_semesters=8,
            is_active=True,
        )
        self.prog_it = Program.objects.create(
            department=self.dept_cse,
            code="BTECH_IT",
            name="B.Tech Information Technology",
            total_semesters=8,
            is_active=True,
        )
        self.prog_ece = Program.objects.create(
            department=self.dept_ece,
            code="BTECH_ECE",
            name="B.Tech Electronics and Communication",
            total_semesters=8,
            is_active=True,
        )

        # Create Admin
        self.admin = User.objects.create_user(
            email="admin_chief@university.edu",
            password=self.password,
            role=UserRole.ADMIN,
            full_name="Chief Admin",
            is_active=True,
        )

        # Create Student
        self.student = User.objects.create_user(
            email="alice.student@university.edu",
            password=self.password,
            role=UserRole.STUDENT,
            full_name="Alice Smith",
            internal_id="STU-2026-ALICE01",
            enrollment_id="2502140101",
            department=self.dept_cse.name,
            batch_year=2026,
            is_active=True,
        )
        self.enrollment = StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept_cse,
            program=self.prog_cse,
            current_semester=2,
            section="A",
            batch_year=2026,
            roll_number="2502140101",
            is_active=True,
        )

        # Create Faculty
        self.faculty = User.objects.create_user(
            email="prof.sharma@university.edu",
            password=self.password,
            role=UserRole.FACULTY,
            full_name="Prof Sharma",
            is_active=True,
        )

        # Create Proctor
        self.proctor = User.objects.create_user(
            email="proctor.john@university.edu",
            password=self.password,
            role=UserRole.PROCTOR,
            full_name="Proctor John",
            is_active=True,
        )

    def get_jwt_header(self, user):
        refresh = RefreshToken.for_user(user)
        return f"Bearer {str(refresh.access_token)}"


class AdminStudentEditApiTests(TestCase, AdminStudentEditBase):
    def setUp(self):
        self.create_fixtures()
        self.admin_auth = self.get_jwt_header(self.admin)
        self.student_auth = self.get_jwt_header(self.student)
        self.faculty_auth = self.get_jwt_header(self.faculty)
        self.proctor_auth = self.get_jwt_header(self.proctor)

    def tearDown(self):
        cache.clear()

    def test_01_admin_can_update_full_name(self):
        """Admin can update student's full name."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"full_name": "Alice Wonderland"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.assertEqual(self.student.full_name, "Alice Wonderland")
        self.assertEqual(resp.json()["data"]["full_name"], "Alice Wonderland")

    def test_02_admin_can_update_email(self):
        """Admin can update student's email, maintaining user identity."""
        new_email = "alice.wonderland@university.edu"
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"email": new_email},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.assertEqual(self.student.email, new_email)

    def test_03_admin_can_update_department(self):
        """Admin can update department when paired with compatible program."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"department_id": self.dept_ece.id, "program_id": self.prog_ece.id},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(self.student.department, self.dept_ece.name)
        self.assertEqual(self.enrollment.department, self.dept_ece)
        self.assertEqual(self.enrollment.program, self.prog_ece)

    def test_04_admin_can_update_program(self):
        """Admin can update program within the same department."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"program_id": self.prog_it.id},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.program, self.prog_it)

    def test_05_admin_can_update_semester(self):
        """Admin can update current semester."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"semester": 4},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.current_semester, 4)

    def test_06_admin_can_update_section(self):
        """Admin can update academic section."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"section": "B"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.section, "B")

    def test_07_admin_can_update_batch_year(self):
        """Admin can update batch year, synchronized on User and Enrollment."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"batch_year": 2027},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(self.student.batch_year, 2027)
        self.assertEqual(self.enrollment.batch_year, 2027)

    def test_08_admin_can_activate_deactivate_student(self):
        """Admin can toggle is_active on student account and enrollment."""
        # Deactivate
        resp_deact = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"is_active": False},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp_deact.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertFalse(self.student.is_active)
        self.assertFalse(self.enrollment.is_active)

        # Reactivate
        resp_act = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"is_active": True},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp_act.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertTrue(self.student.is_active)
        self.assertTrue(self.enrollment.is_active)

    def test_09_partial_updates_work(self):
        """Partial updates modify only supplied fields without overwriting others."""
        orig_name = self.student.full_name
        orig_email = self.student.email
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"section": "C"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.section, "C")
        self.assertEqual(self.student.full_name, orig_name)
        self.assertEqual(self.student.email, orig_email)

    def test_10_duplicate_email_is_rejected(self):
        """Updating email to one already registered is rejected."""
        User.objects.create_user(
            email="existing@university.edu",
            password=self.password,
            role=UserRole.STUDENT,
            full_name="Bob Existing",
        )
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"email": "existing@university.edu"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already exists", str(resp.json()))

    def test_11_invalid_department_is_rejected(self):
        """Non-existent department ID is rejected."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"department_id": 999999},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_12_invalid_program_is_rejected(self):
        """Non-existent program ID is rejected."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"program_id": 999999},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_13_program_from_another_department_is_rejected(self):
        """Assigning a program that belongs to another department is rejected."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"program_id": self.prog_ece.id},  # ECE program while student department is CSE
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("does not belong to department", str(resp.json()))

    def test_14_invalid_semester_is_rejected(self):
        """Semester <= 0 or exceeding program maximum is rejected."""
        # Non-positive
        resp_zero = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"semester": 0},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp_zero.status_code, status.HTTP_400_BAD_REQUEST)

        # Exceeding program total_semesters (8)
        resp_exceed = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"semester": 10},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp_exceed.status_code, status.HTTP_400_BAD_REQUEST)

    def test_15_invalid_field_types_are_rejected(self):
        """Malformed field types trigger 400 Bad Request."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"batch_year": "not_a_number"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_16_non_admin_student_cannot_update(self):
        """Student role cannot call this endpoint (403 Forbidden)."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"full_name": "Hacked Name"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.student_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_17_faculty_cannot_update(self):
        """Faculty role cannot call this endpoint (403 Forbidden)."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"full_name": "Faculty Modified"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.faculty_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_18_proctor_cannot_update(self):
        """Proctor role cannot call this endpoint (403 Forbidden)."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"full_name": "Proctor Modified"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.proctor_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_19_unauthenticated_request_is_rejected(self):
        """Unauthenticated request is rejected (401 Unauthorized)."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"full_name": "Unauth Modified"},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_20_non_student_target_cannot_be_changed_through_this_endpoint(self):
        """Non-student user ID cannot be edited via students endpoint (400 Bad Request)."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.faculty.id}/",
            {"full_name": "Prof Modified"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("not a student", str(resp.json()).lower())

    def test_21_failed_academic_update_rolls_back_completely(self):
        """Atomic rollback ensures no partial updates if any field validation fails."""
        orig_name = self.student.full_name
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"full_name": "Rollback Test Name", "program_id": 999999},  # Valid name, invalid program
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.student.refresh_from_db()
        self.assertEqual(self.student.full_name, orig_name)  # Name must not be updated

    def test_22_department_program_enrollment_data_remain_synchronized(self):
        """User.department and Enrollment department/program stay perfectly aligned."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {
                "department_id": self.dept_ece.id,
                "program_id": self.prog_ece.id,
                "semester": 3,
                "section": "D",
            },
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.enrollment.refresh_from_db()
        self.assertEqual(self.student.department, self.dept_ece.name)
        self.assertEqual(self.enrollment.department_id, self.dept_ece.id)
        self.assertEqual(self.enrollment.program_id, self.prog_ece.id)
        self.assertEqual(self.enrollment.current_semester, 3)
        self.assertEqual(self.enrollment.section, "D")

    def test_23_deactivation_revokes_outstanding_refresh_tokens(self):
        """Setting is_active=False blacklists student's outstanding refresh tokens."""
        # Student logs in
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "alice.student@university.edu", "password": self.password},
            content_type="application/json",
        )
        refresh_token = login_resp.json()["refresh"]

        # Admin deactivates student
        deact_resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"is_active": False},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(deact_resp.status_code, status.HTTP_200_OK)

        # Refresh token must now fail with 401
        refresh_fail = self.client.post(
            "/api/v1/auth/refresh/",
            {"refresh": refresh_token},
            content_type="application/json",
        )
        self.assertEqual(refresh_fail.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("blacklisted", str(refresh_fail.json()).lower())

    def test_24_reactivation_preserves_account_identity(self):
        """Reactivated student retains login credentials without password change."""
        # Deactivate
        self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"is_active": False},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        # Reactivate
        self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"is_active": True},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        # Student can log in with same password
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "alice.student@university.edu", "password": self.password},
            content_type="application/json",
        )
        self.assertEqual(login_resp.status_code, status.HTTP_200_OK)

    def test_25_password_fields_cannot_be_mass_assigned(self):
        """Password fields in payload are ignored and cannot overwrite student password."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"password": "HackedPassw0rd999!", "new_password": "HackedPassw0rd999!"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        # Login with injected password fails
        login_fail = self.client.post(
            "/api/v1/auth/login/",
            {"email": "alice.student@university.edu", "password": "HackedPassw0rd999!"},
            content_type="application/json",
        )
        self.assertEqual(login_fail.status_code, status.HTTP_401_UNAUTHORIZED)

        # Original password still works
        login_orig = self.client.post(
            "/api/v1/auth/login/",
            {"email": "alice.student@university.edu", "password": self.password},
            content_type="application/json",
        )
        self.assertEqual(login_orig.status_code, status.HTTP_200_OK)

    def test_26_role_cannot_be_changed_through_endpoint(self):
        """Role cannot be escalated or changed via student edit endpoint."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"role": "admin"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, UserRole.STUDENT)

    def test_27_otp_reset_fields_cannot_be_changed(self):
        """Internal/OTP fields cannot be altered via student edit endpoint."""
        orig_internal_id = self.student.internal_id
        orig_enrollment_id = self.student.enrollment_id
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {
                "internal_id": "INJECTED-ID",
                "enrollment_id": "INJECTED-ENR",
                "password_reset_token": "injected_token",
            },
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.student.refresh_from_db()
        self.assertEqual(self.student.internal_id, orig_internal_id)
        self.assertEqual(self.student.enrollment_id, orig_enrollment_id)
        self.assertEqual(self.student.password_reset_token, "")

    def test_28_audit_event_is_generated(self):
        """STUDENT_UPDATED audit entry is logged with safe metadata."""
        resp = self.client.patch(
            f"/api/v1/auth/students/{self.student.id}/",
            {"full_name": "Audited Student", "section": "Z"},
            content_type="application/json",
            HTTP_AUTHORIZATION=self.admin_auth,
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        audit = AuthAuditLog.objects.filter(
            event_type=AuthAuditEventType.STUDENT_UPDATED,
            email=self.student.email,
        ).order_by("-timestamp").first()
        self.assertIsNotNone(audit)
        details = audit.details
        self.assertEqual(details["student_id"], self.student.id)
        self.assertIn("full_name", details["changed_fields"])
        self.assertIn("section", details["changed_fields"])
        self.assertNotIn("password", str(details))


class AdminStudentEditConcurrencyTests(TransactionTestCase, AdminStudentEditBase):
    """Multi-threaded concurrency tests using real transactions."""

    def setUp(self):
        self.create_fixtures()
        self.admin_auth = self.get_jwt_header(self.admin)

    def tearDown(self):
        cache.clear()
        from django.db import connections
        connections.close_all()

    def test_29_concurrent_updates_do_not_leave_inconsistent_academic_state(self):
        """Simultaneous updates to the same student execute safely without data corruption."""
        client1 = Client()
        client2 = Client()

        results = []

        def worker1():
            try:
                resp = client1.patch(
                    f"/api/v1/auth/students/{self.student.id}/",
                    {"section": "B", "semester": 3},
                    content_type="application/json",
                    HTTP_AUTHORIZATION=self.admin_auth,
                )
                results.append(resp.status_code)
            finally:
                from django.db import connections
                connections.close_all()

        def worker2():
            try:
                resp = client2.patch(
                    f"/api/v1/auth/students/{self.student.id}/",
                    {"section": "C", "semester": 4},
                    content_type="application/json",
                    HTTP_AUTHORIZATION=self.admin_auth,
                )
                results.append(resp.status_code)
            finally:
                from django.db import connections
                connections.close_all()

        t1 = threading.Thread(target=worker1)
        t2 = threading.Thread(target=worker2)

        t1.start()
        t2.start()

        t1.join()
        t2.join()

        self.assertEqual(len(results), 2)
        for code in results:
            self.assertEqual(code, status.HTTP_200_OK)

        self.student.refresh_from_db()
        self.enrollment.refresh_from_db()

        # Consistent academic state
        self.assertEqual(self.enrollment.department, self.dept_cse)
        self.assertIn(self.enrollment.section, ["B", "C"])
        self.assertIn(self.enrollment.current_semester, [3, 4])
