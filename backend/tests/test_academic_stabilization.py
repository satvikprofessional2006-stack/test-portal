"""
Academic Hierarchy Module — Deep Stabilization, Security, and Integrity Test Suite.

Verifies:
1. Canonical hierarchy CRUD operations.
2. Relational cross-checks (Department, Program, Subject, Faculty Assignment, Student Enrollment).
3. Semester bounds and Program total_semesters reduction protection.
4. Delete protection (preventing accidental cascade deletion of active academic structures).
5. Query parameter tampering and data leak isolation.
6. Role-based authorization and horizontal privilege escalation prevention.
7. Concurrency and duplicate constraint enforcement.
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole
from academic.models import (
    Department,
    Program,
    Subject,
    FacultySubjectAssignment,
    StudentAcademicEnrollment,
)


class AcademicHierarchyStabilizationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Users
        self.chief_admin = User.objects.create_user(
            email="admin_audit@university.edu",
            password="AdminPass123!",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )

        self.faculty_cse = User.objects.create_user(
            email="prof_cse@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Sharma CSE",
            role=UserRole.FACULTY,
        )

        self.faculty_ece = User.objects.create_user(
            email="prof_ece@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Verma ECE",
            role=UserRole.FACULTY,
        )

        self.proctor = User.objects.create_user(
            email="proctor_audit@university.edu",
            password="ProctorPass123!",
            full_name="Proctor User",
            role=UserRole.PROCTOR,
        )

        self.student_1 = User.objects.create_user(
            email="student_cse_1@university.edu",
            password="StudentPass123!",
            full_name="Alice Student",
            role=UserRole.STUDENT,
        )

        self.student_2 = User.objects.create_user(
            email="student_cse_2@university.edu",
            password="StudentPass123!",
            full_name="Bob Student",
            role=UserRole.STUDENT,
        )

        # Baseline Hierarchy
        self.dept_cse = Department.objects.create(code="CSE", name="Computer Science and Engineering")
        self.dept_ece = Department.objects.create(code="ECE", name="Electronics and Communication Engineering")

        self.prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH-CSE",
            name="B.Tech Computer Science",
            degree_type="B.Tech",
            total_semesters=8,
        )

        self.prog_ece = Program.objects.create(
            department=self.dept_ece,
            code="BTECH-ECE",
            name="B.Tech Electronics",
            degree_type="B.Tech",
            total_semesters=8,
        )

        self.subj_dbms = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS301",
            name="Database Management Systems",
            semester=3,
            credits=4,
        )

    # ─── 1. Canonical Hierarchy CRUD ──────────────────────────────────────────

    def test_canonical_hierarchy_creation(self):
        """Admin can create clean, well-formed hierarchy entities."""
        self.client.force_authenticate(user=self.chief_admin)

        # Create Subject in Semester 4
        res = self.client.post("/api/v1/academic/subjects/", {
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "code": "CS401",
            "name": "Design & Analysis of Algorithms",
            "semester": 4,
            "credits": 4,
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["code"], "CS401")
        self.assertEqual(res.data["semester"], 4)

        # Assign Faculty
        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_cse.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": res.data["id"],
            "semester": 4,
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Enroll Student
        res = self.client.post("/api/v1/academic/student-enrollments/", {
            "student": self.student_1.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "current_semester": 4,
            "section": "A",
            "roll_number": "CSE2026_001",
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    # ─── 2. Delete Protection ────────────────────────────────────────────────

    def test_delete_department_blocked_when_has_programs_or_subjects(self):
        """Deleting a department with active child programs or subjects is safely blocked."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.delete(f"/api/v1/academic/departments/{self.dept_cse.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot delete department", str(res.data))
        # Ensure department was NOT deleted
        self.assertTrue(Department.objects.filter(id=self.dept_cse.id).exists())

    def test_delete_program_blocked_when_has_subjects_or_students(self):
        """Deleting a program with active subjects or enrolled students is safely blocked."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.delete(f"/api/v1/academic/programs/{self.prog_cse.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot delete program", str(res.data))
        self.assertTrue(Program.objects.filter(id=self.prog_cse.id).exists())

    def test_delete_subject_blocked_when_has_active_faculty_assignments(self):
        """Deleting a subject with active faculty assignments is safely blocked."""
        self.client.force_authenticate(user=self.chief_admin)

        # Create active assignment
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_cse,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            academic_year="2026-27",
        )

        res = self.client.delete(f"/api/v1/academic/subjects/{self.subj_dbms.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot delete subject", str(res.data))
        self.assertTrue(Subject.objects.filter(id=self.subj_dbms.id).exists())

    # ─── 3. Semester Bounds & Reduction Protection ───────────────────────────

    def test_subject_semester_exceeding_program_total_semesters_rejected(self):
        """Subject cannot be configured for semester greater than program total semesters."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.post("/api/v1/academic/subjects/", {
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "code": "CS999",
            "name": "Impossible Semester Subject",
            "semester": 9,  # Program total_semesters is 8
            "credits": 4,
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exceeds program", str(res.data))

    def test_subject_invalid_semester_zero_rejected(self):
        """Subject cannot have semester < 1."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.post("/api/v1/academic/subjects/", {
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "code": "CS000",
            "name": "Zero Semester",
            "semester": 0,
            "credits": 4,
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_program_total_semesters_reduction_blocked_if_subjects_exist(self):
        """Cannot reduce program total semesters below the semester of existing subjects."""
        self.client.force_authenticate(user=self.chief_admin)

        # Subject CS301 is in Semester 3
        # Attempt to reduce program total_semesters to 2
        res = self.client.patch(f"/api/v1/academic/programs/{self.prog_cse.id}/", {
            "total_semesters": 2,
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Cannot reduce total semesters", str(res.data))

    # ─── 4. Relational Integrity Checks ──────────────────────────────────────

    def test_cross_department_subject_rejected(self):
        """Subject cannot claim Program from Department B while set to Department A."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.post("/api/v1/academic/subjects/", {
            "department": self.dept_cse.id,
            "program": self.prog_ece.id,  # ECE belongs to Dept ECE, not CSE
            "code": "CS_INVALID",
            "name": "Invalid Cross Dept",
            "semester": 1,
            "credits": 4,
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("does not belong to Department", str(res.data))

    def test_cross_department_faculty_assignment_rejected(self):
        """Faculty assignment with mismatched Program/Department or Subject/Department is rejected."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_cse.id,
            "department": self.dept_cse.id,
            "program": self.prog_ece.id,  # ECE Program
            "subject": self.subj_dbms.id,
            "semester": 3,
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("does not belong to Department", str(res.data))

    def test_student_enrollment_invalid_semester_rejected(self):
        """Student enrollment cannot exceed program total semesters."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.post("/api/v1/academic/student-enrollments/", {
            "student": self.student_1.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "current_semester": 10,  # Exceeds total_semesters (8)
            "section": "A",
            "roll_number": "CSE_BAD_SEM",
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exceeds program", str(res.data))

    # ─── 5. Query Tampering & Data Leak Prevention ───────────────────────────

    def test_query_filter_mismatched_dept_and_program_returns_empty(self):
        """Querying subjects with department=CSE & program=ECE returns empty (zero data leak)."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.get(f"/api/v1/academic/subjects/?department={self.dept_cse.id}&program={self.prog_ece.id}")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        results = res.data.get("results", res.data)
        self.assertEqual(len(results), 0)

    def test_query_filter_semester_exceeding_program_returns_empty(self):
        """Querying subjects with semester=99 returns empty."""
        self.client.force_authenticate(user=self.chief_admin)

        res = self.client.get(f"/api/v1/academic/subjects/?program={self.prog_cse.id}&semester=99")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        results = res.data.get("results", res.data)
        self.assertEqual(len(results), 0)

    # ─── 6. Role Authorization & Privilege Escalation ────────────────────────

    def test_faculty_cannot_create_or_modify_departments(self):
        """Faculty cannot create or delete departments."""
        self.client.force_authenticate(user=self.faculty_cse)

        # Attempt create
        res = self.client.post("/api/v1/academic/departments/", {"code": "NEW_DEPT", "name": "New Dept"})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        # Attempt delete
        res = self.client.delete(f"/api/v1/academic/departments/{self.dept_cse.id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_faculty_cannot_create_or_modify_programs(self):
        """Faculty cannot create or delete programs."""
        self.client.force_authenticate(user=self.faculty_cse)

        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept_cse.id,
            "code": "ILLEGAL_PROG",
            "name": "Illegal Program",
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_faculty_cannot_assign_faculty_or_enroll_students(self):
        """Faculty cannot assign faculty or enroll students."""
        self.client.force_authenticate(user=self.faculty_cse)

        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_cse.id,
            "department": self.dept_cse.id,
            "subject": self.subj_dbms.id,
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        res = self.client.post("/api/v1/academic/student-enrollments/", {
            "student": self.student_1.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_proctor_and_student_blocked_from_academic_hierarchy(self):
        """Proctors and students cannot access academic management endpoints."""
        for user in [self.proctor, self.student_1]:
            self.client.force_authenticate(user=user)
            res = self.client.get("/api/v1/academic/departments/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ─── 7. Duplicate Prevention ─────────────────────────────────────────────

    def test_duplicate_faculty_assignment_rejected(self):
        """Cannot create duplicate active assignment for the same faculty, subject, and academic year."""
        self.client.force_authenticate(user=self.chief_admin)

        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_cse,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            academic_year="2026-27",
            is_active=True,
        )

        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_cse.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        error_str = str(res.data).lower()
        self.assertTrue("unique" in error_str or "already actively assigned" in error_str)
