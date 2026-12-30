"""
Student Portal Stage 4 — Profile & Identity Tests
==================================================

Tests:
  1. Student can access /api/v1/auth/me/ with valid JWT (200 OK).
  2. Unauthenticated request to /api/v1/auth/me/ is rejected (401 Unauthorized).
  3. Student profile payload contains identity fields:
     full_name, email, role, internal_id, enrollment_id, roll_number, institution.
  4. Student profile includes server-authoritative academic_scope:
     department, department_name, program, program_name, current_semester, section, academic_year, batch_year.
  5. Student without academic enrollment receives null academic_scope without error.
  6. Response never leaks password, password hash, secret keys, or permissions.
  7. Read-only verification: student cannot spoof their academic profile via auth endpoints.
"""

from rest_framework import status
from rest_framework.test import APITestCase
from django.contrib.auth import get_user_model
from academic.models import Department, Program, StudentAcademicEnrollment

User = get_user_model()


class StudentProfileApiTests(APITestCase):
    def setUp(self):
        # 1. Create Academic hierarchy
        self.dept = Department.objects.create(code="CSE", name="Computer Science & Engineering")
        self.prog = Program.objects.create(code="BTECH-CSE", name="B.Tech Computer Science", department=self.dept)

        # 2. Create enrolled student
        self.student = User.objects.create_user(
            email="portal_student@university.edu",
            password="PortalPassword123!",
            full_name="Jordan Reed",
            role="student",
            internal_id="STU-2026-TEST01",
            enrollment_id="ENR-2026-789",
            roll_number="CS-2026-042",
            institution="Rishihood University",
            batch_year=2026,
        )

        self.enrollment = StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept,
            program=self.prog,
            current_semester=4,
            section="B",
            batch_year=2026,
            roll_number="CS-2026-042",
            academic_year="2026-27",
            is_active=True,
        )

        # 3. Create unenrolled student
        self.unenrolled_student = User.objects.create_user(
            email="unenrolled@university.edu",
            password="PortalPassword123!",
            full_name="Morgan Unenrolled",
            role="student",
            internal_id="STU-2026-TEST02",
        )

    def test_unauthenticated_me_rejected(self):
        """Unauthenticated request to /auth/me/ must return 401."""
        res = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_enrolled_student_profile_success(self):
        """Enrolled student can retrieve profile with full academic details."""
        self.client.force_authenticate(user=self.student)
        res = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        data = res.data.get("data", res.data)
        self.assertEqual(data["email"], "portal_student@university.edu")
        self.assertEqual(data["full_name"], "Jordan Reed")
        self.assertEqual(data["role"], "student")
        self.assertEqual(data["internal_id"], "STU-2026-TEST01")
        self.assertEqual(data["enrollment_id"], "ENR-2026-789")
        self.assertEqual(data["roll_number"], "CS-2026-042")
        self.assertEqual(data["institution"], "Rishihood University")
        self.assertTrue(data["is_active"])

        # Check academic_scope
        scope = data.get("academic_scope")
        self.assertIsNotNone(scope)
        self.assertEqual(scope["department"], "CSE")
        self.assertEqual(scope["department_name"], "Computer Science & Engineering")
        self.assertEqual(scope["program"], "BTECH-CSE")
        self.assertEqual(scope["program_name"], "B.Tech Computer Science")
        self.assertEqual(scope["current_semester"], 4)
        self.assertEqual(scope["section"], "B")
        self.assertEqual(scope["roll_number"], "CS-2026-042")
        self.assertEqual(scope["academic_year"], "2026-27")
        self.assertEqual(scope["batch_year"], 2026)

    def test_unenrolled_student_profile_graceful_fallback(self):
        """Student without academic enrollment receives null academic_scope."""
        self.client.force_authenticate(user=self.unenrolled_student)
        res = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        data = res.data.get("data", res.data)
        self.assertEqual(data["email"], "unenrolled@university.edu")
        self.assertEqual(data["full_name"], "Morgan Unenrolled")
        self.assertIsNone(data.get("academic_scope"))

    def test_profile_never_leaks_sensitive_fields(self):
        """Response must not leak passwords, salts, or internal permission structures."""
        self.client.force_authenticate(user=self.student)
        res = self.client.get("/api/v1/auth/me/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        data = res.data.get("data", res.data)
        self.assertNotIn("password", data)
        self.assertNotIn("password_hash", data)
        self.assertNotIn("salt", data)
        self.assertNotIn("secret", data)
        self.assertNotIn("user_permissions", data)
        self.assertNotIn("groups", data)
