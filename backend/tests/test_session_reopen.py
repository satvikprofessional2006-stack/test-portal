"""
Unit tests for Admin Exam Session Re-Opening and Student Resumption.
"""

import datetime
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from accounts.models import User, UserRole
from exams.models import Exam, Question, TestCase as TC, ExamEnrollment, Language
from sessions.models import ExamSession, CodeDraft
from security.models import SecurityEvent


def make_admin(email="admin_reopen@test.com"):
    return User.objects.create_superuser(
        email=email, password="Admin@1234", full_name="Proctor Admin"
    )


def make_student(email="student_reopen@test.com"):
    return User.objects.create_user(
        email=email, password="Student@1234",
        full_name="Candidate Student", role=UserRole.STUDENT,
    )


def make_active_exam(admin):
    return Exam.objects.create(
        title="Midterm Assessment",
        scheduled_start=timezone.now() - datetime.timedelta(minutes=10),
        scheduled_end=timezone.now() + datetime.timedelta(hours=2),
        duration_seconds=7200,
        allowed_languages=[Language.PYTHON3],
        created_by=admin,
        is_published=True,
    )


class SessionReopenTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = make_admin()
        self.student = make_student()
        self.other_student = User.objects.create_user(
            email="other_student@test.com", password="Password123!",
            full_name="Other Student", role=UserRole.STUDENT,
        )
        self.exam = make_active_exam(self.admin)

        self.q1 = Question.objects.create(
            exam=self.exam, order=1, title="Two Sum",
            statement="Find indices", marks=10,
            time_limit_ms=1000, memory_limit_mb=64,
        )
        self.q2 = Question.objects.create(
            exam=self.exam, order=2, title="Palindrome",
            statement="Check palindrome", marks=15,
            time_limit_ms=1000, memory_limit_mb=64,
        )

        self.enrollment = ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student,
            status=ExamEnrollment.Status.ENROLLED,
        )

    def test_student_cannot_reopen_session(self):
        """Non-admin users cannot call the reopen endpoint."""
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.SUBMITTED,
            expires_at=timezone.now() + datetime.timedelta(minutes=30),
            completed_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.student)
        res = self.client.post(f"/api/v1/sessions/{session.pk}/reopen/", {"extra_minutes": 15})
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_reopen_submitted_session_preserves_drafts_and_question_order(self):
        """
        Full lifecycle:
        1. Student enters exam and saves drafts for Q1 and Q2.
        2. Heartbeat sets current_question_order = 2.
        3. Student accidentally submits exam (voluntarily or technical glitch).
        4. Student cannot enter because exam is completed.
        5. Admin reopens session granting extra time.
        6. Student re-enters and resumes on Q2 with preserved drafts intact.
        """
        # 1. Student enters exam
        self.client.force_authenticate(user=self.student)
        enter_res = self.client.post(f"/api/v1/sessions/enter/{self.exam.pk}/")
        self.assertIn(enter_res.status_code, [status.HTTP_200_OK, status.HTTP_201_CREATED])
        session_id = enter_res.data["data"]["id"]

        # 2. Student saves code drafts on Q1 and Q2
        self.client.post("/api/v1/sessions/autosave/", {
            "question_id": self.q1.pk,
            "language": "python3",
            "code": "def two_sum(): return [0, 1]",
            "is_primary_language": True,
        })
        self.client.post("/api/v1/sessions/autosave/", {
            "question_id": self.q2.pk,
            "language": "python3",
            "code": "def is_palindrome(s): return s == s[::-1]",
            "is_primary_language": True,
        })

        # Heartbeat sets current_question_order to 2
        hb_res = self.client.post("/api/v1/sessions/heartbeat/", {
            "current_question_order": 2,
        })
        self.assertEqual(hb_res.status_code, status.HTTP_200_OK)

        # 3. Student submits exam
        comp_res = self.client.post("/api/v1/sessions/complete/")
        self.assertEqual(comp_res.status_code, status.HTTP_200_OK)

        session = ExamSession.objects.get(pk=session_id)
        self.assertEqual(session.status, ExamSession.Status.COMPLETED)
        self.assertIsNotNone(session.completed_at)

        # 4. Student tries to re-enter -> Forbidden (already submitted)
        reenter_fail = self.client.post(f"/api/v1/sessions/enter/{self.exam.pk}/")
        self.assertEqual(reenter_fail.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("already been submitted", reenter_fail.data["errors"]["detail"])

        # 5. Admin inspects sessions list and reopens
        self.client.force_authenticate(user=self.admin)

        # Verify query with ?status=submitted
        list_res = self.client.get("/api/v1/sessions/active/?status=submitted")
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_res.data["data"]), 1)
        self.assertEqual(list_res.data["data"][0]["session_id"], session_id)
        self.assertEqual(list_res.data["data"][0]["drafts_count"], 2)
        self.assertEqual(list_res.data["data"][0]["current_question_order"], 2)
        self.assertEqual(list_res.data["counts"]["submitted"], 1)

        # Admin calls reopen endpoint
        reopen_res = self.client.post(f"/api/v1/sessions/{session_id}/reopen/", {
            "extra_minutes": 25,
            "reason": "Student reported accidental submit click",
            "reset_violations": True,
        })
        self.assertEqual(reopen_res.status_code, status.HTTP_200_OK)
        self.assertTrue(reopen_res.data["success"])

        # Verify backend session and enrollment states
        session.refresh_from_db()
        self.assertEqual(session.status, ExamSession.Status.ACTIVE)
        self.assertIsNone(session.completed_at)
        self.assertFalse(session.is_flagged)
        self.assertGreater(session.seconds_remaining, 1200)  # at least 20+ minutes

        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, ExamEnrollment.Status.STARTED)
        self.assertIsNone(self.enrollment.completed_at)

        # Verify SecurityEvent was logged
        event = SecurityEvent.objects.filter(session=session, event_type="session_reopened").first()
        self.assertIsNotNone(event)
        self.assertEqual(event.payload["admin_email"], self.admin.email)
        self.assertEqual(event.payload["extra_minutes"], 25)

        # 6. Student re-enters the exam
        self.client.force_authenticate(user=self.student)
        resume_res = self.client.post(f"/api/v1/sessions/enter/{self.exam.pk}/")
        self.assertEqual(resume_res.status_code, status.HTTP_200_OK)
        self.assertTrue(resume_res.data.get("resumed"))
        self.assertEqual(resume_res.data["data"]["current_question_order"], 2)

        # Check preserved drafts for Q1 and Q2
        q1_drafts = self.client.get(f"/api/v1/sessions/drafts/{self.q1.pk}/")
        self.assertEqual(q1_drafts.status_code, status.HTTP_200_OK)
        self.assertEqual(q1_drafts.data["data"][0]["code"], "def two_sum(): return [0, 1]")

        q2_drafts = self.client.get(f"/api/v1/sessions/drafts/{self.q2.pk}/")
        self.assertEqual(q2_drafts.status_code, status.HTTP_200_OK)
        self.assertEqual(q2_drafts.data["data"][0]["code"], "def is_palindrome(s): return s == s[::-1]")

    def test_reopen_flagged_terminated_session_clears_flag_and_violations(self):
        """
        When a session was terminated/flagged due to security violations or glitches,
        admin reopen clears is_flagged, resets violation count, and permits continuation.
        """
        session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.TERMINATED,
            is_flagged=True,
            flag_reason="Exceeded maximum allowed window switch violations",
            violation_count=5,
            started_at=timezone.now() - datetime.timedelta(minutes=30),
            expires_at=timezone.now() - datetime.timedelta(minutes=5),  # expired
            completed_at=timezone.now() - datetime.timedelta(minutes=5),
        )

        # Admin reopens with 15 extra minutes
        self.client.force_authenticate(user=self.admin)
        res = self.client.post(f"/api/v1/sessions/{session.pk}/reopen/", {
            "extra_minutes": 15,
            "reason": "Proctor excused hardware glitch causing false positive switches",
            "reset_violations": True,
        })
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        session.refresh_from_db()
        self.assertEqual(session.status, ExamSession.Status.ACTIVE)
        self.assertFalse(session.is_flagged)
        self.assertEqual(session.flag_reason, "")
        self.assertEqual(session.violation_count, 0)
        self.assertGreater(session.seconds_remaining, 600)

        # Student enters successfully
        self.client.force_authenticate(user=self.student)
        entry_res = self.client.post(f"/api/v1/sessions/enter/{self.exam.pk}/")
        self.assertEqual(entry_res.status_code, status.HTTP_200_OK)
        self.assertEqual(entry_res.data["data"]["status"], "active")
        self.assertFalse(entry_res.data["data"]["is_flagged"])
