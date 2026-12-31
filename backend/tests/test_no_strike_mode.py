"""Regression tests for No-Strike Exam Mode (max_violations = 0)."""

from datetime import timedelta
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from exams.models import Exam, ExamEnrollment
from security.models import SecurityEvent
from sessions.models import ExamSession


class NoStrikeModeTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            email="admin_nostrike@test.com",
            password="Password123!",
            full_name="Admin NoStrike",
            role="admin",
        )
        self.student = User.objects.create_user(
            email="student_nostrike@test.com",
            password="Password123!",
            full_name="Student NoStrike",
            role="student",
        )
        now = timezone.now()
        self.exam_no_strike = Exam.objects.create(
            title="No-Strike Exam",
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(hours=1),
            duration_seconds=3600,
            max_violations=0,
            is_published=True,
            created_by=self.admin,
        )
        self.enrollment_ns = ExamEnrollment.objects.create(
            exam=self.exam_no_strike, student=self.student
        )
        self.session_ns = ExamSession.objects.create(
            enrollment=self.enrollment_ns,
            status="active",
            started_at=now,
            expires_at=now + timedelta(hours=1),
        )

    def test_no_strike_logs_events_without_auto_submit(self):
        self.client.force_authenticate(user=self.student)
        for _ in range(6):
            res = self.client.post(
                reverse("security-events-log"),
                {
                    "session_id": self.session_ns.id,
                    "event_type": "tab_switch",
                    "payload": {},
                },
                format="json",
            )
            self.assertEqual(res.status_code, 201)
            self.assertEqual(res.data["max_violations"], 0)
            self.assertFalse(res.data["max_violations_reached"])
            self.assertEqual(res.data["message"], "Event recorded.")

        self.session_ns.refresh_from_db()
        self.assertEqual(self.session_ns.status, "active")
        self.assertEqual(
            SecurityEvent.objects.filter(session=self.session_ns, event_type="tab_switch").count(),
            6,
        )

    def test_admin_active_sessions_reports_zero_max_violations(self):
        self.client.force_authenticate(user=self.admin)
        res = self.client.get(reverse("admin-active-sessions"))
        self.assertEqual(res.status_code, 200)
        sessions = res.data["data"]
        matched = [s for s in sessions if s["session_id"] == self.session_ns.id]
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["max_violations"], 0)

    def test_positive_strike_limit_records_and_reports_threshold(self):
        now = timezone.now()
        exam_pos = Exam.objects.create(
            title="Strike-Limit Exam",
            scheduled_start=now - timedelta(minutes=10),
            scheduled_end=now + timedelta(hours=1),
            duration_seconds=3600,
            max_violations=2,
            is_published=True,
            created_by=self.admin,
        )
        student2 = User.objects.create_user(
            email="student_strike@test.com",
            password="Password123!",
            full_name="Student Strike",
            role="student",
        )
        enrollment = ExamEnrollment.objects.create(exam=exam_pos, student=student2)
        session = ExamSession.objects.create(
            enrollment=enrollment,
            status="active",
            started_at=now,
            expires_at=now + timedelta(hours=1),
        )
        self.client.force_authenticate(user=student2)
        res1 = self.client.post(
            reverse("security-events-log"),
            {"event_type": "tab_switch", "payload": {}},
            format="json",
        )
        self.assertEqual(res1.status_code, 201)
        self.assertEqual(res1.data["violation_count"], 1)
        self.assertEqual(res1.data["max_violations"], 2)
        self.assertFalse(res1.data["max_violations_reached"])
        self.assertIn("Strike 1 of 2", res1.data["message"])
        session.refresh_from_db()
        self.assertEqual(session.status, "active")

        # Move first violation outside the 1.2s debounce window
        SecurityEvent.objects.filter(session=session).update(
            timestamp=timezone.now() - timedelta(seconds=2)
        )

        res2 = self.client.post(
            reverse("security-events-log"),
            {"event_type": "tab_switch", "payload": {}},
            format="json",
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.data["violation_count"], 2)
        self.assertEqual(res2.data["max_violations"], 2)
        self.assertTrue(res2.data["max_violations_reached"])
        self.assertEqual(res2.data["action"], "auto_submitted")

        session.refresh_from_db()
        self.assertNotEqual(session.status, "active")
        self.assertTrue(session.is_flagged)
        self.assertEqual(
            SecurityEvent.objects.filter(session=session, event_type="tab_switch").count(),
            2,
        )
        self.assertEqual(
            SecurityEvent.objects.filter(session=session, event_type="max_violations_reached").count(),
            1,
        )
