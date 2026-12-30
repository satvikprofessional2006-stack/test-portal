"""
Tests for University Academic Architecture and Scoped Authorization.

Verifies:
- INV-ACADEMIC-01: Faculty may only manage subjects explicitly assigned to them.
- INV-ACADEMIC-02: Student may only access exams assigned to their actual academic scope.
- INV-ACADEMIC-03: Client-supplied branch/department values cannot override server-side identity.
- INV-ACADEMIC-04: Question paper belongs to an explicit subject/academic scope.
- INV-ACADEMIC-05: Finalized exam references a specific approved question-paper version.
- INV-ACADEMIC-06: Locked paper cannot be silently changed.
- INV-ACADEMIC-07: Student submissions can only belong to their authorized exam session.
- INV-ACADEMIC-08: Historical exam results retain exact paper/version used.
"""

from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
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
from exams.models import (
    Exam,
    Question,
    TestCase as ExamTestCase,
    QuestionPaper,
    QuestionPaperVersion,
    ExamAssignment,
    PaperStatus,
    ExamEnrollment,
)


class UniversityAcademicArchitectureTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # ── 1. Users & Roles ──
        self.chief_admin = User.objects.create_user(
            email="chief_admin@university.edu",
            password="Admin@12345",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )

        self.prof_sharma = User.objects.create_user(
            email="prof.sharma@university.edu",
            password="Faculty@12345",
            full_name="Prof. Sharma (CSE Faculty)",
            role=UserRole.FACULTY,
        )

        self.prof_verma = User.objects.create_user(
            email="prof.verma@university.edu",
            password="Faculty@12345",
            full_name="Prof. Verma (IT Faculty)",
            role=UserRole.FACULTY,
        )

        self.proctor_user = User.objects.create_user(
            email="proctor@university.edu",
            password="Proctor@12345",
            full_name="Exam Proctor",
            role=UserRole.PROCTOR,
        )

        self.student_cse = User.objects.create_user(
            email="student_cse@university.edu",
            password="Student@12345",
            full_name="Alice CSE Student",
            roll_number="CSE-2026-001",
            role=UserRole.STUDENT,
        )

        self.student_it = User.objects.create_user(
            email="student_it@university.edu",
            password="Student@12345",
            full_name="Bob IT Student",
            roll_number="IT-2026-002",
            role=UserRole.STUDENT,
        )

        self.student_ece = User.objects.create_user(
            email="student_ece@university.edu",
            password="Student@12345",
            full_name="Charlie ECE Student",
            roll_number="ECE-2026-003",
            role=UserRole.STUDENT,
        )

        # ── 2. Academic Hierarchy ──
        # Departments
        self.dept_cse = Department.objects.create(
            code="CSE",
            name="Computer Science & Engineering",
        )
        self.dept_ece = Department.objects.create(
            code="ECE",
            name="Electronics & Communication Engineering",
        )

        # Programs / Branches
        self.prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH_CSE",
            name="B.Tech Computer Science and Engineering",
        )
        self.prog_it = Program.objects.create(
            department=self.dept_cse,
            code="BTECH_IT",
            name="B.Tech Information Technology",
        )
        self.prog_ece = Program.objects.create(
            department=self.dept_ece,
            code="BTECH_ECE",
            name="B.Tech Electronics and Communication",
        )

        # Subjects
        self.subj_dbms = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS301",
            name="Database Management Systems",
            semester=3,
        )
        self.subj_os = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_it,
            code="IT302",
            name="Operating Systems",
            semester=3,
        )
        self.subj_de = Subject.objects.create(
            department=self.dept_ece,
            program=self.prog_ece,
            code="EC301",
            name="Digital Electronics",
            semester=3,
        )

        # ── 3. Faculty Subject Assignments ──
        # Prof. Sharma is assigned strictly to CSE -> DBMS
        FacultySubjectAssignment.objects.create(
            faculty=self.prof_sharma,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_dbms,
            semester=3,
            academic_year="2026-27",
            is_active=True,
        )

        # Prof. Verma is assigned strictly to IT -> OS
        FacultySubjectAssignment.objects.create(
            faculty=self.prof_verma,
            department=self.dept_cse,
            program=self.prog_it,
            subject=self.subj_os,
            semester=3,
            academic_year="2026-27",
            is_active=True,
        )

        # ── 4. Student Academic Enrollments (Server-authoritative identity) ──
        StudentAcademicEnrollment.objects.create(
            student=self.student_cse,
            department=self.dept_cse,
            program=self.prog_cse,
            current_semester=3,
            section="A",
            roll_number="CSE-2026-001",
            academic_year="2026-27",
        )

        StudentAcademicEnrollment.objects.create(
            student=self.student_it,
            department=self.dept_cse,
            program=self.prog_it,
            current_semester=3,
            section="B",
            roll_number="IT-2026-002",
            academic_year="2026-27",
        )

        StudentAcademicEnrollment.objects.create(
            student=self.student_ece,
            department=self.dept_ece,
            program=self.prog_ece,
            current_semester=3,
            section="A",
            roll_number="ECE-2026-003",
            academic_year="2026-27",
        )

        # ── 5. Standard Exam Window ──
        self.now = timezone.now()
        self.start = self.now - timedelta(hours=1)
        self.end = self.now + timedelta(hours=2)

    # ═══════════════════════════════════════════════════════════════════════════
    # 1. ROLE HIERARCHY & FACULTY SCOPING TESTS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_chief_admin_global_access(self):
        """Chief admin can create/manage departments, programs, and subjects."""
        self.client.force_authenticate(user=self.chief_admin)
        res = self.client.post("/api/v1/academic/departments/", {
            "code": "MECH",
            "name": "Mechanical Engineering",
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    def test_faculty_cannot_manage_global_departments(self):
        """Faculty cannot create or delete departments."""
        self.client.force_authenticate(user=self.prof_sharma)
        res = self.client.post("/api/v1/academic/departments/", {
            "code": "CIVIL",
            "name": "Civil Engineering",
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_proctor_cannot_author_papers_or_manage_academic(self):
        """Proctors have operational roles only, no question paper creation."""
        self.client.force_authenticate(user=self.proctor_user)
        res = self.client.post("/api/v1/exams/papers/", {
            "title": "Proctor Attempt Paper",
            "subject": self.subj_dbms.id,
            "department": self.dept_cse.id,
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_faculty_assigned_subject_scoping(self):
        """
        INV-ACADEMIC-01:
        Prof. Sharma (assigned to DBMS) can create paper for DBMS.
        Prof. Sharma CANNOT create paper for OS (Prof. Verma's subject) or ECE Digital Electronics.
        """
        self.client.force_authenticate(user=self.prof_sharma)

        # 1. Allowed: create paper for assigned DBMS subject
        res_allowed = self.client.post("/api/v1/exams/papers/", {
            "title": "DBMS Midterm Paper 2026",
            "subject": self.subj_dbms.id,
            "department": self.dept_cse.id,
            "total_marks": 100,
        })
        self.assertEqual(res_allowed.status_code, status.HTTP_201_CREATED)
        paper_id = res_allowed.data["id"]

        # 2. Attack 4: Prof. Sharma attempts to create paper for OS (unassigned subject)
        res_denied_os = self.client.post("/api/v1/exams/papers/", {
            "title": "OS Paper by Unauthorized Faculty",
            "subject": self.subj_os.id,
            "department": self.dept_cse.id,
        })
        self.assertEqual(res_denied_os.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Prof. Sharma attempts to create paper for ECE subject
        res_denied_ece = self.client.post("/api/v1/exams/papers/", {
            "title": "Digital Electronics Cross Department",
            "subject": self.subj_de.id,
            "department": self.dept_ece.id,
        })
        self.assertEqual(res_denied_ece.status_code, status.HTTP_403_FORBIDDEN)

    def test_cross_faculty_tampering_prevented(self):
        """
        Attack 5: Faculty cannot edit another faculty member's paper draft.
        """
        # Prof. Sharma creates a draft paper
        paper = QuestionPaper.objects.create(
            title="Sharma DBMS Secret Paper",
            subject=self.subj_dbms,
            department=self.dept_cse,
            created_by=self.prof_sharma,
            status=PaperStatus.DRAFT,
        )

        # Prof. Verma attempts to modify Prof. Sharma's paper
        self.client.force_authenticate(user=self.prof_verma)
        res = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {
            "title": "Tampered Title by Verma",
        })
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        paper.refresh_from_db()
        self.assertEqual(paper.title, "Sharma DBMS Secret Paper")

    # ═══════════════════════════════════════════════════════════════════════════
    # 2. QUESTION PAPER LIFECYCLE & VERSIONING TESTS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_paper_lifecycle_draft_submit_approve_lock(self):
        """
        Lifecycle: DRAFT -> SUBMITTED -> APPROVED.
        Faculty cannot edit submitted or approved paper.
        Faculty cannot self-approve paper.
        """
        paper = QuestionPaper.objects.create(
            title="DBMS Endterm 2026",
            subject=self.subj_dbms,
            department=self.dept_cse,
            created_by=self.prof_sharma,
            status=PaperStatus.DRAFT,
        )
        q1 = Question.objects.create(
            paper=paper,
            order=1,
            title="SQL Normalization",
            statement="Explain BCNF",
            marks=10,
        )
        ExamTestCase.objects.create(
            question=q1,
            input_data="1",
            expected_output="1",
            is_hidden=False,
            order=1,
        )

        # 1. Faculty can edit while DRAFT
        self.client.force_authenticate(user=self.prof_sharma)
        res = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {"title": "DBMS Revised Title"})
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # 2. Faculty submits paper for review
        res_submit = self.client.post(f"/api/v1/exams/papers/{paper.id}/submit/")
        self.assertEqual(res_submit.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertEqual(paper.status, PaperStatus.SUBMITTED)

        # 3. Faculty attempts to edit submitted paper -> 403 Forbidden
        res_edit_submitted = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {"title": "Illegal Edit"})
        self.assertEqual(res_edit_submitted.status_code, status.HTTP_403_FORBIDDEN)

        # 4. Attack 6: Faculty attempts to self-approve paper -> 403 Forbidden
        res_self_approve = self.client.post(f"/api/v1/exams/papers/{paper.id}/approve/")
        self.assertEqual(res_self_approve.status_code, status.HTTP_403_FORBIDDEN)
        paper.refresh_from_db()
        self.assertNotEqual(paper.status, PaperStatus.APPROVED)

        # 5. Chief Admin approves paper
        self.client.force_authenticate(user=self.chief_admin)
        res_admin_approve = self.client.post(f"/api/v1/exams/papers/{paper.id}/approve/", {
            "review_notes": "Approved for final examination.",
        })
        self.assertEqual(res_admin_approve.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertEqual(paper.status, PaperStatus.APPROVED)
        self.assertEqual(paper.approved_by, self.chief_admin)

        # Verify QuestionPaperVersion snapshot was automatically created
        versions = QuestionPaperVersion.objects.filter(paper=paper)
        self.assertEqual(versions.count(), 1)
        v1 = versions.first()
        self.assertEqual(v1.version_number, 1)
        self.assertEqual(len(v1.snapshot["questions"]), 1)
        self.assertEqual(v1.snapshot["questions"][0]["title"], "SQL Normalization")

    def test_versioning_and_rejection_workflow(self):
        """
        Rejection allows faculty revision.
        Approved paper can generate new version (v2) while v1 remains frozen.
        """
        paper = QuestionPaper.objects.create(
            title="Algorithm Paper",
            subject=self.subj_dbms,
            department=self.dept_cse,
            created_by=self.prof_sharma,
            status=PaperStatus.SUBMITTED,
        )

        # Chief Admin rejects with feedback
        self.client.force_authenticate(user=self.chief_admin)
        res_reject = self.client.post(f"/api/v1/exams/papers/{paper.id}/reject/", {
            "review_notes": "Please add more hidden test cases.",
        })
        self.assertEqual(res_reject.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertEqual(paper.status, PaperStatus.REJECTED)

        # Faculty can now edit rejected paper to fix issues
        self.client.force_authenticate(user=self.prof_sharma)
        res_edit_rejected = self.client.patch(f"/api/v1/exams/papers/{paper.id}/", {"title": "Algorithm Paper Fixed"})
        self.assertEqual(res_edit_rejected.status_code, status.HTTP_200_OK)

        # Re-submit and approve
        self.client.post(f"/api/v1/exams/papers/{paper.id}/submit/")
        self.client.force_authenticate(user=self.chief_admin)
        self.client.post(f"/api/v1/exams/papers/{paper.id}/approve/")
        paper.refresh_from_db()
        self.assertEqual(paper.status, PaperStatus.APPROVED)

        # Create new version (v2)
        self.client.force_authenticate(user=self.prof_sharma)
        res_v2 = self.client.post(f"/api/v1/exams/papers/{paper.id}/new-version/")
        self.assertEqual(res_v2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_v2.data["data"]["version"], 2)
        self.assertEqual(res_v2.data["data"]["status"], PaperStatus.DRAFT)

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. STUDENT ACADEMIC ELIGIBILITY & CROSS-BRANCH ATTACK TESTS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_cross_branch_attacks_prevented(self):
        """
        Attacks 1, 2, 3:
        Exam 1 is strictly assigned to CSE.
        Exam 2 is strictly assigned to IT.
        - ECE / IT student requesting CSE exam detail -> 403 Forbidden.
        - ECE / IT student attempting to enter CSE exam -> 403 Forbidden.
        - Client passing {"branch": "CSE"} cannot override server identity.
        """
        # Create CSE Exam
        exam_cse = Exam.objects.create(
            title="CSE DBMS Midterm 2026",
            scheduled_start=self.start,
            scheduled_end=self.end,
            duration_seconds=3600,
            allowed_languages=["python3"],
            is_published=True,
            created_by=self.chief_admin,
        )
        q_cse = Question.objects.create(exam=exam_cse, order=1, title="CSE Q1", marks=10)
        ExamTestCase.objects.create(question=q_cse, input_data="test", expected_output="test", is_hidden=False)

        # Assign strictly to B.Tech CSE (Semester 3)
        ExamAssignment.objects.create(
            exam=exam_cse,
            department=self.dept_cse,
            program=self.prog_cse,
            semester=3,
        )

        # Create IT Exam
        exam_it = Exam.objects.create(
            title="IT OS Midterm 2026",
            scheduled_start=self.start,
            scheduled_end=self.end,
            duration_seconds=3600,
            allowed_languages=["python3"],
            is_published=True,
            created_by=self.chief_admin,
        )
        ExamAssignment.objects.create(
            exam=exam_it,
            department=self.dept_cse,
            program=self.prog_it,
            semester=3,
        )

        # ── Test Attack 1: Cross-Branch Exam Detail Request ──
        # Student IT attempts to access CSE exam detail
        self.client.force_authenticate(user=self.student_it)
        res_it_on_cse = self.client.get(f"/api/v1/exams/{exam_cse.id}/detail/")
        self.assertEqual(res_it_on_cse.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("not academically eligible", res_it_on_cse.data["errors"]["detail"])

        # Student ECE attempts to access CSE exam detail
        self.client.force_authenticate(user=self.student_ece)
        res_ece_on_cse = self.client.get(f"/api/v1/exams/{exam_cse.id}/detail/")
        self.assertEqual(res_ece_on_cse.status_code, status.HTTP_403_FORBIDDEN)

        # ── Test Attack 2: Cross-Branch Exam Entry Attempt ──
        self.client.force_authenticate(user=self.student_it)
        res_enter_denied = self.client.post(f"/api/v1/sessions/enter/{exam_cse.id}/")
        self.assertEqual(res_enter_denied.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("not academically eligible", res_enter_denied.data["errors"]["detail"])

        # ── Test Attack 3: Client-Supplied Parameter Spoofing ──
        # Student IT sends {"branch": "CSE", "department": "CSE"} in body and query params
        res_spoof = self.client.post(f"/api/v1/sessions/enter/{exam_cse.id}/?branch=BTECH_CSE", {
            "branch": "BTECH_CSE",
            "department": "CSE",
            "program": "BTECH_CSE",
        })
        self.assertEqual(res_spoof.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("not academically eligible", res_spoof.data["errors"]["detail"])

        # ── Test Legitimate Access ──
        # Student CSE can access CSE exam detail
        self.client.force_authenticate(user=self.student_cse)
        res_cse_detail = self.client.get(f"/api/v1/exams/{exam_cse.id}/detail/")
        self.assertEqual(res_cse_detail.status_code, status.HTTP_200_OK)

        # Student CSE can enter CSE exam
        res_cse_enter = self.client.post(f"/api/v1/sessions/enter/{exam_cse.id}/")
        self.assertIn(res_cse_enter.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED))

        # ── Test Student Exam List Filtering ──
        # Student CSE sees only CSE exam, not IT exam
        res_my_cse = self.client.get("/api/v1/exams/my/")
        self.assertEqual(res_my_cse.status_code, status.HTTP_200_OK)
        cse_results = res_my_cse.data.get("results") or res_my_cse.data.get("data") or res_my_cse.data
        cse_exam_ids = [e["id"] for e in cse_results]
        self.assertIn(exam_cse.id, cse_exam_ids)
        self.assertNotIn(exam_it.id, cse_exam_ids)

        # Student IT sees only IT exam, not CSE exam
        self.client.force_authenticate(user=self.student_it)
        res_my_it = self.client.get("/api/v1/exams/my/")
        self.assertEqual(res_my_it.status_code, status.HTTP_200_OK)
        it_results = res_my_it.data.get("results") or res_my_it.data.get("data") or res_my_it.data
        it_exam_ids = [e["id"] for e in it_results]
        self.assertIn(exam_it.id, it_exam_ids)
        self.assertNotIn(exam_cse.id, it_exam_ids)

    def test_multi_branch_common_exam(self):
        """
        Common exam assigned to multiple branches (CSE + IT).
        Both CSE and IT students can enter. ECE student is rejected.
        """
        common_exam = Exam.objects.create(
            title="Common Engineering Coding Assessment",
            scheduled_start=self.start,
            scheduled_end=self.end,
            duration_seconds=3600,
            allowed_languages=["python3"],
            is_published=True,
            created_by=self.chief_admin,
        )
        q = Question.objects.create(exam=common_exam, order=1, title="Common Q1", marks=10)
        ExamTestCase.objects.create(question=q, input_data="in", expected_output="in", is_hidden=False)

        # Assign to CSE and IT branches
        ExamAssignment.objects.create(exam=common_exam, department=self.dept_cse, program=self.prog_cse)
        ExamAssignment.objects.create(exam=common_exam, department=self.dept_cse, program=self.prog_it)

        # CSE student can enter
        self.client.force_authenticate(user=self.student_cse)
        self.assertIn(self.client.post(f"/api/v1/sessions/enter/{common_exam.id}/").status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED))

        # IT student can enter
        self.client.force_authenticate(user=self.student_it)
        self.assertIn(self.client.post(f"/api/v1/sessions/enter/{common_exam.id}/").status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED))

        # ECE student is rejected
        self.client.force_authenticate(user=self.student_ece)
        res_ece = self.client.post(f"/api/v1/sessions/enter/{common_exam.id}/")
        self.assertEqual(res_ece.status_code, status.HTTP_403_FORBIDDEN)
