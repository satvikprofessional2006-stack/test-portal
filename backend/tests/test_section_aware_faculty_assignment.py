"""
Section-Aware Faculty Subject Assignment Test Suite.

Validates Stage 1 requirements:
1. Valid section-aware faculty assignment succeeds.
2. Existing faculty assignment behavior remains compatible.
3. Faculty can be assigned to Section A.
4. Same faculty can separately be assigned to Section B.
5. Different faculty can be assigned to different sections of the same subject.
6. Exact duplicate assignment is rejected.
7. Same faculty + same subject + different section is allowed.
8. Invalid academic combinations are rejected.
9. Invalid section values are handled using the existing section rules.
10. Chief Admin can manage faculty assignments.
11. Unauthorized users cannot create assignments.
12. Existing faculty assignment authorization remains intact.
13. Faculty "my subjects" returns the correct section context.
14. Multiple assignments for the same subject are represented correctly.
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
)


class SectionAwareFacultyAssignmentTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Users
        self.admin = User.objects.create_user(
            email="admin_stage1@university.edu",
            password="AdminPass123!",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )

        self.faculty_a = User.objects.create_user(
            email="faculty_a@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Alice CSE",
            role=UserRole.FACULTY,
        )

        self.faculty_b = User.objects.create_user(
            email="faculty_b@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Bob CSE",
            role=UserRole.FACULTY,
        )

        self.student = User.objects.create_user(
            email="student_stage1@university.edu",
            password="StudentPass123!",
            full_name="Student Charlie",
            role=UserRole.STUDENT,
        )

        self.proctor = User.objects.create_user(
            email="proctor_stage1@university.edu",
            password="ProctorPass123!",
            full_name="Proctor Dave",
            role=UserRole.PROCTOR,
        )

        # Academic Hierarchy
        self.dept_cse = Department.objects.create(
            code="CSE",
            name="Computer Science and Engineering",
        )
        self.dept_ece = Department.objects.create(
            code="ECE",
            name="Electronics and Communication Engineering",
        )

        self.prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH_CSE",
            university_enrollment_program_code="101",
            name="B.Tech Computer Science and Engineering",
            degree_type="B.Tech",
            total_semesters=8,
        )

        self.prog_ece = Program.objects.create(
            department=self.dept_ece,
            code="BTECH_ECE",
            university_enrollment_program_code="102",
            name="B.Tech Electronics and Communication Engineering",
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

        self.subj_os = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS302",
            name="Operating Systems",
            semester=3,
            credits=4,
        )

    # ─── 1. Assignment Creation & Section Awareness ────────────────────────────

    def test_01_valid_section_aware_faculty_assignment_succeeds(self):
        """Chief Admin creates a valid section-aware faculty assignment."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["section"], "A")
        self.assertEqual(res.data["subject_code"], "CS301")

        assignment = FacultySubjectAssignment.objects.get(id=res.data["id"])
        self.assertEqual(assignment.section, "A")
        self.assertEqual(assignment.faculty, self.faculty_a)
        self.assertEqual(assignment.subject, self.subj_dbms)

    def test_02_legacy_assignment_without_section_remains_compatible(self):
        """Creating an assignment without section field defaults cleanly to empty string."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["section"], "")

        # Verify DB record
        assignment = FacultySubjectAssignment.objects.get(id=res.data["id"])
        self.assertEqual(assignment.section, "")
        self.assertTrue(assignment.is_active)

    def test_03_faculty_assigned_to_section_a(self):
        """Faculty member can be assigned explicitly to Section A."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["section"], "A")

    def test_04_same_faculty_separately_assigned_to_section_b(self):
        """Same faculty can be assigned to Section B as a distinct separate record."""
        self.client.force_authenticate(user=self.admin)
        res_a = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_a.status_code, status.HTTP_201_CREATED)

        res_b = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "B",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_b.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_b.data["section"], "B")

        # Two distinct records exist for the same faculty
        assignments = FacultySubjectAssignment.objects.filter(
            faculty=self.faculty_a, subject=self.subj_dbms, is_active=True
        ).order_by("section")
        self.assertEqual(assignments.count(), 2)
        self.assertEqual(assignments[0].section, "A")
        self.assertEqual(assignments[1].section, "B")

    def test_05_different_faculty_assigned_to_different_sections(self):
        """Faculty A -> DBMS Sec A, Faculty B -> DBMS Sec B."""
        self.client.force_authenticate(user=self.admin)
        res_a = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_a.status_code, status.HTTP_201_CREATED)

        res_b = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_b.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "B",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_b.status_code, status.HTTP_201_CREATED)

        self.assertEqual(FacultySubjectAssignment.objects.filter(subject=self.subj_dbms).count(), 2)

    # ─── 2. Duplicate Protection ──────────────────────────────────────────────

    def test_06_exact_duplicate_assignment_is_rejected(self):
        """Same faculty, subject, section, and academic year cannot be duplicated."""
        self.client.force_authenticate(user=self.admin)
        res1 = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "B",
            "academic_year": "2026-27",
        })
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        # Attempt duplicate
        res2 = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "B",
            "academic_year": "2026-27",
        })
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        error_msg = str(res2.data).lower()
        self.assertTrue("already actively assigned" in error_msg or "unique" in error_msg)

    def test_07_same_faculty_same_subject_different_section_allowed(self):
        """Same faculty + same subject + different section succeeds."""
        self.client.force_authenticate(user=self.admin)
        for sec in ["A", "B", "C", "D"]:
            res = self.client.post("/api/v1/academic/faculty-assignments/", {
                "faculty": self.faculty_b.id,
                "department": self.dept_cse.id,
                "program": self.prog_cse.id,
                "subject": self.subj_dbms.id,
                "semester": 3,
                "section": sec,
                "academic_year": "2026-27",
            })
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertEqual(res.data["section"], sec)

        self.assertEqual(
            FacultySubjectAssignment.objects.filter(faculty=self.faculty_b, subject=self.subj_dbms).count(),
            4,
        )

    # ─── 3. Validation Rules ──────────────────────────────────────────────────

    def test_08_invalid_academic_combinations_are_rejected(self):
        """Rejects subject/program/department relational mismatch."""
        self.client.force_authenticate(user=self.admin)

        # Mismatched department (ECE dept with CSE subject)
        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_ece.id,
            "program": self.prog_ece.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
            "academic_year": "2026-27",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # Mismatched semester (Subject is sem 3, payload says sem 5)
        res_sem = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 5,
            "section": "A",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_sem.status_code, status.HTTP_400_BAD_REQUEST)

    def test_09_invalid_section_values_are_handled(self):
        """Comma-separated sections and invalid characters are strictly rejected."""
        self.client.force_authenticate(user=self.admin)

        # Comma-separated list prohibited
        res_comma = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A,B",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_comma.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("comma-separated", str(res_comma.data).lower())

        # Exceeds max length (10 chars)
        res_len = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "VERYLONGSECTIONNAME",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_len.status_code, status.HTTP_400_BAD_REQUEST)

        # Normalizes lowercase to uppercase
        res_case = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "sec-b",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_case.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_case.data["section"], "SEC-B")

    # ─── 4. Authorization & Security ──────────────────────────────────────────

    def test_10_chief_admin_can_manage_faculty_assignments(self):
        """Chief Admin can create, list with filters, and delete assignments."""
        self.client.force_authenticate(user=self.admin)

        # Create
        res_post = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "C",
            "academic_year": "2026-27",
        })
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)
        asgn_id = res_post.data["id"]

        # List with section filter
        res_list = self.client.get(f"/api/v1/academic/faculty-assignments/?section=C")
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        ids = [item["id"] for item in res_list.data.get("results", res_list.data)]
        self.assertIn(asgn_id, ids)

        # Delete
        res_del = self.client.delete(f"/api/v1/academic/faculty-assignments/{asgn_id}/")
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(FacultySubjectAssignment.objects.filter(id=asgn_id).exists())

    def test_11_unauthorized_users_cannot_create_assignments(self):
        """Students, proctors, and unauthenticated callers cannot create assignments."""
        # Unauthenticated
        res_anon = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
        })
        self.assertEqual(res_anon.status_code, status.HTTP_401_UNAUTHORIZED)

        # Student
        self.client.force_authenticate(user=self.student)
        res_stud = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
        })
        self.assertEqual(res_stud.status_code, status.HTTP_403_FORBIDDEN)

        # Proctor
        self.client.force_authenticate(user=self.proctor)
        res_proc = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
        })
        self.assertEqual(res_proc.status_code, status.HTTP_403_FORBIDDEN)

    def test_12_existing_faculty_authorization_intact(self):
        """Faculty cannot self-assign or assign other faculty members."""
        self.client.force_authenticate(user=self.faculty_a)
        res = self.client.post("/api/v1/academic/faculty-assignments/", {
            "faculty": self.faculty_a.id,
            "department": self.dept_cse.id,
            "program": self.prog_cse.id,
            "subject": self.subj_dbms.id,
            "semester": 3,
            "section": "A",
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ─── 5. Faculty Visibility & Scoping ──────────────────────────────────────

    def test_13_faculty_my_subjects_returns_section_context(self):
        """Faculty 'my-subjects' returns section context for assigned subject."""
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_b,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )

        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.get("/api/v1/academic/faculty/my-subjects/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data.get("data", res.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["subject_code"], "CS301")
        self.assertEqual(data[0]["section"], "A")

    def test_14_multiple_assignments_for_same_subject_represented_correctly(self):
        """Faculty assigned to DBMS Section A and DBMS Section B receives both scopes."""
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_b,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_b,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            section="B",
            academic_year="2026-27",
            is_active=True,
        )

        self.client.force_authenticate(user=self.faculty_b)
        res = self.client.get("/api/v1/academic/faculty/my-subjects/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data.get("data", res.data)
        self.assertEqual(len(data), 2)

        sections = {item["section"] for item in data}
        self.assertEqual(sections, {"A", "B"})

        assignment_ids = {item["assignment_id"] for item in data}
        self.assertEqual(len(assignment_ids), 2)
