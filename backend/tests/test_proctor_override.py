import json
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from accounts.models import UserRole
from exams.models import Exam, ExamEnrollment
from sessions.models import ExamSession
from django.utils import timezone
from security.models import SecurityEvent, SecurityEventType, SecurityEventSeverity

User = get_user_model()


class ProctorOverrideTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Admin user
        self.admin_user = User.objects.create_user(
            email="head_proctor@institution.edu",
            password="SecureProctorPassword123!",
            full_name="Head Proctor",
            role=UserRole.ADMIN,
        )

        # Invigilator/Proctor user
        self.proctor_user = User.objects.create_user(
            email="floor_proctor@institution.edu",
            password="ProctorPassword456!",
            full_name="Floor Invigilator",
            role=UserRole.PROCTOR,
        )

        # Student user
        self.student_user = User.objects.create_user(
            email="candidate@college.edu",
            password="CandidatePass123!",
            full_name="Exam Candidate",
            role=UserRole.STUDENT,
        )

        # Another student attempting unauthorized override
        self.imposter_student = User.objects.create_user(
            email="imposter@college.edu",
            password="ImposterPass123!",
            full_name="Imposter Student",
            role=UserRole.STUDENT,
        )

        # Create Exam and Session for student
        now = timezone.now()
        self.exam = Exam.objects.create(
            title="Final CS Exam",
            created_by=self.admin_user,
            scheduled_start=now - timezone.timedelta(hours=1),
            scheduled_end=now + timezone.timedelta(hours=2),
            duration_seconds=3600,
        )
        self.enrollment = ExamEnrollment.objects.create(
            exam=self.exam,
            student=self.student_user,
            status=ExamEnrollment.Status.ENROLLED,
        )
        self.session = ExamSession.objects.create(
            enrollment=self.enrollment,
            status=ExamSession.Status.ACTIVE,
            started_at=now,
            expires_at=now + timezone.timedelta(seconds=3600),
        )

    def test_raw_password_submission_rejected(self):
        """PROC-01: Primary password submission from student machine is strictly rejected."""
        self.client.force_authenticate(user=self.student_user)
        response = self.client.post("/api/v1/security/proctor-override/", {
            "proctor_email": self.proctor_user.email,
            "proctor_password": "ProctorPassword456!",
        })
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data["success"])
        self.assertIn("prohibited", response.data["errors"]["detail"].lower())

    def test_missing_token_rejected(self):
        self.client.force_authenticate(user=self.student_user)
        response = self.client.post("/api/v1/security/proctor-override/", {})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.data["success"])

    def test_student_cannot_generate_override_token(self):
        """Student or unprivileged user cannot issue override tokens."""
        self.client.force_authenticate(user=self.imposter_student)
        response = self.client.post("/api/v1/security/proctor-override/token/", {
            "session_id": self.session.pk,
            "reason": "Unauthorized token request",
        })
        self.assertEqual(response.status_code, 403)

    def test_proctor_token_generation_and_redemption(self):
        """Proctor generates single-use token on proctor session; student redeems it to unlock."""
        # 1. Proctor generates token
        self.client.force_authenticate(user=self.proctor_user)
        gen_resp = self.client.post("/api/v1/security/proctor-override/token/", {
            "session_id": self.session.pk,
            "reason": "Candidate verified medical withdrawal",
        })
        self.assertEqual(gen_resp.status_code, 201)
        self.assertTrue(gen_resp.data["success"])
        token = gen_resp.data["data"]["token"]
        self.assertTrue(token.startswith("OVR-"))

        # 2. Student redeems token on locked machine
        self.client.force_authenticate(user=self.student_user)
        redeem_resp = self.client.post("/api/v1/security/proctor-override/", {
            "override_token": token,
            "session_id": self.session.pk,
        })
        self.assertEqual(redeem_resp.status_code, 200)
        self.assertTrue(redeem_resp.data["success"])
        self.assertTrue(redeem_resp.data["data"]["authorized"])
        self.assertEqual(redeem_resp.data["data"]["proctor_email"], self.proctor_user.email)

        # 3. Verify SecurityEvent logged
        event = SecurityEvent.objects.filter(
            session=self.session,
            event_type=SecurityEventType.PROCTOR_OVERRIDE,
        ).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.severity, SecurityEventSeverity.HIGH)
        self.assertEqual(event.payload.get("proctor_email"), self.proctor_user.email)
        self.assertEqual(event.payload.get("reason"), "Candidate verified medical withdrawal")

        # 4. Replay defense: second redemption fails
        replay_resp = self.client.post("/api/v1/security/proctor-override/", {
            "override_token": token,
            "session_id": self.session.pk,
        })
        self.assertEqual(replay_resp.status_code, 403)
        self.assertFalse(replay_resp.data["success"])

    def test_token_cannot_unlock_different_session(self):
        """Token issued for Session 1 cannot unlock Session 2."""
        # Create second session
        from exams.models import ExamEnrollment
        other_enrollment = ExamEnrollment.objects.create(exam=self.exam, student=self.imposter_student)
        other_session = ExamSession.objects.create(
            enrollment=other_enrollment,
            status=ExamSession.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(seconds=3600),
        )

        # Proctor generates token for Session 1
        self.client.force_authenticate(user=self.proctor_user)
        gen_resp = self.client.post("/api/v1/security/proctor-override/token/", {
            "session_id": self.session.pk,
            "reason": "Session 1 unlock",
        })
        token = gen_resp.data["data"]["token"]

        # Imposter student tries to use it on Session 2
        self.client.force_authenticate(user=self.imposter_student)
        mismatch_resp = self.client.post("/api/v1/security/proctor-override/", {
            "override_token": token,
            "session_id": other_session.pk,
        })
        self.assertEqual(mismatch_resp.status_code, 403)
        self.assertIn("different", mismatch_resp.data["errors"]["detail"].lower())

    def test_proctor_direct_remote_authorization(self):
        """Proctor can directly authorize unlock from proctor dashboard without student token."""
        # 1. Proctor authorizes remotely
        self.client.force_authenticate(user=self.admin_user)
        dir_resp = self.client.post("/api/v1/security/proctor-override/authorize-session/", {
            "session_id": self.session.pk,
            "reason": "Head proctor emergency lab evacuation",
        })
        self.assertEqual(dir_resp.status_code, 200)
        self.assertTrue(dir_resp.data["data"]["authorized"])

        # 2. Student poll/unlock checks direct unlock
        self.client.force_authenticate(user=self.student_user)
        check_resp = self.client.post("/api/v1/security/proctor-override/", {})
        self.assertEqual(check_resp.status_code, 200)
        self.assertTrue(check_resp.data["data"]["authorized"])
        self.assertEqual(check_resp.data["data"]["proctor_email"], self.admin_user.email)
