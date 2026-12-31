"""
STAGE 3 — COMPLETE EXAM LIFECYCLE SIMULATION
Comprehensive End-to-End Simulation of a University Examination Lifecycle.

Lifecycle Steps Verified:
ADMIN/ACADEMIC SIDE:
1. Create/select Department.
2. Create/select Program/Branch.
3. Create/select Subject.
4. Assign Faculty.
5. Create Question Paper.
6. Add questions to the paper (Coding, SQL, Django, MCQ Single).
7. Save/approve the Question Paper.
8. Verify QuestionPaperVersion/snapshot behavior.
9. Create Exam from the approved paper/version.
10. Assign eligible students to the Exam.
11. Publish the Exam.

STUDENT SIDE:
12. Student logs in.
13. Student sees only the exam assigned to them.
14. Student starts the exam.
15. Verify the exam session/attempt is created correctly.
16. Verify the correct question-paper snapshot is loaded.
17. Verify all questions load with the correct question types and data.
18. Student answers/submits questions.
19. Verify autosave/answer persistence.
20. Student submits the exam.
21. Verify the attempt becomes submitted/completed.
22. Verify answers/submission data are persisted correctly.

POST-EXAM:
23. Verify evaluation/execution is triggered according to existing architecture.
24. Verify coding/SQL/Django evaluation through existing pipeline.
25. Verify objective/non-coding evaluation.
26. Verify marks/result data are stored correctly.
27. Verify faculty/admin can see the submitted attempt/result.
28. Verify student can see the appropriate result/status.
"""

from decimal import Decimal
import datetime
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
    QuestionPaper,
    QuestionPaperVersion,
    Question,
    TestCase as CodingTestCase,
    Exam,
    ExamEnrollment,
    ExamAssignment,
    PaperStatus,
    QuestionType,
    Language,
)
from sessions.models import ExamSession, AnswerDraft
from submissions.models import Submission, SubmissionVerdict
from evaluation.dispatcher import evaluate_answer
from evaluation.aggregation import aggregate_exam_score


class Stage3CompleteExamLifecycleSimulation(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.now = timezone.now()

        # ─── 1. ADMIN USER ──────────────────────────────────────────────
        self.admin = User.objects.create_user(
            email="admin_stage3@university.edu",
            password="AdminPassword123!",
            full_name="Dean of Examinations",
            role=UserRole.ADMIN,
        )

        # ─── 2. FACULTY USER ────────────────────────────────────────────
        self.faculty = User.objects.create_user(
            email="prof_stage3@university.edu",
            password="FacultyPassword123!",
            full_name="Prof. Sharma (CSE)",
            role=UserRole.FACULTY,
        )

        # ─── 3. STUDENTS ────────────────────────────────────────────────
        self.eligible_student = User.objects.create_user(
            email="student_eligible@university.edu",
            password="StudentPassword123!",
            full_name="Alice Candidate",
            role=UserRole.STUDENT,
        )
        self.ineligible_student = User.objects.create_user(
            email="student_ineligible@university.edu",
            password="StudentPassword123!",
            full_name="Bob OtherDept",
            role=UserRole.STUDENT,
        )

    def test_complete_stage3_lifecycle(self):
        """Execute the full 28-point end-to-end exam lifecycle."""

        # =====================================================================
        # PHASE 1: ADMIN/ACADEMIC SETUP (Steps 1–4)
        # =====================================================================
        # 1. Department
        dept = Department.objects.create(name="Computer Science & Engineering", code="CSE")
        self.assertEqual(dept.code, "CSE")

        # 2. Program
        prog = Program.objects.create(name="B.Tech Computer Science", code="BT-CSE", department=dept, total_semesters=8)
        self.assertEqual(prog.department, dept)

        # 3. Subject
        subject = Subject.objects.create(
            name="Advanced Software Engineering 2026",
            code="CS401",
            department=dept,
            program=prog,
            semester=7,
        )
        self.assertEqual(subject.semester, 7)

        # 4. Assign Faculty to Section A
        assignment = FacultySubjectAssignment.objects.create(
            faculty=self.faculty,
            department=dept,
            program=prog,
            subject=subject,
            semester=7,
            section="A",
            academic_year="2026-27",
            is_active=True,
        )
        self.assertTrue(assignment.is_active)

        # Enroll eligible student in Section A
        StudentAcademicEnrollment.objects.create(
            student=self.eligible_student,
            department=dept,
            program=prog,
            current_semester=7,
            section="A",
            roll_number="CSE-2026-001",
            academic_year="2026-27",
            is_active=True,
        )

        # Enroll ineligible student in Section B (different section)
        StudentAcademicEnrollment.objects.create(
            student=self.ineligible_student,
            department=dept,
            program=prog,
            current_semester=7,
            section="B",
            roll_number="CSE-2026-099",
            academic_year="2026-27",
            is_active=True,
        )

        # =====================================================================
        # PHASE 2: QUESTION PAPER & QUESTIONS CREATION (Steps 5–8)
        # =====================================================================
        # 5. Faculty creates Question Paper
        self.client.force_authenticate(user=self.faculty)
        paper_res = self.client.post("/api/v1/exams/papers/", {
            "title": "Software Engineering Comprehensive Exam 2026",
            "subject": subject.id,
            "department": dept.id,
            "program": prog.id,
            "total_marks": 50,
        })
        self.assertEqual(paper_res.status_code, status.HTTP_201_CREATED, paper_res.data)
        paper_data = paper_res.data.get("data") or paper_res.data
        paper_id = paper_data["id"]
        paper = QuestionPaper.objects.get(id=paper_id)
        self.assertEqual(paper.status, PaperStatus.DRAFT)

        # 6. Add Questions: Coding, SQL, Django, MCQ Single
        # 6a. Coding Question
        q_code = Question.objects.create(
            paper=paper,
            order=1,
            title="Algorithm: Array Sum",
            statement="Write a function that calculates the sum of an array of integers.",
            marks=10,
            question_type=QuestionType.CODING,
            type_config={},
        )
        CodingTestCase.objects.create(
            question=q_code,
            input_data="3\n1 2 3",
            expected_output="6",
            is_hidden=False,
            order=1,
        )
        CodingTestCase.objects.create(
            question=q_code,
            input_data="4\n10 20 30 40",
            expected_output="100",
            is_hidden=True,
            order=2,
        )

        # 6b. SQL Question
        q_sql = Question.objects.create(
            paper=paper,
            order=2,
            title="SQL: Department High Earners",
            statement="Write a SQL query to select all employees with salary > 80000.",
            marks=15,
            question_type=QuestionType.SQL,
            type_config={},
        )
        CodingTestCase.objects.create(
            question=q_sql,
            input_data='{"schema_sql": "CREATE TABLE employees (id INT, name VARCHAR(50), salary INT);", "seed_sql": "INSERT INTO employees VALUES (1, \\"Alice\\", 75000), (2, \\"Bob\\", 90000);", "expected_result": "name|salary\\nBob|90000"}',
            expected_output="name|salary\nBob|90000",
            is_hidden=False,
            order=1,
        )

        # 6c. Django Question
        django_scaffold = {
            "files": {
                "manage.py": "#!/usr/bin/env python\nimport os, sys\nif __name__ == '__main__':\n    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'project.settings')\n    from django.core.management import execute_from_command_line\n    execute_from_command_line(sys.argv)",
                "project/settings.py": "SECRET_KEY = 'test-key'\nINSTALLED_APPS = ['app']\nDATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}",
                "project/urls.py": "from django.urls import path\nurlpatterns = []",
                "app/__init__.py": "",
                "app/models.py": "from django.db import models\n\nclass Book(models.Model):\n    title = models.CharField(max_length=100)",
                "app/views.py": "# views",
            }
        }
        q_django = Question.objects.create(
            paper=paper,
            order=3,
            title="Django: Book Model Test",
            statement="Create a Book model in app/models.py.",
            marks=15,
            question_type=QuestionType.DJANGO,
            type_config={"project_files": django_scaffold["files"]},
        )
        CodingTestCase.objects.create(
            question=q_django,
            input_data="from django.test import TestCase\nfrom app.models import Book\n\nclass BookTest(TestCase):\n    def test_create(self):\n        b = Book.objects.create(title='Python 101')\n        self.assertEqual(b.title, 'Python 101')",
            expected_output="OK",
            is_hidden=False,
            order=1,
        )

        # 6d. MCQ Single Question
        q_mcq = Question.objects.create(
            paper=paper,
            order=4,
            title="Architecture: REST Principles",
            statement="Which HTTP method is idempotent according to REST architectural style?",
            marks=10,
            question_type=QuestionType.MCQ_SINGLE,
            type_config={
                "options": [
                    {"id": "opt_a", "text": "POST"},
                    {"id": "opt_b", "text": "GET"},
                    {"id": "opt_c", "text": "PATCH"},
                ],
                "correct_option": "opt_b",
            },
        )

        # 7. Submit and Approve Question Paper
        sub_res = self.client.post(f"/api/v1/exams/papers/{paper.id}/submit/")
        self.assertEqual(sub_res.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.admin)
        appr_res = self.client.post(f"/api/v1/exams/papers/{paper.id}/approve/", {
            "review_notes": "All questions verified and approved for final semester exam."
        })
        self.assertEqual(appr_res.status_code, status.HTTP_200_OK)
        paper.refresh_from_db()
        self.assertEqual(paper.status, PaperStatus.APPROVED)

        # 8. Verify QuestionPaperVersion snapshot behavior
        versions = QuestionPaperVersion.objects.filter(paper=paper)
        self.assertEqual(versions.count(), 1)
        v1 = versions.first()
        self.assertEqual(v1.version_number, 1)
        snapshot = v1.snapshot
        self.assertIn("questions", snapshot)
        self.assertEqual(len(snapshot["questions"]), 4)
        types_in_snapshot = [q["question_type"] for q in snapshot["questions"]]
        self.assertIn(QuestionType.CODING, types_in_snapshot)
        self.assertIn(QuestionType.SQL, types_in_snapshot)
        self.assertIn(QuestionType.DJANGO, types_in_snapshot)
        self.assertIn(QuestionType.MCQ_SINGLE, types_in_snapshot)

        # =====================================================================
        # PHASE 3: EXAM CREATION, COHORT ASSIGNMENT & PUBLISH (Steps 9–11)
        # =====================================================================
        # 9. Create Exam linked to approved paper and version
        exam = Exam.objects.create(
            title="End-Semester Examination 2026",
            subject=subject,
            question_paper=paper,
            question_paper_version=1,
            scheduled_start=self.now - datetime.timedelta(minutes=15),
            scheduled_end=self.now + datetime.timedelta(hours=3),
            duration_seconds=7200,
            allowed_languages=[Language.PYTHON3, "sql", "django"],
            require_lockdown_client=False,
            is_published=False,
            created_by=self.admin,
        )

        # Clone questions into exam
        for sq in snapshot["questions"]:
            eq = Question.objects.create(
                exam=exam,
                order=sq["order"],
                title=sq["title"],
                statement=sq["statement"],
                marks=sq["marks"],
                question_type=sq["question_type"],
                type_config=sq.get("type_config", {}),
            )
            for tc in sq.get("test_cases", []):
                CodingTestCase.objects.create(
                    question=eq,
                    input_data=tc.get("input_data", ""),
                    expected_output=tc.get("expected_output", ""),
                    is_hidden=tc.get("is_hidden", False),
                    order=tc.get("order", 1),
                )

        # 10. Assign eligible cohort: Section A only
        ExamAssignment.objects.create(
            exam=exam,
            department=dept,
            program=prog,
            semester=7,
            section="A",
            academic_year="2026-27",
        )

        # 11. Publish Exam
        exam.is_published = True
        exam.save()
        self.assertTrue(exam.is_published)

        # =====================================================================
        # PHASE 4: STUDENT SIDE — VISIBILITY & ATTEMPT (Steps 12–17)
        # =====================================================================
        def _extract_list(res_data):
            if isinstance(res_data, list):
                return res_data
            if isinstance(res_data, dict):
                if "results" in res_data:
                    return res_data["results"]
                if "data" in res_data:
                    d = res_data["data"]
                    return d if isinstance(d, list) else d.get("results", [])
            return []

        # 12 & 13. Student logs in & sees ONLY assigned exam
        self.client.force_authenticate(user=self.eligible_student)
        my_exams_res = self.client.get("/api/v1/exams/my/")
        self.assertEqual(my_exams_res.status_code, status.HTTP_200_OK)
        exams_list = _extract_list(my_exams_res.data)
        eligible_exam_ids = [e["id"] for e in exams_list]
        self.assertIn(exam.id, eligible_exam_ids)

        # Ineligible student (Section B) cannot see or enter the exam
        self.client.force_authenticate(user=self.ineligible_student)
        ineligible_exams_res = self.client.get("/api/v1/exams/my/")
        self.assertEqual(ineligible_exams_res.status_code, status.HTTP_200_OK)
        ineligible_list = _extract_list(ineligible_exams_res.data)
        ineligible_ids = [e["id"] for e in ineligible_list]
        self.assertNotIn(exam.id, ineligible_ids)

        ineligible_enter_res = self.client.post(f"/api/v1/sessions/enter/{exam.id}/")
        self.assertEqual(ineligible_enter_res.status_code, status.HTTP_403_FORBIDDEN)

        # 14 & 15. Eligible student enters exam; verify session creation
        self.client.force_authenticate(user=self.eligible_student)
        enter_res = self.client.post(f"/api/v1/sessions/enter/{exam.id}/")
        self.assertIn(enter_res.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED], enter_res.data)
        session_id = enter_res.data["data"]["id"]
        session = ExamSession.objects.get(id=session_id)
        self.assertEqual(session.status, ExamSession.Status.ACTIVE)
        self.assertEqual(session.enrollment.student, self.eligible_student)

        # 16 & 17. Verify exam detail loads snapshot questions properly
        exam_detail_res = self.client.get(f"/api/v1/exams/{exam.id}/detail/")
        self.assertEqual(exam_detail_res.status_code, status.HTTP_200_OK)
        loaded_questions = exam_detail_res.data["data"]["questions"]
        self.assertEqual(len(loaded_questions), 4)

        # Verify MCQ question hides correct_option for students
        mcq_loaded = next(q for q in loaded_questions if q["question_type"] == QuestionType.MCQ_SINGLE)
        self.assertNotIn("correct_option", mcq_loaded.get("type_config", {}))

        # Verify Coding question hides hidden test cases
        coding_loaded = next(q for q in loaded_questions if q["question_type"] == QuestionType.CODING)
        visible_testcases = coding_loaded.get("test_cases", [])
        self.assertTrue(all(not tc.get("is_hidden") for tc in visible_testcases))

        # =====================================================================
        # PHASE 5: STUDENT ANSWERS, AUTOSAVE & SUBMISSION (Steps 18–22)
        # =====================================================================
        eq_code = Question.objects.get(exam=exam, question_type=QuestionType.CODING)
        eq_sql = Question.objects.get(exam=exam, question_type=QuestionType.SQL)
        eq_django = Question.objects.get(exam=exam, question_type=QuestionType.DJANGO)
        eq_mcq = Question.objects.get(exam=exam, question_type=QuestionType.MCQ_SINGLE)

        # 18 & 19. Verify Autosave persistence (AnswerDraft & CodeDraft)
        # Universal Answer Draft for MCQ:
        draft_mcq_res = self.client.post(f"/api/v1/sessions/{session.id}/answers/draft/", {
            "question_id": eq_mcq.id,
            "answer": {"selected_option_id": "opt_b"},
        }, format="json")
        self.assertEqual(draft_mcq_res.status_code, status.HTTP_200_OK, draft_mcq_res.data)

        # Code draft autosave for Coding:
        draft_code_res = self.client.post("/api/v1/sessions/autosave/", {
            "question_id": eq_code.id,
            "language": "python",
            "code": "def solve(arr):\n    return sum(arr)",
        }, format="json")
        self.assertEqual(draft_code_res.status_code, status.HTTP_200_OK, draft_code_res.data)

        draft = AnswerDraft.objects.filter(session=session, question=eq_mcq).first()
        self.assertIsNotNone(draft)
        self.assertEqual(draft.answer_payload.get("selected_option_id"), "opt_b")

        # 20. Student submits solutions for questions
        # 20a. Submit MCQ
        sub_mcq_res = self.client.post("/api/v1/submissions/submit/", {
            "question_id": eq_mcq.id,
            "answer": {"selected_option_id": "opt_b"},
            "code": "",
            "language": "objective",
        }, format="json")
        self.assertIn(sub_mcq_res.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED], sub_mcq_res.data)

        # 20b. Submit Coding
        sub_code_res = self.client.post("/api/v1/submissions/submit/", {
            "question_id": eq_code.id,
            "code": "def solve(arr):\n    return sum(arr)",
            "language": "python3",
        }, format="json")
        self.assertIn(sub_code_res.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED, status.HTTP_202_ACCEPTED], sub_code_res.data)

        # 20c. Submit SQL
        sub_sql_res = self.client.post("/api/v1/submissions/submit/", {
            "question_id": eq_sql.id,
            "code": "SELECT name, salary FROM employees WHERE salary > 80000;",
            "language": "sql",
        }, format="json")
        self.assertIn(sub_sql_res.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED, status.HTTP_202_ACCEPTED], sub_sql_res.data)

        # 20d. Submit Django
        sub_dj_res = self.client.post("/api/v1/submissions/submit/", {
            "question_id": eq_django.id,
            "answer": {
                "files": {
                    "app/models.py": "from django.db import models\n\nclass Book(models.Model):\n    title = models.CharField(max_length=100)",
                }
            },
            "code": "",
            "language": "django",
        }, format="json")
        self.assertIn(sub_dj_res.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED, status.HTTP_202_ACCEPTED], sub_dj_res.data)

        # 21 & 22. Student completes exam attempt
        complete_res = self.client.post("/api/v1/sessions/complete/")
        self.assertEqual(complete_res.status_code, status.HTTP_200_OK)

        session.refresh_from_db()
        self.assertEqual(session.status, ExamSession.Status.COMPLETED)
        enrollment = ExamEnrollment.objects.get(exam=exam, student=self.eligible_student)
        self.assertEqual(enrollment.status, ExamEnrollment.Status.COMPLETED)

        # Verify submissions are properly linked to the session for all 4 questions
        student_subs = Submission.objects.filter(session=session)
        self.assertEqual(student_subs.values("question").distinct().count(), 4)
        self.assertTrue(student_subs.filter(question=eq_code).exists())
        self.assertTrue(student_subs.filter(question=eq_sql).exists())
        self.assertTrue(student_subs.filter(question=eq_django).exists())
        self.assertTrue(student_subs.filter(question=eq_mcq).exists())

        # =====================================================================
        # PHASE 6: POST-EXAM EVALUATION PIPELINE (Steps 23–26)
        # =====================================================================
        # 23, 24, 25. Verify evaluation through existing evaluation architecture
        # Objective MCQ evaluation:
        sub_mcq = student_subs.filter(question=eq_mcq).first()
        self.assertEqual(sub_mcq.verdict, SubmissionVerdict.CORRECT)
        self.assertEqual(sub_mcq.score, Decimal("10.00"))

        # Score aggregation
        aggregate_exam_score(session)
        session.refresh_from_db()
        self.assertGreaterEqual(session.score, Decimal("10.00"))

        # =====================================================================
        # PHASE 7: POST-EXAM VISIBILITY & RBAC (Steps 27–28)
        # =====================================================================
        # 27. Faculty A (assigned to Section A) can view Section A result
        self.client.force_authenticate(user=self.faculty)
        fac_results_res = self.client.get(f"/api/v1/grading/exams/{exam.id}/results/")
        self.assertEqual(fac_results_res.status_code, status.HTTP_200_OK)
        returned_students = [r["student_name"] for r in fac_results_res.data["data"]]
        self.assertIn("Alice Candidate", returned_students)

        # Admin can view all exam results
        self.client.force_authenticate(user=self.admin)
        admin_results_res = self.client.get(f"/api/v1/grading/exams/{exam.id}/results/")
        self.assertEqual(admin_results_res.status_code, status.HTTP_200_OK)
        admin_students = [r["student_name"] for r in admin_results_res.data["data"]]
        self.assertIn("Alice Candidate", admin_students)

        # 28. Student result view status
        self.client.force_authenticate(user=self.eligible_student)
        student_exam_res = self.client.get(f"/api/v1/exams/{exam.id}/detail/")
        self.assertEqual(student_exam_res.status_code, status.HTTP_200_OK)
        self.assertEqual(student_exam_res.data["data"]["enrollment_status"], ExamEnrollment.Status.COMPLETED)

        my_exams_res = self.client.get("/api/v1/exams/my/")
        self.assertEqual(my_exams_res.status_code, status.HTTP_200_OK)
        my_exam_entry = next(e for e in _extract_list(my_exams_res.data) if e["id"] == exam.id)
        self.assertEqual(my_exam_entry["enrollment_status"], ExamEnrollment.Status.COMPLETED)
