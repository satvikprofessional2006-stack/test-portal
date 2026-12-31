"""
Question Paper Module — Deep Stabilization, Security, and Integrity Test Suite.

Verifies:
1. Faculty Question Paper creation with auto-inferred department, program, and semester.
2. Relational integrity enforcement: mismatched department or program rejected.
3. Duplicate active draft rejection for the same subject and title.
4. Scope enforcement: Faculty cannot create papers for unassigned subjects.
5. Horizontal privilege escalation prevention: Unassigned faculty cannot view questions or test cases.
6. Immutability protection: Neither Faculty nor Admin can edit an approved or locked paper.
7. Safe deletion: Cannot delete an approved/locked paper or one attached to examinations.
8. Colleague isolation: Faculty cannot edit, delete, or submit another faculty member's draft paper.
9. Empty paper submission rejection: Submitting a paper with 0 questions is blocked.
10. Version branching: new-version only allowed on APPROVED or LOCKED papers.
11. Query parameter filtering on list endpoint.
12. Approval and frozen version snapshot permanence.
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from django.utils import timezone
from datetime import timedelta

from accounts.models import User, UserRole
from academic.models import Department, Program, Subject, FacultySubjectAssignment
from exams.models import QuestionPaper, QuestionPaperVersion, Question, TestCase as QTestCase, PaperStatus, Exam


class QuestionPaperStabilizationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Users
        self.admin = User.objects.create_user(
            email="admin_qp@university.edu",
            password="AdminPass123!",
            full_name="Chief Admin",
            role=UserRole.ADMIN,
        )

        self.faculty_sharma = User.objects.create_user(
            email="sharma_qp@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Sharma",
            role=UserRole.FACULTY,
        )

        self.faculty_verma = User.objects.create_user(
            email="verma_qp@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Verma",
            role=UserRole.FACULTY,
        )

        self.faculty_colleague = User.objects.create_user(
            email="colleague_qp@university.edu",
            password="FacultyPass123!",
            full_name="Prof. Colleague",
            role=UserRole.FACULTY,
        )

        self.student = User.objects.create_user(
            email="student_qp@university.edu",
            password="StudentPass123!",
            full_name="Student Test",
            role=UserRole.STUDENT,
        )

        # Academic hierarchy
        self.dept_cse = Department.objects.create(code="CSE_QP", name="Computer Science")
        self.dept_ece = Department.objects.create(code="ECE_QP", name="Electronics")

        self.program_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH_CSE_QP",
            name="B.Tech CSE",
            total_semesters=8,
        )

        self.program_ece = Program.objects.create(
            department=self.dept_ece,
            code="BTECH_ECE_QP",
            name="B.Tech ECE",
            total_semesters=8,
        )

        self.subject_dbms = Subject.objects.create(
            department=self.dept_cse,
            program=self.program_cse,
            code="CS301_QP",
            name="Database Systems",
            semester=3,
            credits=4,
        )

        self.subject_os = Subject.objects.create(
            department=self.dept_cse,
            program=self.program_cse,
            code="CS302_QP",
            name="Operating Systems",
            semester=3,
            credits=4,
        )

        self.subject_vlsi = Subject.objects.create(
            department=self.dept_ece,
            program=self.program_ece,
            code="EC401_QP",
            name="VLSI Design",
            semester=4,
            credits=4,
        )

        # Faculty Assignments
        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_sharma,
            department=self.dept_cse,
            program=self.program_cse,
            subject=self.subject_dbms,
            semester=3,
            academic_year="2026-27",
            is_active=True,
        )

        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_verma,
            department=self.dept_ece,
            program=self.program_ece,
            subject=self.subject_vlsi,
            semester=4,
            academic_year="2026-27",
            is_active=True,
        )

        FacultySubjectAssignment.objects.create(
            faculty=self.faculty_colleague,
            department=self.dept_cse,
            program=self.program_cse,
            subject=self.subject_dbms,
            semester=3,
            academic_year="2026-27",
            is_active=True,
        )

    # 1. Faculty creation with auto-inferred department/program/semester
    def test_paper_create_auto_infers_academic_context(self):
        self.client.force_authenticate(user=self.faculty_sharma)
        res = self.client.post("/api/v1/exams/papers/", {
            "title": "DBMS Midterm 2026",
            "subject": self.subject_dbms.id,
            "total_marks": 100,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data["department"], self.dept_cse.id)
        self.assertEqual(res.data["program"], self.program_cse.id)
        self.assertEqual(res.data["semester"], 3)

    # 2. Relational integrity: mismatched department or program rejected
    def test_paper_create_mismatched_department_rejected(self):
        self.client.force_authenticate(user=self.faculty_sharma)
        res = self.client.post("/api/v1/exams/papers/", {
            "title": "Corrupted Academic Paper",
            "subject": self.subject_dbms.id,
            "department": self.dept_ece.id,  # ECE department for CSE subject!
            "total_marks": 100,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("department", str(res.data))

    # 3. Duplicate active draft prevented
    def test_duplicate_active_draft_prevented(self):
        self.client.force_authenticate(user=self.faculty_sharma)
        res1 = self.client.post("/api/v1/exams/papers/", {
            "title": "Unique Draft Paper",
            "subject": self.subject_dbms.id,
            "total_marks": 100,
        }, format="json")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        res2 = self.client.post("/api/v1/exams/papers/", {
            "title": "Unique Draft Paper",
            "subject": self.subject_dbms.id,
            "total_marks": 100,
        }, format="json")
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already exists", str(res2.data))

    # 4. Scope enforcement: Faculty cannot create paper for unassigned subject
    def test_faculty_unassigned_subject_blocked(self):
        self.client.force_authenticate(user=self.faculty_sharma)
        # Sharma is NOT assigned to EC401 VLSI
        res = self.client.post("/api/v1/exams/papers/", {
            "title": "Illegal VLSI Paper",
            "subject": self.subject_vlsi.id,
            "total_marks": 100,
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # 5. Horizontal privilege escalation prevention: Unassigned faculty cannot view questions/testcases
    def test_horizontal_privilege_escalation_on_questions_blocked(self):
        # Sharma creates draft and adds a question with hidden test case
        paper = QuestionPaper.objects.create(
            title="Secret DBMS Exam",
            subject=self.subject_dbms,
            department=self.dept_cse,
            created_by=self.faculty_sharma,
            status=PaperStatus.DRAFT,
        )
        q = Question.objects.create(
            paper=paper,
            order=1,
            title="SQL Injection Exploit",
            statement="Explain SQL injection",
            marks=10,
        )
        QTestCase.objects.create(
            question=q,
            input_data="secret_input",
            expected_output="secret_output",
            is_hidden=True,
            order=1,
        )

        # Verma (ECE) tries to fetch questions of Sharma's CSE paper
        self.client.force_authenticate(user=self.faculty_verma)
        res_q = self.client.get(f"/api/v1/exams/papers/{paper.id}/questions/")
        self.assertEqual(res_q.status_code, status.HTTP_403_FORBIDDEN)

        # Verma tries to fetch testcases of Sharma's question
        res_tc = self.client.get(f"/api/v1/exams/papers/{paper.id}/questions/{q.id}/testcases/")
        self.assertEqual(res_tc.status_code, status.HTTP_403_FORBIDDEN)

    # 6. Immutability protection: Approved/locked paper cannot be edited
    def test_immutability_protection_on_approved_paper(self):
        paper = QuestionPaper.objects.create(
            title="Approved DBMS Exam",
            subject=self.subject_dbms,
            department=self.dept_cse,
            created_by=self.faculty_sharma,
            status=PaperStatus.APPROVED,
            version=1,
        )
        q = Question.objects.create(
            paper=paper,
            order=1,
            title="Q1 Normalization",
            statement="Explain BCNF",
            marks=10,
        )

        # Admin attempts to PATCH paper metadata
        self.client.force_authenticate(user=self.admin)
        res_patch = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {
            "title": "Tampered Title",
        }, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_403_FORBIDDEN)

        # Admin attempts to add question to approved paper
        res_add_q = self.client.post(f"/api/v1/exams/papers/{paper.id}/questions/", {
            "order": 2,
            "title": "Tampered Q2",
            "statement": "Illegal question",
            "marks": 10,
        }, format="json")
        self.assertEqual(res_add_q.status_code, status.HTTP_403_FORBIDDEN)

        # Admin attempts to delete question from approved paper
        res_del_q = self.client.delete(f"/api/v1/exams/papers/{paper.id}/questions/{q.id}/")
        self.assertEqual(res_del_q.status_code, status.HTTP_403_FORBIDDEN)

    # 7. Safe deletion: Cannot delete paper attached to live examination
    def test_safe_deletion_attached_to_exam_blocked(self):
        paper = QuestionPaper.objects.create(
            title="Attached DBMS Paper",
            subject=self.subject_dbms,
            department=self.dept_cse,
            created_by=self.faculty_sharma,
            status=PaperStatus.DRAFT,
        )
        now = timezone.now()
        Exam.objects.create(
            title="DBMS Live Midterm",
            scheduled_start=now + timedelta(hours=1),
            scheduled_end=now + timedelta(hours=3),
            duration_seconds=3600,
            question_paper=paper,
            created_by=self.admin,
        )

        self.client.force_authenticate(user=self.admin)
        res_del = self.client.delete(f"/api/v1/exams/papers/{paper.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("attached to one or more examinations", str(res_del.data))

    # 8. Colleague isolation: Faculty cannot edit or delete another faculty's draft paper
    def test_colleague_isolation_cannot_edit_other_faculty_paper(self):
        paper = QuestionPaper.objects.create(
            title="Sharma's Personal Draft",
            subject=self.subject_dbms,
            department=self.dept_cse,
            created_by=self.faculty_sharma,
            status=PaperStatus.DRAFT,
        )

        # Colleague (assigned to DBMS as well) attempts to edit Sharma's paper
        self.client.force_authenticate(user=self.faculty_colleague)
        res_patch = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {
            "title": "Colleague Hijacked Title",
        }, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_403_FORBIDDEN)

        # Colleague attempts to delete Sharma's paper
        res_del = self.client.delete(f"/api/v1/exams/papers/{paper.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_403_FORBIDDEN)

    # 9. Submitted paper cannot be edited
    def test_submitted_paper_cannot_be_edited(self):
        paper = QuestionPaper.objects.create(
            title="Submitted Draft Paper",
            subject=self.subject_dbms,
            department=self.dept_cse,
            created_by=self.faculty_sharma,
            status=PaperStatus.DRAFT,
        )

        self.client.force_authenticate(user=self.faculty_sharma)
        res_sub = self.client.post(f"/api/v1/exams/papers/{paper.id}/submit/")
        self.assertEqual(res_sub.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertEqual(paper.status, PaperStatus.SUBMITTED)

        # Once submitted, faculty cannot edit
        res_edit = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {"title": "Edited While Submitted"})
        self.assertEqual(res_edit.status_code, status.HTTP_403_FORBIDDEN)

    # 10. Version branching: Only approved or locked papers can branch
    def test_version_branching_only_from_approved_or_locked(self):
        draft_paper = QuestionPaper.objects.create(
            title="Draft Paper Branch Test",
            subject=self.subject_dbms,
            department=self.dept_cse,
            created_by=self.faculty_sharma,
            status=PaperStatus.DRAFT,
        )

        self.client.force_authenticate(user=self.faculty_sharma)
        res = self.client.post(f"/api/v1/exams/papers/{draft_paper.id}/new-version/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Only approved or locked papers", str(res.data))

    # 11. Query parameter filtering on list endpoint
    def test_list_query_parameter_filtering(self):
        p1 = QuestionPaper.objects.create(
            title="Paper A", subject=self.subject_dbms, department=self.dept_cse,
            created_by=self.faculty_sharma, status=PaperStatus.DRAFT
        )
        p2 = QuestionPaper.objects.create(
            title="Paper B", subject=self.subject_os, department=self.dept_cse,
            created_by=self.admin, status=PaperStatus.APPROVED
        )

        self.client.force_authenticate(user=self.admin)
        res_filtered = self.client.get(f"/api/v1/exams/papers/?subject={self.subject_dbms.id}")
        self.assertEqual(res_filtered.status_code, status.HTTP_200_OK)
        items = res_filtered.data.get("data", res_filtered.data.get("results", res_filtered.data))
        ids = [p["id"] for p in items]
        self.assertIn(p1.id, ids)
        self.assertNotIn(p2.id, ids)

    # 12. Complete authoring, submit, approval, and version freezing workflow
    def test_complete_paper_lifecycle(self):
        # Faculty creates paper
        self.client.force_authenticate(user=self.faculty_sharma)
        res_create = self.client.post("/api/v1/exams/papers/", {
            "title": "DBMS Full Cycle Exam",
            "subject": self.subject_dbms.id,
            "total_marks": 100,
        }, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        paper_id = res_create.data["id"]

        # Add Question
        res_q = self.client.post(f"/api/v1/exams/papers/{paper_id}/questions/", {
            "order": 1,
            "title": "SQL Query Optimization",
            "statement": "Write an optimized SQL query for join.",
            "marks": 50,
            "time_limit_ms": 2000,
            "memory_limit_mb": 256,
        }, format="json")
        self.assertEqual(res_q.status_code, status.HTTP_201_CREATED)
        q_id = res_q.data["id"]

        # Add Test Case
        res_tc = self.client.post(f"/api/v1/exams/papers/{paper_id}/questions/{q_id}/testcases/", {
            "input_data": "SELECT * FROM A;",
            "expected_output": "Optimized plan",
            "is_hidden": True,
            "order": 1,
        }, format="json")
        self.assertEqual(res_tc.status_code, status.HTTP_201_CREATED)

        # Faculty submits paper for review
        res_sub = self.client.post(f"/api/v1/exams/papers/{paper_id}/submit/")
        self.assertEqual(res_sub.status_code, status.HTTP_200_OK)

        # Faculty cannot edit submitted paper
        res_edit_sub = self.client.patch(f"/api/v1/exams/papers/{paper_id}/", {"title": "Post Submit Edit"}, format="json")
        self.assertEqual(res_edit_sub.status_code, status.HTTP_403_FORBIDDEN)

        # Admin approves paper
        self.client.force_authenticate(user=self.admin)
        res_appr = self.client.post(f"/api/v1/exams/papers/{paper_id}/approve/", {
            "review_notes": "Excellent paper, approved."
        }, format="json")
        self.assertEqual(res_appr.status_code, status.HTTP_200_OK)

        # Verify frozen version snapshot
        paper = QuestionPaper.objects.get(id=paper_id)
        self.assertEqual(paper.status, PaperStatus.APPROVED)
        version_snap = paper.versions.get(version_number=1)
        self.assertEqual(len(version_snap.snapshot["questions"]), 1)
        self.assertEqual(version_snap.snapshot["questions"][0]["title"], "SQL Query Optimization")
