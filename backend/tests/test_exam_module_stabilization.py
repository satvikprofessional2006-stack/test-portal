import json
from datetime import timedelta
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, UserRole
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import (
    Exam,
    ExamAssignment,
    ExamEnrollment,
    Question,
    TestCase,
    QuestionPaper,
    QuestionPaperVersion,
    PaperStatus,
)
from sessions.models import ExamSession
from submissions.models import Submission


class ExamModuleStabilizationTests(APITestCase):
    def setUp(self):
        # Users
        self.admin = User.objects.create_user(
            email="admin_exam@test.com",
            password="Password123!",
            role=UserRole.ADMIN,
            full_name="Chief Admin",
        )
        self.proctor = User.objects.create_user(
            email="proctor_exam@test.com",
            password="Password123!",
            role=UserRole.PROCTOR,
            full_name="Proctor User",
        )
        self.faculty = User.objects.create_user(
            email="faculty_exam@test.com",
            password="Password123!",
            role=UserRole.FACULTY,
            full_name="Faculty User",
        )
        self.student = User.objects.create_user(
            email="student_exam@test.com",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Student User",
        )
        self.other_student = User.objects.create_user(
            email="other_student@test.com",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Other Student",
        )

        # Academic structure
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.other_dept = Department.objects.create(code="ECE", name="Electronics")
        self.prog = Program.objects.create(
            department=self.dept, code="BTECH_CSE", name="B.Tech CSE", total_semesters=8
        )
        self.other_prog = Program.objects.create(
            department=self.other_dept, code="BTECH_ECE", name="B.Tech ECE", total_semesters=8
        )
        self.subject = Subject.objects.create(
            department=self.dept, program=self.prog, code="CS301", name="Data Structures"
        )
        self.other_subject = Subject.objects.create(
            department=self.other_dept, program=self.other_prog, code="EC301", name="Signals"
        )

        # Student ExamEnrollment
        StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept,
            program=self.prog,
            current_semester=3,
        )

        # Question Paper
        self.paper = QuestionPaper.objects.create(
            title="DS Midterm Paper",
            department=self.dept,
            subject=self.subject,
            created_by=self.faculty,
            status=PaperStatus.APPROVED,
            approved_by=self.admin,
            approved_at=timezone.now(),
        )
        self.paper_q = Question.objects.create(
            paper=self.paper,
            title="Reverse Array",
            statement="Reverse an array of integers.",
            order=1,
            marks=10,
            allowed_languages=["python"],
        )
        self.paper_tc = TestCase.objects.create(
            question=self.paper_q,
            input_data="[1, 2, 3]",
            expected_output="[3, 2, 1]",
            is_hidden=False,
            order=1,
        )
        # Snapshot
        snapshot_data = {
            "title": self.paper.title,
            "subject_id": self.paper.subject_id,
            "questions": [
                {
                    "title": self.paper_q.title,
                    "statement": self.paper_q.statement,
                    "order": self.paper_q.order,
                    "marks": self.paper_q.marks,
                    "time_limit_ms": self.paper_q.time_limit_ms,
                    "memory_limit_mb": self.paper_q.memory_limit_mb,
                    "allowed_languages": self.paper_q.allowed_languages,
                    "test_cases": [
                        {
                            "input_data": self.paper_tc.input_data,
                            "expected_output": self.paper_tc.expected_output,
                            "is_hidden": self.paper_tc.is_hidden,
                            "order": self.paper_tc.order,
                        }
                    ],
                }
            ],
        }
        self.version = QuestionPaperVersion.objects.create(
            paper=self.paper,
            version_number=1,
            status=PaperStatus.APPROVED,
            snapshot=snapshot_data,
            created_by=self.admin,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # A. EXAM CREATION & PAPER IMMUTABILITY
    # ──────────────────────────────────────────────────────────────────────────
    def test_cannot_create_exam_from_draft_paper(self):
        draft_paper = QuestionPaper.objects.create(
            title="Draft Paper",
            department=self.dept,
            subject=self.subject,
            created_by=self.faculty,
            status=PaperStatus.DRAFT,
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            "/api/v1/exams/",
            {
                "title": "Invalid Exam",
                "question_paper": draft_paper.id,
                "subject": self.subject.id,
                "scheduled_start": (timezone.now() + timedelta(hours=1)).isoformat(),
                "scheduled_end": (timezone.now() + timedelta(hours=3)).isoformat(),
                "duration_seconds": 3600,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("approved", str(res.data).lower())

    def test_exam_creation_isolates_questions_from_source_paper(self):
        """Questions cloned into Exam must NOT retain paper=paper, preventing count pollution."""
        initial_paper_questions_count = self.paper.questions.count()
        self.assertEqual(initial_paper_questions_count, 1)

        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            "/api/v1/exams/",
            {
                "title": "DS Midterm Exam",
                "question_paper": self.paper.id,
                "question_paper_version": 1,
                "subject": self.subject.id,
                "scheduled_start": (timezone.now() + timedelta(hours=1)).isoformat(),
                "scheduled_end": (timezone.now() + timedelta(hours=3)).isoformat(),
                "duration_seconds": 3600,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        exam_id = res.data["id"]

        exam = Exam.objects.get(id=exam_id)
        # Exam has 1 question cloned
        self.assertEqual(exam.questions.count(), 1)
        cloned_q = exam.questions.first()
        self.assertIsNone(cloned_q.paper, "Cloned question must have paper=None")

        # Crucial check: Source paper question count did not double
        self.assertEqual(self.paper.questions.count(), 1)

    def test_direct_question_modification_blocked_on_paper_backed_exam(self):
        """Admin cannot mutate or delete questions directly if exam is bound to QuestionPaper."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            "/api/v1/exams/",
            {
                "title": "Bound Exam",
                "question_paper": self.paper.id,
                "subject": self.subject.id,
                "scheduled_start": (timezone.now() + timedelta(hours=1)).isoformat(),
                "scheduled_end": (timezone.now() + timedelta(hours=3)).isoformat(),
                "duration_seconds": 3600,
            },
            format="json",
        )
        exam_id = res.data["id"]
        exam = Exam.objects.get(id=exam_id)
        q = exam.questions.first()

        # Try to add question
        add_res = self.client.post(
            f"/api/v1/exams/{exam_id}/questions/",
            {"title": "Tamper Question", "statement": "None", "order": 2, "marks": 5},
            format="json",
        )
        self.assertEqual(add_res.status_code, status.HTTP_403_FORBIDDEN)

        # Try to delete question
        del_res = self.client.delete(f"/api/v1/exams/{exam_id}/questions/{q.id}/")
        self.assertEqual(del_res.status_code, status.HTTP_403_FORBIDDEN)

    # ──────────────────────────────────────────────────────────────────────────
    # B. ACADEMIC SCOPING & ASSIGNMENT INTEGRITY
    # ──────────────────────────────────────────────────────────────────────────
    def test_exam_assignment_validates_department_program_match(self):
        """ExamAssignment cannot assign a program to a non-owning department."""
        exam = Exam.objects.create(
            title="Dept Test Exam",
            subject=self.subject,
            created_by=self.admin,
            scheduled_start=timezone.now() + timedelta(hours=1),
            scheduled_end=timezone.now() + timedelta(hours=3),
            duration_seconds=3600,
        )
        self.client.force_authenticate(user=self.admin)

        # Attempt to pair ECE program with CSE department
        res = self.client.post(
            f"/api/v1/exams/{exam.id}/assignments/",
            {"department": self.dept.id, "program": self.other_prog.id},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("belongs to department", str(res.data).lower())

    def test_exam_assignment_validates_semester_bounds(self):
        """Semester must be within program total_semesters."""
        exam = Exam.objects.create(
            title="Semester Bound Exam",
            subject=self.subject,
            created_by=self.admin,
            scheduled_start=timezone.now() + timedelta(hours=1),
            scheduled_end=timezone.now() + timedelta(hours=3),
            duration_seconds=3600,
        )
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            f"/api/v1/exams/{exam.id}/assignments/",
            {"department": self.dept.id, "program": self.prog.id, "semester": 99},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exceeds program maximum", str(res.data).lower())

    def test_published_academic_exam_requires_cohort_assignment(self):
        """An academic exam cannot be published without at least one cohort assignment."""
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(
            "/api/v1/exams/",
            {
                "title": "Academic Exam Without Cohort",
                "subject": self.subject.id,
                "is_published": True,
                "scheduled_start": (timezone.now() + timedelta(hours=1)).isoformat(),
                "scheduled_end": (timezone.now() + timedelta(hours=3)).isoformat(),
                "duration_seconds": 3600,
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("cohort examassignment", str(res.data).lower())

    def test_student_scoping_enforced_in_exams_list(self):
        """Student only sees exams assigned to their department/program/semester."""
        exam = Exam.objects.create(
            title="CSE S3 Exam",
            subject=self.subject,
            created_by=self.admin,
            is_published=True,
            scheduled_start=timezone.now() + timedelta(hours=1),
            scheduled_end=timezone.now() + timedelta(hours=3),
            duration_seconds=3600,
        )
        ExamAssignment.objects.create(
            exam=exam, department=self.dept, program=self.prog, semester=3
        )

        other_exam = Exam.objects.create(
            title="ECE S3 Exam",
            subject=self.other_subject,
            created_by=self.admin,
            is_published=True,
            scheduled_start=timezone.now() + timedelta(hours=1),
            scheduled_end=timezone.now() + timedelta(hours=3),
            duration_seconds=3600,
        )
        ExamAssignment.objects.create(
            exam=other_exam, department=self.other_dept, program=self.other_prog, semester=3
        )

        self.client.force_authenticate(user=self.student)
        res = self.client.get("/api/v1/exams/my/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        exam_ids = [e["id"] for e in (res.data.get("results") or res.data)]
        self.assertIn(exam.id, exam_ids)
        self.assertNotIn(other_exam.id, exam_ids)

    # ──────────────────────────────────────────────────────────────────────────
    # C. EXAM SESSION LIFECYCLE & SECURITY
    # ──────────────────────────────────────────────────────────────────────────
    def test_cannot_delete_exam_with_existing_sessions(self):
        """Attempting to delete an exam that has student sessions must return 403, not crash 500."""
        exam = Exam.objects.create(
            title="Session Exam",
            subject=self.subject,
            created_by=self.admin,
            is_published=True,
            scheduled_start=timezone.now() - timedelta(minutes=10),
            scheduled_end=timezone.now() + timedelta(hours=1),
            duration_seconds=3600,
        )
        enr = ExamEnrollment.objects.create(exam=exam, student=self.student)
        ExamSession.objects.create(
            enrollment=enr,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(hours=1),
            status=ExamSession.Status.ACTIVE,
        )

        self.client.force_authenticate(user=self.admin)
        res = self.client.delete(f"/api/v1/exams/{exam.id}/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("cannot delete", str(res.data).lower())

    def test_cannot_submit_or_run_code_before_scheduled_start(self):
        """Early login does NOT allow running or submitting code before scheduled_start."""
        now = timezone.now()
        exam = Exam.objects.create(
            title="Future Exam",
            subject=self.subject,
            created_by=self.admin,
            is_published=True,
            scheduled_start=now + timedelta(minutes=30),  # starts in 30 mins
            scheduled_end=now + timedelta(hours=2),
            duration_seconds=3600,
            early_login_minutes=45,
        )
        q = Question.objects.create(
            exam=exam,
            title="Early Q",
            statement="Write code",
            order=1,
            marks=10,
        )
        enr = ExamEnrollment.objects.create(exam=exam, student=self.student)
        session = ExamSession.objects.create(
            enrollment=enr,
            started_at=now,
            expires_at=now + timedelta(hours=1),
            status=ExamSession.Status.ACTIVE,
        )

        self.client.force_authenticate(user=self.student)

        # Run code check
        run_res = self.client.post(
            "/api/v1/submissions/run/",
            {
                "session_id": session.id,
                "question_id": q.id,
                "language": "python",
                "code": "print(1)",
            },
            format="json",
        )
        self.assertEqual(run_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("has not started yet", str(run_res.data).lower())

        # Submit code check
        sub_res = self.client.post(
            "/api/v1/submissions/submit/",
            {
                "session_id": session.id,
                "question_id": q.id,
                "language": "python",
                "code": "print(1)",
            },
            format="json",
        )
        self.assertEqual(sub_res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("has not started yet", str(sub_res.data).lower())

    def test_expired_session_on_previous_exam_auto_completes_on_new_exam_entry(self):
        """Student with expired active session on past exam can enter new exam without 409 conflict."""
        past_exam = Exam.objects.create(
            title="Past Exam",
            subject=self.subject,
            created_by=self.admin,
            is_published=True,
            scheduled_start=timezone.now() - timedelta(hours=3),
            scheduled_end=timezone.now() - timedelta(hours=1),
            duration_seconds=1800,  # 30 mins
        )
        ExamAssignment.objects.create(
            exam=past_exam, department=self.dept, program=self.prog, semester=3
        )
        past_enr = ExamEnrollment.objects.create(exam=past_exam, student=self.student)
        past_session = ExamSession.objects.create(
            enrollment=past_enr,
            started_at=timezone.now() - timedelta(hours=2),
            expires_at=timezone.now() - timedelta(hours=1, minutes=30),
            status=ExamSession.Status.ACTIVE,
        )

        current_exam = Exam.objects.create(
            title="Current Exam",
            subject=self.subject,
            created_by=self.admin,
            is_published=True,
            scheduled_start=timezone.now() - timedelta(minutes=5),
            scheduled_end=timezone.now() + timedelta(hours=1),
            duration_seconds=3600,
        )
        ExamAssignment.objects.create(
            exam=current_exam, department=self.dept, program=self.prog, semester=3
        )
        ExamEnrollment.objects.create(exam=current_exam, student=self.student)

        self.client.force_authenticate(user=self.student)
        res = self.client.post(
            f"/api/v1/sessions/enter/{current_exam.id}/",
            {},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Confirm old session was auto-submitted
        past_session.refresh_from_db()
        self.assertEqual(past_session.status, ExamSession.Status.AUTO_SUBMITTED)

    def test_proctor_has_permission_for_active_sessions_view(self):
        """Proctor role has access to monitor and extend sessions."""
        exam = Exam.objects.create(
            title="Proctored Exam",
            subject=self.subject,
            created_by=self.admin,
            is_published=True,
            scheduled_start=timezone.now() - timedelta(minutes=10),
            scheduled_end=timezone.now() + timedelta(hours=1),
            duration_seconds=3600,
        )
        enr = ExamEnrollment.objects.create(exam=exam, student=self.student)
        session = ExamSession.objects.create(
            enrollment=enr,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(hours=1),
            status=ExamSession.Status.ACTIVE,
        )

        self.client.force_authenticate(user=self.proctor)
        list_res = self.client.get(f"/api/v1/sessions/active/?exam_id={exam.id}")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)

        extend_res = self.client.post(
            f"/api/v1/sessions/{session.id}/extend/",
            {"extra_seconds": 300},
            format="json",
        )
        self.assertEqual(extend_res.status_code, status.HTTP_200_OK)
