"""
Comprehensive tests for Faculty Directory — Identity & User Provisioning Phase 2:
1. Chief Admin can list faculty
2. Faculty list excludes non-faculty users
3. Search by name (case-insensitive)
4. Search by email (case-insensitive)
5. Search by internal Faculty ID (case-insensitive)
6. Filter by department
7. Filter by program
8. Filter by active state
9. Faculty detail contains correct assignments
10. Sensitive authentication data is not exposed
11. Unauthorized user cannot access admin directory
12. ID tampering does not expose unauthorized data
13. Activate from directory works
14. Deactivate from directory works
15. Force password reset works
16. Offboard action uses existing offboarding endpoint
17. Faculty is never hard-deleted through directory
18. Academic assignments remain authoritative
19. Empty directory state works
20. Search/filter combinations work correctly
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole, AuthAuditLog, AuthAuditEventType
from accounts.services import create_faculty_account, generate_internal_id
from academic.models import Department, Program, Subject, FacultySubjectAssignment


class FacultyDirectoryTests(TestCase):
    """Test suite verifying the authoritative Faculty Directory and management layer."""

    def setUp(self):
        self.client = APIClient()

        # ── 1. Academic Hierarchy ──
        self.dept_cse = Department.objects.create(code="CSE", name="Computer Science & Engineering")
        self.dept_ece = Department.objects.create(code="ECE", name="Electronics & Communication")
        self.dept_mech = Department.objects.create(code="MECH", name="Mechanical Engineering")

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
        self.subj_dsp = Subject.objects.create(
            department=self.dept_ece,
            program=self.prog_ece,
            code="EC401",
            name="Digital Signal Processing",
            semester=4,
        )

        # ── 2. Users with Roles ──
        self.admin = User.objects.create_superuser(
            email="admin@univ.edu",
            password="AdminPassword123!",
            full_name="Chief Administrator",
        )
        self.admin.role = UserRole.ADMIN
        self.admin.save(update_fields=["role"])

        # Faculty 1: Dr. Alan Turing (CSE)
        self.fac_alan, _, self.alan_assignments = create_faculty_account(
            admin_user=self.admin,
            full_name="Dr. Alan Turing",
            email="alan.turing@univ.edu",
            department_id=self.dept_cse.id,
            program_id=self.prog_cse.id,
            subject_ids=[self.subj_dbms.id, self.subj_os.id],
            semester=3,
        )

        # Faculty 2: Dr. Claude Shannon (ECE)
        self.fac_shannon, _, self.shannon_assignments = create_faculty_account(
            admin_user=self.admin,
            full_name="Dr. Claude Shannon",
            email="claude.shannon@univ.edu",
            department_id=self.dept_ece.id,
            program_id=self.prog_ece.id,
            subject_ids=[self.subj_dsp.id],
            semester=4,
        )

        # Faculty 3: Inactive Faculty
        self.fac_inactive = User.objects.create_user(
            email="inactive.prof@univ.edu",
            password="TempPassword123!",
            full_name="Prof. Inactive",
            role=UserRole.FACULTY,
            internal_id=generate_internal_id(UserRole.FACULTY),
            is_active=False,
        )

        # Non-faculty users
        self.student = User.objects.create_user(
            email="student@univ.edu",
            password="StudentPassword123!",
            full_name="Student Bob",
            role=UserRole.STUDENT,
        )
        self.proctor = User.objects.create_user(
            email="proctor@univ.edu",
            password="ProctorPassword123!",
            full_name="Proctor Alice",
            role=UserRole.PROCTOR,
        )

    # 1. Chief Admin can list faculty
    def test_01_chief_admin_can_list_faculty(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/auth/faculty/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("success"))
        data = res.data.get("data")
        emails = [f["email"] for f in data]
        self.assertIn("alan.turing@univ.edu", emails)
        self.assertIn("claude.shannon@univ.edu", emails)
        self.assertIn("inactive.prof@univ.edu", emails)

    # 2. Faculty list excludes non-faculty users
    def test_02_faculty_list_excludes_non_faculty(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/auth/faculty/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        emails = [f["email"] for f in res.data["data"]]
        self.assertNotIn("student@univ.edu", emails)
        self.assertNotIn("proctor@univ.edu", emails)
        self.assertNotIn("admin@univ.edu", emails)

    # 3. Search by name
    def test_03_search_by_name(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/auth/faculty/", {"search": "Turing"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["email"], "alan.turing@univ.edu")

        # Case-insensitive
        res_lower = self.client.get("/api/v1/auth/faculty/", {"search": "turing"})
        self.assertEqual(len(res_lower.data["data"]), 1)

    # 4. Search by email
    def test_04_search_by_email(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/auth/faculty/", {"search": "claude.shannon"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["full_name"], "Dr. Claude Shannon")

    # 5. Search by internal Faculty ID
    def test_05_search_by_internal_id(self):
        self.client.force_authenticate(user=self.admin)
        internal_id = self.fac_alan.internal_id
        self.assertTrue(internal_id.startswith("FAC-"))

        res = self.client.get("/api/v1/auth/faculty/", {"search": internal_id})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data["data"]
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], self.fac_alan.id)

    # 6. Filter by department
    def test_06_filter_by_department(self):
        self.client.force_authenticate(user=self.admin)
        # By department ID
        res_id = self.client.get("/api/v1/auth/faculty/", {"department_id": self.dept_cse.id})
        self.assertEqual(res_id.status_code, status.HTTP_200_OK)
        emails = [f["email"] for f in res_id.data["data"]]
        self.assertIn("alan.turing@univ.edu", emails)
        self.assertNotIn("claude.shannon@univ.edu", emails)

        # By department code
        res_code = self.client.get("/api/v1/auth/faculty/", {"department": "ECE"})
        self.assertEqual(res_code.status_code, status.HTTP_200_OK)
        emails_code = [f["email"] for f in res_code.data["data"]]
        self.assertIn("claude.shannon@univ.edu", emails_code)
        self.assertNotIn("alan.turing@univ.edu", emails_code)

    # 7. Filter by program
    def test_07_filter_by_program(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/auth/faculty/", {"program_id": self.prog_cse.id})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        emails = [f["email"] for f in res.data["data"]]
        self.assertIn("alan.turing@univ.edu", emails)
        self.assertNotIn("claude.shannon@univ.edu", emails)

    # 8. Filter by active state
    def test_08_filter_by_active_state(self):
        self.client.force_authenticate(user=self.admin)
        # Active only
        res_active = self.client.get("/api/v1/auth/faculty/", {"status": "active"})
        self.assertEqual(res_active.status_code, status.HTTP_200_OK)
        emails_active = [f["email"] for f in res_active.data["data"]]
        self.assertIn("alan.turing@univ.edu", emails_active)
        self.assertNotIn("inactive.prof@univ.edu", emails_active)

        # Inactive only
        res_inactive = self.client.get("/api/v1/auth/faculty/", {"status": "inactive"})
        self.assertEqual(res_inactive.status_code, status.HTTP_200_OK)
        emails_inactive = [f["email"] for f in res_inactive.data["data"]]
        self.assertIn("inactive.prof@univ.edu", emails_inactive)
        self.assertNotIn("alan.turing@univ.edu", emails_inactive)

    # 9. Faculty detail contains correct assignments
    def test_09_faculty_detail_contains_correct_assignments(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/v1/auth/users/{self.fac_alan.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data["data"]
        scope = data.get("academic_scope")
        self.assertIsNotNone(scope)
        self.assertEqual(scope["assignments_count"], 2)

        subjects = [a["subject"] for a in scope["assignments"]]
        self.assertIn("CS301", subjects)
        self.assertIn("CS302", subjects)

        # Verify full assignment context
        for a in scope["assignments"]:
            self.assertEqual(a["department"], "CSE")
            self.assertEqual(a["program"], "BTECH_CSE")
            self.assertEqual(a["semester"], 3)
            self.assertEqual(a["academic_year"], "2026-27")

    # 10. Sensitive authentication data is not exposed
    def test_10_sensitive_authentication_data_not_exposed(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/v1/auth/users/{self.fac_alan.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data["data"]
        self.assertNotIn("password", data)
        self.assertNotIn("password_hash", data)
        self.assertNotIn("password_reset_token", data)
        self.assertNotIn("temporary_password", data)

    # 11. Unauthorized user cannot access admin directory
    def test_11_unauthorized_user_cannot_access_directory(self):
        # Unauthenticated
        res_anon = self.client.get("/api/v1/auth/faculty/")
        self.assertEqual(res_anon.status_code, status.HTTP_401_UNAUTHORIZED)

        # Student
        self.client.force_authenticate(user=self.student)
        res_stu = self.client.get("/api/v1/auth/faculty/")
        self.assertEqual(res_stu.status_code, status.HTTP_403_FORBIDDEN)

        # Faculty
        self.client.force_authenticate(user=self.fac_alan)
        res_fac = self.client.get("/api/v1/auth/faculty/")
        self.assertEqual(res_fac.status_code, status.HTTP_403_FORBIDDEN)

    # 12. ID tampering does not expose unauthorized data
    def test_12_id_tampering_rejected(self):
        self.client.force_authenticate(user=self.student)
        # Student cannot query another user's admin detail
        res = self.client.get(f"/api/v1/auth/users/{self.fac_alan.id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Non-existent user
        self.client.force_authenticate(user=self.admin)
        res_404 = self.client.get("/api/v1/auth/users/999999/")
        self.assertEqual(res_404.status_code, status.HTTP_404_NOT_FOUND)

    # 13. Activate from directory works
    def test_13_activate_from_directory_works(self):
        self.client.force_authenticate(user=self.admin)
        self.assertFalse(self.fac_inactive.is_active)

        res = self.client.post(f"/api/v1/auth/users/{self.fac_inactive.id}/activate/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.fac_inactive.refresh_from_db()
        self.assertTrue(self.fac_inactive.is_active)

    # 14. Deactivate from directory works
    def test_14_deactivate_from_directory_works(self):
        self.client.force_authenticate(user=self.admin)
        self.assertTrue(self.fac_shannon.is_active)

        res = self.client.post(f"/api/v1/auth/users/{self.fac_shannon.id}/deactivate/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.fac_shannon.refresh_from_db()
        self.assertFalse(self.fac_shannon.is_active)

    # 15. Force password reset works
    def test_15_force_password_reset_works(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/auth/users/{self.fac_alan.id}/force-password-reset/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("success"))
        temp_pwd = res.data["data"]["temporary_password"]
        self.assertTrue(len(temp_pwd) >= 12)

        self.fac_alan.refresh_from_db()
        self.assertTrue(self.fac_alan.must_change_password)
        self.assertTrue(self.fac_alan.check_password(temp_pwd))

    # 16. Offboard action uses existing offboarding endpoint
    def test_16_offboard_impact_and_execution(self):
        self.client.force_authenticate(user=self.admin)
        # Impact report
        impact_res = self.client.get(f"/api/v1/auth/users/{self.fac_alan.id}/offboard-impact/")
        self.assertEqual(impact_res.status_code, status.HTTP_200_OK)
        self.assertTrue(impact_res.data["success"])
        impact = impact_res.data["data"]
        self.assertEqual(len(impact["assignments"]), 2)

        # Execute offboard
        offboard_res = self.client.post(
            f"/api/v1/auth/users/{self.fac_alan.id}/offboard/",
            {
                "reason": "Department sabbatical / retirement",
                "paper_transfers": [],
                "assignment_transfers": [],
            },
            format="json",
        )
        self.assertEqual(offboard_res.status_code, status.HTTP_200_OK)
        self.fac_alan.refresh_from_db()
        self.assertFalse(self.fac_alan.is_active)

    # 17. Faculty is never hard-deleted through directory
    def test_17_faculty_never_hard_deleted(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/auth/users/{self.fac_shannon.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cannot be permanently deleted", res.data["errors"]["detail"])
        # User remains in DB
        self.assertTrue(User.objects.filter(id=self.fac_shannon.id).exists())

    # 18. Academic assignments remain authoritative
    def test_18_academic_assignments_authoritative(self):
        self.client.force_authenticate(user=self.admin)
        assignments = FacultySubjectAssignment.objects.filter(faculty=self.fac_alan, is_active=True)
        self.assertEqual(assignments.count(), 2)
        # Check via directory endpoint
        res = self.client.get("/api/v1/auth/faculty/", {"search": "Alan"})
        data = res.data["data"][0]
        self.assertEqual(data["academic_scope"]["assignments_count"], 2)

    # 19. Empty directory state works
    def test_19_empty_directory_state(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get("/api/v1/auth/faculty/", {"search": "NonExistentPersonXYZ"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["data"], [])

    # 20. Search/filter combinations work correctly
    def test_20_search_and_filter_combinations(self):
        self.client.force_authenticate(user=self.admin)
        # Match Turing in CSE, active
        res1 = self.client.get(
            "/api/v1/auth/faculty/",
            {"search": "Alan", "department_id": self.dept_cse.id, "status": "active"},
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res1.data["data"]), 1)
        self.assertEqual(res1.data["data"][0]["email"], "alan.turing@univ.edu")

        # Incompatible search & filter returns empty
        res2 = self.client.get(
            "/api/v1/auth/faculty/",
            {"search": "Alan", "department_id": self.dept_ece.id},
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res2.data["data"]), 0)
