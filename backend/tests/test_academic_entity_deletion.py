"""
End-to-End Regression Tests for Academic Entity Deletion:
1. Student Account Deletion & Protection (Empty vs. Active vs. Historical vs. Submissions)
2. Program / Branch Deletion & Protection (Empty vs. Enrolled Students vs. Linked Papers/Exams)
3. Subject Deletion & Protection (Empty vs. Papers vs. Exams vs. Faculty Assignments)
4. Student Cohort Enrollment Removal
5. ProtectedError to 400 conversion invariant
"""

from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole, AuthAuditLog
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
    QuestionPaper,
    PaperStatus,
    ExamEnrollment,
)
from sessions.models import ExamSession
from submissions.models import Submission, SubmissionVerdict


class AcademicEntityDeletionTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # ── 1. Admin & Faculty & Student Users ──
        self.chief_admin = User.objects.create_user(
            email="chief_admin@university.edu",
            password="Admin@12345",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )

        self.prof_sharma = User.objects.create_user(
            email="prof.sharma@university.edu",
            password="Faculty@12345",
            full_name="Prof. Sharma",
            role=UserRole.FACULTY,
        )

        self.empty_student = User.objects.create_user(
            email="empty_student@university.edu",
            password="Student@12345",
            full_name="Empty Student",
            role=UserRole.STUDENT,
        )

        self.active_session_student = User.objects.create_user(
            email="active_student@university.edu",
            password="Student@12345",
            full_name="Active Session Student",
            role=UserRole.STUDENT,
        )

        self.history_student = User.objects.create_user(
            email="history_student@university.edu",
            password="Student@12345",
            full_name="Historical Student",
            role=UserRole.STUDENT,
        )

        # ── 2. Academic Hierarchy ──
        self.dept_cse = Department.objects.create(
            code="CSE",
            name="Computer Science & Engineering",
        )

        self.prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH-CSE",
            name="B.Tech Computer Science",
            total_semesters=8,
        )

        self.prog_empty = Program.objects.create(
            department=self.dept_cse,
            code="MTECH-AI",
            name="M.Tech Artificial Intelligence",
            total_semesters=4,
        )

        self.subj_ds = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS201",
            name="Data Structures",
            semester=3,
        )

        self.subj_empty = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS999",
            name="Special Topics",
            semester=8,
        )

        # ── 3. Academic Cohort Enrollments ──
        self.enrollment_active = StudentAcademicEnrollment.objects.create(
            student=self.active_session_student,
            department=self.dept_cse,
            program=self.prog_cse,
            current_semester=3,
            roll_number="CSE-2026-001",
        )

        self.enrollment_history = StudentAcademicEnrollment.objects.create(
            student=self.history_student,
            department=self.dept_cse,
            program=self.prog_cse,
            current_semester=3,
            roll_number="CSE-2026-002",
        )

        # ── 4. Faculty Assignment ──
        self.fa_ds = FacultySubjectAssignment.objects.create(
            faculty=self.prof_sharma,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_ds,
            semester=3,
        )

        # ── 5. Question Paper & Exam ──
        self.paper_ds = QuestionPaper.objects.create(
            title="DS Midterm",
            department=self.dept_cse,
            program=self.prog_cse,
            subject=self.subj_ds,
            semester=3,
            created_by=self.prof_sharma,
            status=PaperStatus.APPROVED,
        )

        self.q1 = Question.objects.create(
            paper=self.paper_ds,
            title="BST Insertion",
            statement="Implement BST",
            order=1,
            marks=20,
        )

        self.exam_ds = Exam.objects.create(
            title="Data Structures Midterm 2026",
            subject=self.subj_ds,
            scheduled_start=timezone.now() - timedelta(hours=2),
            scheduled_end=timezone.now() + timedelta(hours=2),
            duration_seconds=7200,
            question_paper=self.paper_ds,
            question_paper_version=1,
            is_published=True,
        )

        # ── 6. Student Exam Enrollments & Sessions ──
        self.exam_enrollment_active = ExamEnrollment.objects.create(
            exam=self.exam_ds,
            student=self.active_session_student,
            status=ExamEnrollment.Status.STARTED,
        )

        self.session_active = ExamSession.objects.create(
            enrollment=self.exam_enrollment_active,
            status=ExamSession.Status.ACTIVE,
            expires_at=timezone.now() + timedelta(hours=1),
        )

        self.exam_enrollment_history = ExamEnrollment.objects.create(
            exam=self.exam_ds,
            student=self.history_student,
            status=ExamEnrollment.Status.COMPLETED,
        )

        self.session_history = ExamSession.objects.create(
            enrollment=self.exam_enrollment_history,
            status=ExamSession.Status.SUBMITTED,
            expires_at=timezone.now() - timedelta(hours=1),
        )

        self.sub_history = Submission.objects.create(
            session=self.session_history,
            question=self.q1,
            language="python",
            code="def bst(): pass",
            verdict=SubmissionVerdict.ACCEPTED,
        )

    # ═══════════════════════════════════════════════════════════════════════════
    # 1. STUDENT DELETION TESTS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_delete_empty_student_succeeds(self):
        """Empty student with no exam sessions can be permanently deleted."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/auth/users/{self.empty_student.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(User.objects.filter(id=self.empty_student.id).exists())

    def test_delete_student_with_active_session_is_blocked(self):
        """Student with active exam session cannot be deleted."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/auth/users/{self.active_session_student.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active exam session(s) in progress", str(res.data))
        self.assertTrue(User.objects.filter(id=self.active_session_student.id).exists())

    def test_delete_student_with_historical_sessions_is_blocked(self):
        """Student with completed/submitted sessions cannot be deleted; preserves audit trail."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/auth/users/{self.history_student.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exam session record(s)", str(res.data))
        self.assertIn("Deactivate the account to revoke access", str(res.data))
        self.assertTrue(User.objects.filter(id=self.history_student.id).exists())

    def test_delete_faculty_account_is_blocked_with_offboarding_guidance(self):
        """Direct permanent deletion of faculty accounts is blocked, directing to offboarding."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/auth/users/{self.prof_sharma.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Faculty Offboarding workflow", str(res.data))
        self.assertTrue(User.objects.filter(id=self.prof_sharma.id).exists())

    def test_delete_admin_self_and_other_admin_is_blocked(self):
        """Administrator cannot delete self or other administrator accounts."""
        self.client.force_authenticate(user=self.chief_admin)
        res_self = self.client.delete(f"/api/v1/auth/users/{self.chief_admin.id}/")
        self.assertEqual(res_self.status_code, status.HTTP_400_BAD_REQUEST)

        other_admin = User.objects.create_user(
            email="second_admin@university.edu",
            password="Admin@12345",
            full_name="Second Admin",
            role=UserRole.ADMIN,
        )
        res_other = self.client.delete(f"/api/v1/auth/users/{other_admin.id}/")
        self.assertEqual(res_other.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Administrator accounts cannot be deleted", str(res_other.data))

    # ═══════════════════════════════════════════════════════════════════════════
    # 2. PROGRAM / BRANCH DELETION TESTS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_delete_empty_program_succeeds(self):
        """Empty program without students or linked papers can be deleted."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/academic/programs/{self.prog_empty.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Program.objects.filter(id=self.prog_empty.id).exists())

    def test_delete_program_with_enrolled_students_is_blocked(self):
        """Program with enrolled students cannot be deleted; requires reassign/remove first."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/academic/programs/{self.prog_cse.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("actively enrolled in it", str(res.data))
        self.assertTrue(Program.objects.filter(id=self.prog_cse.id).exists())

    def test_delete_program_with_linked_papers_or_exams_is_blocked(self):
        """Program with subjects having question papers or exams cannot be deleted."""
        # Unlink students from program to isolate the paper/exam protection check
        StudentAcademicEnrollment.objects.filter(program=self.prog_cse).delete()

        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/academic/programs/{self.prog_cse.id}/?cascade=true"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active question papers or exams are linked to its subjects", str(res.data))
        self.assertTrue(Program.objects.filter(id=self.prog_cse.id).exists())

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. SUBJECT DELETION TESTS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_delete_empty_subject_succeeds(self):
        """Empty subject without papers or exams can be deleted cleanly."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/academic/subjects/{self.subj_empty.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Subject.objects.filter(id=self.subj_empty.id).exists())

    def test_delete_subject_with_question_papers_is_blocked(self):
        """Subject with question papers cannot be deleted."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/academic/subjects/{self.subj_ds.id}/?cascade=true"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("question paper(s)", str(res.data))
        self.assertTrue(Subject.objects.filter(id=self.subj_ds.id).exists())

    def test_delete_subject_with_active_assignments_without_cascade_is_blocked(self):
        """Subject with active assignments cannot be deleted without cascade."""
        # Create a new subject with assignment but no papers
        subj_temp = Subject.objects.create(
            department=self.dept_cse,
            program=self.prog_cse,
            code="CS399",
            name="Temporary Elective",
        )
        FacultySubjectAssignment.objects.create(
            faculty=self.prof_sharma,
            department=self.dept_cse,
            program=self.prog_cse,
            subject=subj_temp,
            semester=3,
        )

        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/academic/subjects/{subj_temp.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active faculty assignments", str(res.data))

        # With cascade=true, it revokes assignments and deletes subject
        res_cascade = self.client.delete(f"{url}?cascade=true")
        self.assertEqual(res_cascade.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Subject.objects.filter(id=subj_temp.id).exists())

    # ═══════════════════════════════════════════════════════════════════════════
    # 4. STUDENT COHORT ENROLLMENT REMOVAL
    # ═══════════════════════════════════════════════════════════════════════════

    def test_remove_student_cohort_enrollment(self):
        """Removing student academic cohort enrollment unbinds program without deleting student account."""
        self.client.force_authenticate(user=self.chief_admin)
        url = f"/api/v1/academic/student-enrollments/{self.enrollment_active.id}/"

        res = self.client.delete(url)
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(StudentAcademicEnrollment.objects.filter(id=self.enrollment_active.id).exists())
        # Student user account remains intact
        self.assertTrue(User.objects.filter(id=self.active_session_student.id).exists())
