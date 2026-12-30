import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from rest_framework.test import APITestCase
from rest_framework import status
from accounts.models import User, UserRole
from academic.models import Department, Program, Subject, FacultySubjectAssignment, StudentAcademicEnrollment


class RosterAndAccountsLinkingTests(APITestCase):
    """
    Validates that:
    1. /api/v1/auth/students/ correctly returns all students (unpaginated) with academic details and search.
    2. /api/v1/auth/users/ supports pagination controls (page_size, page) as well as pagination=false.
    3. Bulk imported or newly created student accounts immediately appear in both directories.
    """

    def setUp(self):
        self.admin = User.objects.create(
            email="admin_roster@univ.edu",
            role=UserRole.ADMIN,
            full_name="Chief Admin",
            internal_id="ADMIN001",
        )
        self.admin.set_password("pass123")
        self.admin.save()

        self.dept = Department.objects.create(name="Computer Science", code="CSE")
        self.prog = Program.objects.create(
            name="B.Tech Computer Science",
            code="BTECH_CSE",
            department=self.dept,
            total_semesters=8,
        )

        # Create 60 student accounts to test pagination thresholds (> 50)
        self.students = []
        for i in range(1, 61):
            email = f"student_{i:03d}@univ.edu"
            st = User.objects.create(
                email=email,
                role=UserRole.STUDENT,
                full_name=f"Student {i:03d}",
                internal_id=f"STU{i:03d}",
                enrollment_id=f"2026CSE{i:03d}",
            )
            st.set_password("pass123")
            st.save()

            StudentAcademicEnrollment.objects.create(
                student=st,
                department=self.dept,
                program=self.prog,
                current_semester=4,
                section="A",
                roll_number=f"2026CSE{i:03d}",
                academic_year="2026-2027",
            )
            self.students.append(st)

        self.client.force_authenticate(user=self.admin)

    def test_admin_students_view_returns_all_candidates(self):
        """Verify /api/v1/auth/students/ returns all 60 students without pagination capping."""
        url = "/api/v1/auth/students/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Check envelope
        self.assertTrue(response.data.get("success"))
        data = response.data.get("data") or response.data.get("results")
        self.assertEqual(len(data), 60)
        self.assertEqual(response.data.get("count"), 60)

        # Verify academic profile mapping is present
        first = data[0]
        self.assertIn("academic_scope", first)
        self.assertIn("roll_number", first)
        self.assertTrue(bool(first.get("roll_number") or first.get("enrollment_id")))

    def test_admin_students_search_filtering(self):
        """Verify search query filters students by email, roll number, and name."""
        url = "/api/v1/auth/students/?search=student_042@univ.edu"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("data")
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["email"], "student_042@univ.edu")

        # Search by roll number
        url = "/api/v1/auth/students/?search=2026CSE025"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data.get("data")
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["email"], "student_025@univ.edu")

    def test_admin_users_view_pagination_controls(self):
        """Verify /api/v1/auth/users/ supports page_size and returns total count."""
        # 60 students + 1 admin = 61 users
        url = "/api/v1/auth/users/?page=1&page_size=25"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 61)
        self.assertEqual(len(response.data["results"]), 25)

        # Page 3
        url = "/api/v1/auth/users/?page=3&page_size=25"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data["results"]), 11)

    def test_admin_users_view_unpaginated(self):
        """Verify /api/v1/auth/users/?pagination=false returns all users in results array."""
        url = "/api/v1/auth/users/?pagination=false&role=student"
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 60)
        self.assertEqual(len(response.data["results"]), 60)
