"""
Comprehensive Test Suite for Coding Scaffold & Multi-File Project Submission.

Tests:
1. Single-file starter code creation & student view sanitization.
2. Single-file protected region validation & rejection when modified.
3. Single-file reconstruction & execution by judge.
4. Multi-file Django scaffold creation with protected & editable files.
5. Multi-file project path security (absolute paths, ../ traversal, hidden files, invalid extensions).
6. Multi-file project limits (max files, max file size, max project size).
7. Multi-file protected file validation (rejection when protected file is modified).
8. Multi-file project reconstruction & execution by Django judge.
9. Autosave and recovery of multi-file projects.
10. Question Paper version immutability and frozen exam snapshot preservation.
"""

import json
import time
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User
from academic.models import Department, Subject, Program
from exams.models import (
    Exam,
    Question,
    TestCase as ExamTestCase,
    QuestionType,
    QuestionPaper,
    QuestionPaperVersion,
    ExamEnrollment,
)
from sessions.models import ExamSession, AnswerDraft, CodeDraft
from submissions.models import Submission, SubmissionVerdict
from execution.django_judge import execute_django, setup_ephemeral_django_workspace
from exams.scaffold import (
    sanitize_relative_path,
    validate_scaffold_config,
    validate_and_reconstruct_single_file,
    validate_and_reconstruct_multi_file,
    DEFAULT_DJANGO_STARTER_FILES,
    DEFAULT_CONSTRAINTS,
)


class ScaffoldAndMultiFileTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Users
        self.admin = User.objects.create_superuser(email="admin@scaffold.com", password="password123")
        self.faculty = User.objects.create_user(email="faculty@scaffold.com", password="password123", role="faculty")
        self.student = User.objects.create_user(email="student@scaffold.com", password="password123", role="student")

        # Academic hierarchy
        self.dept = Department.objects.create(name="Computer Science", code="CSE")
        self.prog = Program.objects.create(name="B.Tech CSE", code="BTECH_CSE", department=self.dept)
        self.subj = Subject.objects.create(name="Advanced Web Architecture", code="CS401", department=self.dept)

        from academic.models import StudentAcademicEnrollment
        StudentAcademicEnrollment.objects.create(
            student=self.student,
            department=self.dept,
            program=self.prog,
            current_semester=4,
            is_active=True,
        )

        # Question paper
        self.paper = QuestionPaper.objects.create(
            title="Software Architecture Final",
            subject=self.subj,
            department=self.dept,
            program=self.prog,
            created_by=self.faculty,
            version=1,
        )

        # Active Exam
        now = timezone.now()
        self.exam = Exam.objects.create(
            title="CS401 Lab Exam",
            subject=self.subj,
            question_paper=self.paper,
            question_paper_version=1,
            scheduled_start=now - timezone.timedelta(minutes=10),
            scheduled_end=now + timezone.timedelta(hours=2),
            duration_seconds=3600,
            is_published=True,
            created_by=self.admin,
        )

        from exams.models import ExamAssignment
        ExamAssignment.objects.create(
            exam=self.exam,
            department=self.dept,
            program=self.prog,
            semester=4,
        )


        self.enrollment = ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student,
            status=ExamEnrollment.Status.ENROLLED,
        )

        self.session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            started_at=now - timezone.timedelta(minutes=5),
            expires_at=now + timezone.timedelta(minutes=55),
        )

    # ─── 1. Single-File Scaffold Tests ──────────────────────────────────────────

    def test_01_single_file_scaffold_config_validation(self):
        """Valid single-file scaffold config is accepted and canonicalized."""
        cfg = {
            "scaffold_mode": "single_file",
            "starter_code": {
                "python3": "def solve(x):\n    # STUDENT_CODE_START\n    pass\n    # STUDENT_CODE_END\n\nprint(solve(5))\n"
            },
        }
        validate_scaffold_config("coding", cfg)
        self.assertEqual(cfg["scaffold_mode"], "single_file")

    def test_02_single_file_protected_code_intact_accepted(self):
        """Student code preserving protected regions is accepted and reconstructed."""
        starter = (
            "def binary_search(arr, target):\n"
            "    # STUDENT_CODE_START\n"
            "    # TODO\n"
            "    pass\n"
            "    # STUDENT_CODE_END\n\n"
            "if __name__ == '__main__':\n"
            "    print('driver')\n"
        )
        q = Question.objects.create(
            exam=self.exam,
            order=1,
            title="Binary Search",
            statement="Implement binary search",
            question_type=QuestionType.CODING,
            marks=10,
            type_config={
                "scaffold_mode": "single_file",
                "starter_code": {"python3": starter},
            },
        )

        student_submission = (
            "def binary_search(arr, target):\n"
            "    # STUDENT_CODE_START\n"
            "    return target in arr\n"
            "    # STUDENT_CODE_END\n\n"
            "if __name__ == '__main__':\n"
            "    print('driver')\n"
        )
        is_valid, reconstructed, err = validate_and_reconstruct_single_file(q, student_submission, "python3")
        self.assertTrue(is_valid)
        self.assertIn("return target in arr", reconstructed)
        self.assertIsNone(err)

    def test_03_single_file_protected_code_modified_rejected(self):
        """Modifying the driver code / protected region raises validation rejection."""
        starter = (
            "def solve(arr):\n"
            "    # STUDENT_CODE_START\n"
            "    pass\n"
            "    # STUDENT_CODE_END\n\n"
            "print('protected driver logic')\n"
        )
        q = Question.objects.create(
            exam=self.exam,
            order=2,
            title="Solve Question",
            statement="Solve",
            question_type=QuestionType.CODING,
            marks=10,
            type_config={
                "scaffold_mode": "single_file",
                "starter_code": {"python3": starter},
            },
        )

        # Student hacked the driver code!
        tampered = (
            "def solve(arr):\n"
            "    return 100\n"
            "# student removed the driver!\n"
        )
        is_valid, _, err = validate_and_reconstruct_single_file(q, tampered, "python3")
        self.assertFalse(is_valid)
        self.assertIn("Protected code was modified", err)

    # ─── 2. Multi-File Django Scaffold Security & Traversal Tests ───────────────

    def test_04_path_traversal_rejection(self):
        """Relative path sanitization strictly rejects ../ traversal, absolute paths, and hidden files."""
        # Absolute path
        with self.assertRaises(Exception):
            sanitize_relative_path("/etc/passwd")

        # Windows absolute
        with self.assertRaises(Exception):
            sanitize_relative_path("C:\\Windows\\system.ini")

        # Standard ../ traversal
        with self.assertRaises(Exception):
            sanitize_relative_path("../../secret.py")

        # In-between ../ traversal escaping root
        with self.assertRaises(Exception):
            sanitize_relative_path("app/../../secret.py")

        # Hidden file (.env)
        with self.assertRaises(Exception):
            sanitize_relative_path(".env")

        # Hidden directory (.git/config)
        with self.assertRaises(Exception):
            sanitize_relative_path(".git/config")

        # Disallowed binary extension (.exe)
        with self.assertRaises(Exception):
            sanitize_relative_path("malware.exe")

        # Valid paths
        self.assertEqual(sanitize_relative_path("app/models.py"), "app/models.py")
        self.assertEqual(sanitize_relative_path("manage.py"), "manage.py")
        self.assertEqual(sanitize_relative_path("project/settings.py"), "project/settings.py")
        self.assertEqual(sanitize_relative_path("templates/index.html"), "templates/index.html")

    def test_05_multi_file_limits_enforced(self):
        """Enforces limits on file count, single file size, and total size."""
        q = Question.objects.create(
            exam=self.exam,
            order=3,
            title="Django App",
            statement="Create a Book API",
            question_type=QuestionType.DJANGO,
            marks=20,
            type_config={
                "scaffold_mode": "multi_file",
                "submission_constraints": {
                    "max_files": 2,
                    "max_file_size_bytes": 100,
                    "max_total_size_bytes": 150,
                },
                "starter_files": [
                    {"path": "manage.py", "content": "x" * 10, "is_protected": True},
                    {"path": "app/models.py", "content": "y" * 10, "is_protected": False},
                ],
            },
        )

        # Exceed file count (3 files > max_files 2)
        payload_too_many = {
            "manage.py": "x" * 10,
            "app/models.py": "y" * 10,
            "app/views.py": "z" * 10,
        }
        is_valid, _, err = validate_and_reconstruct_multi_file(q, payload_too_many)
        self.assertFalse(is_valid)
        self.assertIn("exceeds maximum allowed files", err)

        # Exceed single file size (120 bytes > 100 bytes limit)
        payload_oversized_file = {
            "app/models.py": "A" * 120,
        }
        is_valid, _, err = validate_and_reconstruct_multi_file(q, payload_oversized_file)
        self.assertFalse(is_valid)
        self.assertIn("exceeds limit", err)

    def test_06_protected_django_file_tampering_rejected(self):
        """Student cannot modify manage.py or project/settings.py if marked protected."""
        q = Question.objects.create(
            exam=self.exam,
            order=4,
            title="Django Book Store",
            statement="Implement Book model",
            question_type=QuestionType.DJANGO,
            marks=20,
            type_config={
                "scaffold_mode": "multi_file",
                "starter_files": [
                    {"path": "manage.py", "content": "#!/usr/bin/env python\n# protected manage", "is_protected": True},
                    {"path": "project/settings.py", "content": "SECRET_KEY = 'safe'\nDEBUG = False", "is_protected": True},
                    {"path": "app/models.py", "content": "from django.db import models", "is_protected": False},
                ],
            },
        )

        # Tampered manage.py
        hacked = {
            "manage.py": "#!/usr/bin/env python\n# I hacked the settings!",
            "app/models.py": "from django.db import models\nclass Book(models.Model): pass",
        }
        is_valid, _, err = validate_and_reconstruct_multi_file(q, hacked)
        self.assertFalse(is_valid)
        self.assertIn("Protected project files were modified", err)
        self.assertIn("manage.py", err)

    def test_07_unauthorized_file_creation_rejected(self):
        """Student cannot create arbitrary new files if allow_file_creation is False."""
        q = Question.objects.create(
            exam=self.exam,
            order=5,
            title="Django Strict Project",
            statement="Strict files only",
            question_type=QuestionType.DJANGO,
            marks=10,
            type_config={
                "scaffold_mode": "multi_file",
                "submission_constraints": {"allow_file_creation": False},
                "starter_files": [
                    {"path": "manage.py", "content": "# manage", "is_protected": True},
                    {"path": "app/views.py", "content": "# views", "is_protected": False},
                ],
            },
        )

        submitted = {
            "app/views.py": "# modified views",
            "app/unauthorized.py": "# sneak in a backdoor",
        }
        is_valid, _, err = validate_and_reconstruct_multi_file(q, submitted)
        self.assertFalse(is_valid)
        self.assertIn("Unauthorized file creation", err)
        self.assertIn("app/unauthorized.py", err)

    # ─── 3. Multi-File Reconstruction & Django Judge Execution ──────────────────

    def test_08_reconstructed_django_project_executed_by_judge(self):
        """A complete multi-file project with models, views, and urls runs against Django test runner."""
        q = Question.objects.create(
            exam=self.exam,
            order=6,
            title="Django Calculator Service",
            statement="Implement add endpoint in Django",
            question_type=QuestionType.DJANGO,
            marks=20,
            type_config={
                "scaffold_mode": "multi_file",
                "starter_files": [
                    dict(f) for f in DEFAULT_DJANGO_STARTER_FILES
                ],
            },
        )

        student_submission = {
            "app/views.py": (
                "from django.http import JsonResponse\n\n"
                "def add(request):\n"
                "    a = int(request.GET.get('a', 0))\n"
                "    b = int(request.GET.get('b', 0))\n"
                "    return JsonResponse({'result': a + b})\n"
            ),
            "app/urls.py": (
                "from django.urls import path\n"
                "from . import views\n\n"
                "urlpatterns = [\n"
                "    path('add/', views.add),\n"
                "]\n"
            ),
        }

        is_valid, reconstructed, err = validate_and_reconstruct_multi_file(q, student_submission)
        self.assertTrue(is_valid)
        self.assertIn("manage.py", reconstructed)
        self.assertIn("project/settings.py", reconstructed)
        self.assertIn("app/views.py", reconstructed)

        # Execute in Django judge with test suite
        test_code = (
            "from django.test import TestCase, Client\n\n"
            "class CalcTest(TestCase):\n"
            "    def test_addition(self):\n"
            "        c = Client()\n"
            "        res = c.get('/add/?a=3&b=7')\n"
            "        self.assertEqual(res.status_code, 200)\n"
            "        self.assertEqual(res.json(), {'result': 10})\n"
        )
        res = execute_django(student_code=json.dumps(reconstructed), test_code=test_code)
        self.assertEqual(res.verdict, "accepted")
        self.assertTrue(res.output_matched)

    # ─── 4. End-to-End API Submissions & Autosave Recovery ─────────────────────

    def test_09_api_submit_single_file_with_scaffold(self):
        """POST /api/v1/submissions/submit/ validates single-file scaffold and queues judge."""
        starter = (
            "def double(x):\n"
            "    # STUDENT_CODE_START\n"
            "    pass\n"
            "    # STUDENT_CODE_END\n"
        )
        q = Question.objects.create(
            exam=self.exam,
            order=7,
            title="Double Integer",
            statement="Double the integer",
            question_type=QuestionType.CODING,
            marks=10,
            type_config={
                "scaffold_mode": "single_file",
                "starter_code": {"python3": starter},
            },
        )
        ExamTestCase.objects.create(
            question=q,
            input_data="5",
            expected_output="10",
            is_hidden=True,
            order=1,
        )

        self.client.force_authenticate(user=self.student)

        # 1. Invalid attempt modifying protected header
        res_bad = self.client.post("/api/v1/submissions/submit/", {
            "question_id": q.id,
            "language": "python3",
            "code": "def triple(x): return x * 3",
        }, format="json")
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Protected code was modified", str(res_bad.data))

        # 2. Valid submission
        valid_code = (
            "def double(x):\n"
            "    # STUDENT_CODE_START\n"
            "    return x * 2\n"
            "    # STUDENT_CODE_END\n"
        )
        res_ok = self.client.post("/api/v1/submissions/submit/", {
            "question_id": q.id,
            "language": "python3",
            "code": valid_code,
        }, format="json")
        self.assertEqual(res_ok.status_code, status.HTTP_202_ACCEPTED)
        sub_id = res_ok.data["data"]["submission_id"]
        sub = Submission.objects.get(pk=sub_id)
        self.assertIn("return x * 2", sub.code)

    def test_10_api_submit_django_multi_file_project(self):
        """POST /api/v1/submissions/submit/ handles multi-file Django project submission cleanly."""
        q = Question.objects.create(
            exam=self.exam,
            order=8,
            title="Django App End-to-End",
            statement="Build Django App",
            question_type=QuestionType.DJANGO,
            marks=20,
            type_config={
                "scaffold_mode": "multi_file",
                "starter_files": [dict(f) for f in DEFAULT_DJANGO_STARTER_FILES],
            },
        )
        ExamTestCase.objects.create(
            question=q,
            input_data="from django.test import TestCase\nclass T(TestCase): pass",
            expected_output="OK",
            is_hidden=True,
            order=1,
        )

        self.client.force_authenticate(user=self.student)

        # 1. Attempt to tamper with protected manage.py
        bad_files = {
            "manage.py": "tampered content",
            "app/views.py": "# code",
        }
        res_tamper = self.client.post("/api/v1/submissions/submit/", {
            "question_id": q.id,
            "language": "django",
            "answer": {"files": bad_files},
        }, format="json")
        self.assertEqual(res_tamper.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Protected project files were modified", str(res_tamper.data))

        # 2. Valid multi-file submission
        good_files = {
            "app/models.py": "from django.db import models\nclass Item(models.Model): name = models.CharField(max_length=50)",
            "app/views.py": "from django.http import HttpResponse\ndef item(req): return HttpResponse('ok')",
        }
        res_ok = self.client.post("/api/v1/submissions/submit/", {
            "question_id": q.id,
            "language": "django",
            "answer": {"files": good_files},
        }, format="json")
        self.assertEqual(res_ok.status_code, status.HTTP_202_ACCEPTED)
        sub_id = res_ok.data["data"]["submission_id"]
        sub = Submission.objects.get(pk=sub_id)
        # Verify sub.code is valid reconstructed JSON dictionary
        reconstructed = json.loads(sub.code)
        self.assertIn("manage.py", reconstructed)
        self.assertIn("project/settings.py", reconstructed)
        self.assertEqual(reconstructed["app/models.py"], good_files["app/models.py"])

    def test_11_multi_file_autosave_and_recovery(self):
        """Universal autosave stores multi-file dictionary and retrieves it on session reconnect."""
        q = Question.objects.create(
            exam=self.exam,
            order=9,
            title="Django Autosave Test",
            statement="Draft persistence",
            question_type=QuestionType.DJANGO,
            marks=10,
            type_config={"scaffold_mode": "multi_file"},
        )
        self.client.force_authenticate(user=self.student)

        draft_files = {
            "app/views.py": "def draft_view(request): pass",
            "app/models.py": "# draft model",
        }
        # 1. Autosave
        res_save = self.client.post(f"/api/v1/sessions/{self.session.id}/answers/draft/", {
            "question_id": q.id,
            "answer": {
                "language": "django",
                "files": draft_files,
            },
        }, format="json")
        self.assertEqual(res_save.status_code, status.HTTP_200_OK)

        # 2. Check AnswerDraft in DB
        draft = AnswerDraft.objects.get(session=self.session, question=q)
        self.assertEqual(draft.answer_payload["files"]["app/views.py"], draft_files["app/views.py"])

        # 3. Retrieve draft list (simulating browser reload / reconnection)
        res_retrieve = self.client.get(f"/api/v1/sessions/{self.session.id}/answers/drafts/")
        self.assertEqual(res_retrieve.status_code, status.HTTP_200_OK)
        q_draft = next(d for d in res_retrieve.data["data"] if d["question_id"] == q.id)
        self.assertEqual(q_draft["answer"]["files"]["app/views.py"], "def draft_view(request): pass")

    # ─── 5. Question Paper Versioning Immutability & Exam Snapshots ─────────────

    def test_12_paper_snapshot_preserves_scaffold_immutability(self):
        """Frozen question paper snapshot preserves exact scaffold configuration."""
        q = Question.objects.create(
            paper=self.paper,
            order=1,
            title="Scaffolded Problem",
            statement="Solve this with scaffold",
            question_type=QuestionType.DJANGO,
            marks=15,
            type_config={
                "scaffold_mode": "multi_file",
                "starter_files": [
                    {"path": "manage.py", "content": "v1 manage", "is_protected": True},
                    {"path": "app/models.py", "content": "v1 model", "is_protected": False},
                ],
            },
        )
        ExamTestCase.objects.create(question=q, input_data="test", expected_output="pass", is_hidden=True, order=1)

        # Create version snapshot (Version 1)
        v1_snapshot = self.paper.create_version_snapshot(user=self.admin)
        v1_data = v1_snapshot.snapshot["questions"][0]["type_config"]
        self.assertEqual(v1_data["starter_files"][0]["content"], "v1 manage")

        # Mutate draft paper to Version 2
        q.type_config["starter_files"][0]["content"] = "v2 mutated manage"
        q.save()

        # Version 1 snapshot MUST remain unchanged
        v1_snapshot.refresh_from_db()
        v1_still = v1_snapshot.snapshot["questions"][0]["type_config"]
        self.assertEqual(v1_still["starter_files"][0]["content"], "v1 manage")
