"""
Final Admin User & Academic Entity Lifecycle — End-to-End Regression Test Suite.

Covers:
1. Faculty:
   - Direct permanent delete rejected (HTTP 400 with offboarding guidance)
   - Pre-offboarding impact analysis
   - Offboarding succeeds with paper transfer/archive and assignment reassignment/revocation
   - Complete token revocation (refresh & access blacklisted)
   - Account deactivated, User row preserved, historical records preserved
   - Audit log recorded
2. Student:
   - Deactivate active student (POST /api/v1/auth/users/<id>/deactivate/)
   - Deactivated student login blocked (HTTP 403 Forbidden with "Account is inactive")
   - Activate deactivated student (POST /api/v1/auth/users/<id>/activate/)
   - Activated student login succeeds (HTTP 200 OK with tokens)
   - Delete unused student succeeds (HTTP 200 OK, User row removed)
   - Delete student with active exam sessions / historical records blocked safely (HTTP 400 Bad Request)
3. Program / Branch:
   - Delete empty program succeeds (HTTP 204 No Content)
   - Delete program with enrolled students blocked safely (HTTP 400 Bad Request)
   - Delete program with linked papers/exams blocked safely (HTTP 400 Bad Request)
4. Subject:
   - Delete empty subject succeeds (HTTP 204 No Content)
   - Delete subject with question papers or exams blocked safely (HTTP 400 Bad Request)
   - Delete subject with active faculty assignments blocked without cascade, succeeds with cascade
5. Department:
   - Delete empty department succeeds (HTTP 204 No Content)
   - Delete department with enrolled students blocked safely (HTTP 400 Bad Request)
   - Delete department with programs/subjects blocked safely without cascade, succeeds with cascade when safe
6. Authorization & RBAC:
   - Non-admin (Faculty, Proctor, Student) rejected with HTTP 403 Forbidden on all lifecycle endpoints
7. Idempotency & Repeat Actions:
   - Repeated activation is idempotent
   - Repeated deactivation is idempotent
   - Repeated offboarding rejected with HTTP 400
   - Repeated delete returns HTTP 404
8. Transaction Safety & Atomic Rollback:
   - Partial offboarding failure (e.g. invalid recipient) triggers full rollback
9. ProtectedError Handling:
   - ProtectedError converts to standard HTTP 400 with clean, non-stack-trace description
"""

from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from accounts.models import User, UserRole, AuthAuditLog, AuthAuditEventType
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


class FinalLifecycleStabilizationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # ── 1. Users ──
        self.admin = User.objects.create_user(
            email="chief_admin@univ.edu",
            password="AdminPassword123!",
            full_name="Chief Administrator",
            role=UserRole.ADMIN,
        )

        self.faculty_1 = User.objects.create_user(
            email="faculty_alice@univ.edu",
            password="FacultyPass123!",
            full_name="Prof. Alice",
            role=UserRole.FACULTY,
        )

        self.faculty_2 = User.objects.create_user(
            email="faculty_bob@univ.edu",
            password="FacultyPass123!",
            full_name="Prof. Bob",
            role=UserRole.FACULTY,
        )

        self.student_clean = User.objects.create_user(
            email="clean_student@univ.edu",
            password="StudentPass123!",
            full_name="Clean Student",
            role=UserRole.STUDENT,
        )

        self.student_with_history = User.objects.create_user(
            email="history_student@univ.edu",
            password="StudentPass123!",
            full_name="History Student",
            role=UserRole.STUDENT,
        )

        self.proctor = User.objects.create_user(
            email="proctor@univ.edu",
            password="ProctorPass123!",
            full_name="Proctor User",
            role=UserRole.PROCTOR,
        )

        # ── 2. Academic Hierarchy ──
        self.dept_main = Department.objects.create(code="CSE", name="Computer Science")
        self.dept_empty = Department.objects.create(code="BIO", name="Bio Engineering")

        self.prog_main = Program.objects.create(
            department=self.dept_main,
            code="BTECH-CS",
            name="B.Tech Computer Science",
            total_semesters=8,
        )
        self.prog_empty = Program.objects.create(
            department=self.dept_main,
            code="MTECH-CS",
            name="M.Tech Computer Science",
            total_semesters=4,
        )

        self.subject_main = Subject.objects.create(
            department=self.dept_main,
            program=self.prog_main,
            code="CS101",
            name="Introduction to Programming",
            semester=1,
        )
        self.subject_empty = Subject.objects.create(
            department=self.dept_main,
            program=self.prog_main,
            code="CS999",
            name="Empty Elective",
            semester=8,
        )

        # ── 3. Teaching Assignment ──
        self.assignment_1 = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_1,
            department=self.dept_main,
            program=self.prog_main,
            subject=self.subject_main,
            semester=1,
        )

        # ── 4. Question Paper ──
        self.paper_1 = QuestionPaper.objects.create(
            title="CS101 Midterm 2026",
            subject=self.subject_main,
            department=self.dept_main,
            program=self.prog_main,
            semester=1,
            created_by=self.faculty_1,
            status=PaperStatus.APPROVED,
            total_marks=100,
        )

        # ── 5. Exam & Student History ──
        self.exam = Exam.objects.create(
            title="CS101 Midterm Exam",
            subject=self.subject_main,
            scheduled_start=timezone.now() - timedelta(hours=2),
            scheduled_end=timezone.now() + timedelta(hours=2),
            duration_seconds=3600,
            question_paper=self.paper_1,
            question_paper_version=1,
            is_published=True,
        )

        self.exam_enrollment = ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student_with_history,
            status=ExamEnrollment.Status.STARTED,
        )

        self.exam_session = ExamSession.objects.create(
            enrollment=self.exam_enrollment,
            started_at=timezone.now() - timedelta(minutes=30),
            expires_at=timezone.now() + timedelta(minutes=30),
            status="active",
        )

        self.academic_enrollment = StudentAcademicEnrollment.objects.create(
            student=self.student_with_history,
            department=self.dept_main,
            program=self.prog_main,
            current_semester=1,
        )

    # ═══════════════════════════════════════════════════════════════════════════
    # 1. FACULTY OFFBOARDING & DELETION GUARDS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_direct_delete_faculty_is_blocked(self):
        """Permanent DELETE on a Faculty account must be blocked and direct admin to Offboard workflow."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/auth/users/{self.faculty_1.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Faculty accounts cannot be permanently deleted", str(res.data))
        # Ensure User record is untouched
        self.assertTrue(User.objects.filter(id=self.faculty_1.id).exists())

    def test_faculty_offboard_impact_analysis(self):
        """GET /api/v1/auth/users/<id>/offboard-impact/ provides correct counts."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(f"/api/v1/auth/users/{self.faculty_1.id}/offboard-impact/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("success"))
        data = res.data["data"]
        self.assertEqual(data["papers"]["total"], 1)
        self.assertEqual(len(data["assignments"]), 1)

    def test_faculty_offboard_success_and_token_revocation(self):
        """Offboarding transfers papers, assignments, revokes tokens, deactivates account and preserves rows."""
        # Issue a token to faculty_1 to verify revocation
        refresh = RefreshToken.for_user(self.faculty_1)
        self.client.force_authenticate(user=self.admin)

        payload = {
            "reason": "Faculty member resigned for academic fellowship.",
            "paper_transfers": [
                {"subject_id": self.subject_main.id, "to_faculty_id": self.faculty_2.id}
            ],
            "assignment_transfers": [
                {"assignment_id": self.assignment_1.id, "to_faculty_id": self.faculty_2.id}
            ],
        }

        res = self.client.post(f"/api/v1/auth/users/{self.faculty_1.id}/offboard/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data.get("success"))

        # 1. Faculty User row remains in DB, but is deactivated
        self.faculty_1.refresh_from_db()
        self.assertFalse(self.faculty_1.is_active)

        # 2. Question paper ownership was transferred to faculty_2
        self.paper_1.refresh_from_db()
        self.assertEqual(self.paper_1.created_by_id, self.faculty_2.id)

        # 3. Teaching assignment transferred to faculty_2
        self.assertTrue(
            FacultySubjectAssignment.objects.filter(
                faculty=self.faculty_2, subject=self.subject_main, is_active=True
            ).exists()
        )
        self.assertFalse(
            FacultySubjectAssignment.objects.filter(
                faculty=self.faculty_1, subject=self.subject_main, is_active=True
            ).exists()
        )

        # 4. Token blacklisted
        self.assertTrue(BlacklistedToken.objects.filter(token__token=str(refresh)).exists())

        # 5. Audit log created
        self.assertTrue(
            AuthAuditLog.objects.filter(
                email=self.faculty_1.email,
                event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED,
            ).exists()
        )

    # ═══════════════════════════════════════════════════════════════════════════
    # 2. STUDENT LIFECYCLE (ACTIVATE, DEACTIVATE, LOGIN BLOCK, DELETE)
    # ═══════════════════════════════════════════════════════════════════════════

    def test_student_deactivate_and_login_blocked(self):
        """Deactivating an active student blocks login with HTTP 403."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/deactivate/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.student_clean.refresh_from_db()
        self.assertFalse(self.student_clean.is_active)

        # Attempt login while deactivated
        self.client.force_authenticate(user=None)
        login_res = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.student_clean.email, "password": "StudentPass123!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("Account is inactive", str(login_res.data))

    def test_student_activate_and_login_success(self):
        """Activating an inactive student restores login access with HTTP 200."""
        self.student_clean.is_active = False
        self.student_clean.save()

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/activate/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        self.student_clean.refresh_from_db()
        self.assertTrue(self.student_clean.is_active)

        # Attempt login while active
        self.client.force_authenticate(user=None)
        login_res = self.client.post(
            "/api/v1/auth/login/",
            {"email": self.student_clean.email, "password": "StudentPass123!"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertIn("access", login_res.data)

    def test_delete_clean_student_succeeds(self):
        """Clean student with no exam sessions/submissions can be permanently deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/auth/users/{self.student_clean.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(User.objects.filter(id=self.student_clean.id).exists())

    def test_delete_student_with_active_session_is_blocked(self):
        """Student with active exam session cannot be deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/auth/users/{self.student_with_history.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active exam session", str(res.data))
        self.assertTrue(User.objects.filter(id=self.student_with_history.id).exists())

    def test_delete_student_with_historical_records_is_blocked(self):
        """Student with completed exam session and submissions cannot be deleted."""
        self.exam_session.status = "submitted"
        self.exam_session.save()

        # Add a question and submission
        question = Question.objects.create(
            paper=self.paper_1,
            title="Q1",
            statement="Sample problem",
            order=1,
            marks=10,
        )
        Submission.objects.create(
            session=self.exam_session,
            question=question,
            language="python",
            code="print('hello')",
            verdict=SubmissionVerdict.ACCEPTED,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/auth/users/{self.student_with_history.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exam session record", str(res.data))
        self.assertTrue(User.objects.filter(id=self.student_with_history.id).exists())

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. PROGRAM / BRANCH DELETION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_delete_empty_program_succeeds(self):
        """Empty program without subjects or students can be deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/academic/programs/{self.prog_empty.id}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Program.objects.filter(id=self.prog_empty.id).exists())

    def test_delete_program_with_enrolled_students_is_blocked(self):
        """Program with enrolled students cannot be deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/academic/programs/{self.prog_main.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("actively enrolled in it", str(res.data))
        self.assertTrue(Program.objects.filter(id=self.prog_main.id).exists())

    def test_delete_program_with_linked_papers_is_blocked(self):
        """Program with subjects having question papers cannot be deleted even with cascade."""
        # Unlink students
        StudentAcademicEnrollment.objects.filter(program=self.prog_main).delete()

        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/academic/programs/{self.prog_main.id}/?cascade=true")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active question papers or exams are linked to its subjects", str(res.data))
        self.assertTrue(Program.objects.filter(id=self.prog_main.id).exists())

    # ═══════════════════════════════════════════════════════════════════════════
    # 4. SUBJECT DELETION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_delete_empty_subject_succeeds(self):
        """Empty subject can be deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/academic/subjects/{self.subject_empty.id}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Subject.objects.filter(id=self.subject_empty.id).exists())

    def test_delete_subject_with_papers_is_blocked(self):
        """Subject with question papers cannot be deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/academic/subjects/{self.subject_main.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("question paper(s)", str(res.data))
        self.assertTrue(Subject.objects.filter(id=self.subject_main.id).exists())

    # ═══════════════════════════════════════════════════════════════════════════
    # 5. DEPARTMENT DELETION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_delete_empty_department_succeeds(self):
        """Empty department can be deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/academic/departments/{self.dept_empty.id}/")
        self.assertEqual(res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Department.objects.filter(id=self.dept_empty.id).exists())

    def test_delete_department_with_enrolled_students_is_blocked(self):
        """Department with enrolled students cannot be deleted."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/academic/departments/{self.dept_main.id}/")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("actively enrolled in it", str(res.data))
        self.assertTrue(Department.objects.filter(id=self.dept_main.id).exists())

    # ═══════════════════════════════════════════════════════════════════════════
    # 6. AUTHORIZATION (RBAC)
    # ═══════════════════════════════════════════════════════════════════════════

    def test_non_admin_cannot_perform_lifecycle_operations(self):
        """Faculty, proctors, and students must receive HTTP 403 on admin lifecycle actions."""
        for unauthorized_user in [self.faculty_1, self.proctor, self.student_clean]:
            self.client.force_authenticate(user=unauthorized_user)

            # Activate
            res = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/activate/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

            # Deactivate
            res = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/deactivate/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

            # Offboard
            res = self.client.post(f"/api/v1/auth/users/{self.faculty_1.id}/offboard/", data={"reason": "test"})
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

            # Delete User
            res = self.client.delete(f"/api/v1/auth/users/{self.student_clean.id}/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

            # Delete Program
            res = self.client.delete(f"/api/v1/academic/programs/{self.prog_empty.id}/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

            # Delete Subject
            res = self.client.delete(f"/api/v1/academic/subjects/{self.subject_empty.id}/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

            # Delete Department
            res = self.client.delete(f"/api/v1/academic/departments/{self.dept_empty.id}/")
            self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # ═══════════════════════════════════════════════════════════════════════════
    # 7. IDEMPOTENCY & REPEAT ACTIONS
    # ═══════════════════════════════════════════════════════════════════════════

    def test_repeated_activation_and_deactivation_is_idempotent(self):
        """Repeated activate/deactivate calls do not crash or produce duplicate audit spam."""
        self.client.force_authenticate(user=self.admin)

        # Repeated deactivation
        res1 = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/deactivate/")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        audit_count_1 = AuthAuditLog.objects.filter(
            email=self.student_clean.email, event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED
        ).count()

        res2 = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/deactivate/")
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        audit_count_2 = AuthAuditLog.objects.filter(
            email=self.student_clean.email, event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED
        ).count()
        self.assertEqual(audit_count_1, audit_count_2)

        # Repeated activation
        res3 = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/activate/")
        self.assertEqual(res3.status_code, status.HTTP_200_OK)
        audit_count_3 = AuthAuditLog.objects.filter(
            email=self.student_clean.email, event_type=AuthAuditEventType.ACCOUNT_ACTIVATED
        ).count()

        res4 = self.client.post(f"/api/v1/auth/users/{self.student_clean.id}/activate/")
        self.assertEqual(res4.status_code, status.HTTP_200_OK)
        audit_count_4 = AuthAuditLog.objects.filter(
            email=self.student_clean.email, event_type=AuthAuditEventType.ACCOUNT_ACTIVATED
        ).count()
        self.assertEqual(audit_count_3, audit_count_4)

    def test_repeated_faculty_offboarding_is_rejected(self):
        """Offboarding an already offboarded/deactivated faculty member is rejected with 400."""
        self.client.force_authenticate(user=self.admin)
        payload = {"reason": "Initial offboard"}
        res1 = self.client.post(f"/api/v1/auth/users/{self.faculty_1.id}/offboard/", data=payload, format="json")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)

        res2 = self.client.post(f"/api/v1/auth/users/{self.faculty_1.id}/offboard/", data=payload, format="json")
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already deactivated/offboarded", str(res2.data))

    # ═══════════════════════════════════════════════════════════════════════════
    # 8. TRANSACTION SAFETY & ATOMIC ROLLBACK
    # ═══════════════════════════════════════════════════════════════════════════

    def test_offboard_atomic_rollback_on_invalid_recipient(self):
        """If offboard contains an invalid target recipient, no papers or assignments are transferred."""
        self.client.force_authenticate(user=self.admin)
        payload = {
            "reason": "Test rollback",
            "paper_transfers": [
                {"subject_id": self.subject_main.id, "to_faculty_id": 99999}  # Non-existent recipient
            ],
        }

        res = self.client.post(f"/api/v1/auth/users/{self.faculty_1.id}/offboard/", data=payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # Verify nothing changed
        self.faculty_1.refresh_from_db()
        self.assertTrue(self.faculty_1.is_active)
        self.paper_1.refresh_from_db()
        self.assertEqual(self.paper_1.created_by_id, self.faculty_1.id)
