"""RBAC tests for Faculty VS Code Authoring endpoints."""

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User


class VSCodeAuthorRBACTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.student = User.objects.create_user(
            email="student_vsc_rbac@test.com",
            password="Password123!",
            full_name="Student RBAC",
            role="student",
        )
        self.faculty = User.objects.create_user(
            email="faculty_vsc_rbac@test.com",
            password="Password123!",
            full_name="Faculty RBAC",
            role="faculty",
        )
        self.admin = User.objects.create_user(
            email="admin_vsc_rbac@test.com",
            password="Password123!",
            full_name="Admin RBAC",
            role="admin",
        )
        self.endpoints = [
            ("post", "vscode-author-start"),
            ("get", "vscode-author-status"),
            ("post", "vscode-author-sync"),
            ("post", "vscode-author-stop"),
            ("post", "vscode-author-test"),
        ]

    def test_unauthenticated_rejected_on_all_author_endpoints(self):
        for method, name in self.endpoints:
            url = reverse(name)
            res = getattr(self.client, method)(url, format="json")
            self.assertEqual(res.status_code, 401, f"Expected 401 for {name}, got {res.status_code}")

    def test_student_rejected_on_all_author_endpoints(self):
        self.client.force_authenticate(user=self.student)
        for method, name in self.endpoints:
            url = reverse(name)
            res = getattr(self.client, method)(url, format="json")
            self.assertEqual(res.status_code, 403, f"Expected 403 for student on {name}, got {res.status_code}")

    def test_faculty_passes_rbac_on_author_status(self):
        self.client.force_authenticate(user=self.faculty)
        res = self.client.get(reverse("vscode-author-status"))
        self.assertNotIn(res.status_code, (401, 403))

    def test_admin_passes_rbac_on_author_status(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(reverse("vscode-author-status"))
        self.assertNotIn(res.status_code, (401, 403))

    def test_missing_question_returns_404(self):
        self.client.force_authenticate(user=self.admin)
        for name in ("vscode-author-start", "vscode-author-sync", "vscode-author-test"):
            res = self.client.post(reverse(name), {"question_id": 999999}, format="json")
            self.assertEqual(res.status_code, 404, f"Expected 404 for {name}, got {res.status_code}")

    def test_cross_faculty_paper_ownership_enforced(self):
        from academic.models import Department, Subject, FacultySubjectAssignment
        from exams.models import QuestionPaper, Question

        dept = Department.objects.create(name="Computer Science", code="CSE_RBAC")
        subject = Subject.objects.create(name="Algorithms", code="CS301_RBAC", department=dept)
        other_faculty = User.objects.create_user(
            email="other_faculty_rbac@test.com",
            password="Password123!",
            full_name="Other Faculty",
            role="faculty",
        )
        co_faculty = User.objects.create_user(
            email="co_faculty_rbac@test.com",
            password="Password123!",
            full_name="Co Faculty",
            role="faculty",
        )
        FacultySubjectAssignment.objects.create(faculty=co_faculty, subject=subject, department=dept)

        paper = QuestionPaper.objects.create(
            title="RBAC Test Paper",
            subject=subject,
            department=dept,
            created_by=self.faculty,
        )
        question = Question.objects.create(
            paper=paper,
            question_type="coding",
            title="RBAC Q1",
            statement="Solve it",
            marks=10,
            order=1,
        )

        # Unassigned faculty -> 403 on start, sync, test
        self.client.force_authenticate(user=other_faculty)
        for name in ("vscode-author-start", "vscode-author-sync", "vscode-author-test"):
            res = self.client.post(reverse(name), {"question_id": question.pk}, format="json")
            self.assertEqual(res.status_code, 403, f"Expected 403 for unassigned faculty on {name}, got {res.status_code}")

        # Creator passes authorization on sync (returns 200 or non-403)
        self.client.force_authenticate(user=self.faculty)
        res = self.client.post(reverse("vscode-author-sync"), {"question_id": question.pk}, format="json")
        self.assertNotIn(res.status_code, (401, 403))

        # Assigned co-faculty passes authorization on sync
        self.client.force_authenticate(user=co_faculty)
        res = self.client.post(reverse("vscode-author-sync"), {"question_id": question.pk}, format="json")
        self.assertNotIn(res.status_code, (401, 403))

        # Admin passes authorization on sync
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(reverse("vscode-author-sync"), {"question_id": question.pk}, format="json")
        self.assertNotIn(res.status_code, (401, 403))

    def test_cross_faculty_session_isolation_on_status_and_stop(self):
        from unittest.mock import patch
        from django.core.cache import cache
        from execution.vscode_views import _make_faculty_token, VSCODE_STATUS_CACHE_KEY

        faculty_b = User.objects.create_user(
            email="faculty_b_iso@test.com",
            password="Password123!",
            full_name="Faculty B Iso",
            role="faculty",
        )
        question_id = 4242
        token_b = _make_faculty_token(faculty_b.pk, question_id)
        status_key_b = VSCODE_STATUS_CACHE_KEY.format(session_token=token_b)
        cache.set(status_key_b, "running", timeout=60)

        try:
            # Faculty A cannot inspect or stop Faculty B's running session
            self.client.force_authenticate(user=self.faculty)
            with patch("execution.vscode_views.stop_vscode_container") as mock_stop:
                res_status = self.client.get(reverse("vscode-author-status"), {"question_id": question_id})
                self.assertEqual(res_status.status_code, 200)
                self.assertNotEqual(res_status.data.get("status"), "running")

                res_stop = self.client.post(reverse("vscode-author-stop"), {"question_id": question_id}, format="json")
                self.assertEqual(res_stop.status_code, 200)
                # stop_vscode_container was called only for Faculty A's token, never Faculty B's
                for c in mock_stop.call_args_list:
                    self.assertNotEqual(c.args[0], token_b)

            # Faculty B's session is still running
            self.assertEqual(cache.get(status_key_b), "running")

            # Faculty B CAN inspect and stop their own session
            self.client.force_authenticate(user=faculty_b)
            res_b_status = self.client.get(reverse("vscode-author-status"), {"question_id": question_id})
            self.assertEqual(res_b_status.status_code, 200)
            self.assertEqual(res_b_status.data.get("status"), "running")

            with patch("execution.vscode_views.stop_vscode_container") as mock_stop_b:
                res_b_stop = self.client.post(reverse("vscode-author-stop"), {"question_id": question_id}, format="json")
                self.assertEqual(res_b_stop.status_code, 200)
                mock_stop_b.assert_called_once_with(token_b)
        finally:
            cache.delete(status_key_b)
