"""
Phase 13 Comprehensive Security Remediation Test Suite.
Verifies all 8 remediations:
- AUTH-01: Password reset token never in API response, delivered out-of-band via email
- JUDGE-01: Execution fails closed in production without Docker; host subprocess disabled
- AUTH-02: CORS configuration restricts origins and disables wildcard
- PROC-01: Proctor primary password transmission prohibited; token-based override enforced
- SESS-02: Strict server-authoritative deadline; in-flight transit grace; late marking; idempotency
- AAC-01: Cryptographic attestation required when lockdown client is enforced
- ACAD-02: Legacy blank-section assignment strictly isolated from sectioned cohorts
- ADM-01: Provisioned students forced to change password; audit log privacy preserved
"""

import time
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User, UserRole, AuthAuditLog
from academic.models import (
    Department, Program, Subject, FacultySubjectAssignment,
    StudentAcademicEnrollment,
)
from exams.models import (
    Exam, ExamAssignment, ExamEnrollment, Question, QuestionType,
)
from execution.sandbox import execute, judge
from security.models import SecurityEvent, SecurityEventType
from sessions.models import ExamSession, AnswerDraft
from submissions.models import Submission, SubmissionVerdict


class Phase13SecurityRemediationTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Create Department, Program, Subject
        self.dept = Department.objects.create(name="Computer Science", code="CSE", is_active=True)
        self.prog = Program.objects.create(
            name="B.Tech Computer Science", code="BTECH_CSE",
            department=self.dept, total_semesters=8, is_active=True,
            university_enrollment_program_code="101",
        )
        self.subject = Subject.objects.create(
            name="Operating Systems", code="CS301",
            department=self.dept, program=self.prog, semester=5, is_active=True,
        )

        # Users
        self.admin = User.objects.create_superuser(
            email="admin@univ.edu", password="AdminPassword123!",
            full_name="Chief Admin", role=UserRole.ADMIN, is_active=True,
        )
        self.faculty_a = User.objects.create_user(
            email="prof.a@univ.edu", password="FacultyPassword123!",
            full_name="Prof A", role=UserRole.FACULTY, is_active=True,
        )
        self.faculty_legacy = User.objects.create_user(
            email="prof.legacy@univ.edu", password="FacultyPassword123!",
            full_name="Prof Legacy", role=UserRole.FACULTY, is_active=True,
        )
        self.proctor = User.objects.create_user(
            email="proctor@univ.edu", password="ProctorPassword123!",
            full_name="Exam Proctor", role=UserRole.PROCTOR, is_active=True,
        )
        self.student = User.objects.create_user(
            email="student@univ.edu", password="StudentPassword123!",
            full_name="Alice Student", role=UserRole.STUDENT, is_active=True,
            enrollment_id="2501010001",
        )
        self.student_b = User.objects.create_user(
            email="student.b@univ.edu", password="StudentPassword123!",
            full_name="Bob Student", role=UserRole.STUDENT, is_active=True,
            enrollment_id="2501010002",
        )

        # Academic enrollments
        self.enroll_a = StudentAcademicEnrollment.objects.create(
            student=self.student, department=self.dept, program=self.prog,
            current_semester=5, section="A", academic_year="2026-27", is_active=True,
        )
        self.enroll_b = StudentAcademicEnrollment.objects.create(
            student=self.student_b, department=self.dept, program=self.prog,
            current_semester=5, section="B", academic_year="2026-27", is_active=True,
        )

        # Faculty assignments: Faculty A -> Section A; Faculty Legacy -> blank section
        self.asgn_a = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_a, department=self.dept, program=self.prog,
            subject=self.subject, semester=5, section="A", academic_year="2026-27", is_active=True,
        )
        self.asgn_legacy = FacultySubjectAssignment.objects.create(
            faculty=self.faculty_legacy, department=self.dept, program=self.prog,
            subject=self.subject, semester=5, section="", academic_year="2026-27", is_active=True,
        )

        # Exam with section-partitioned assignments
        now = timezone.now()
        self.exam = Exam.objects.create(
            title="OS Midterm Exam",
            subject=self.subject,
            created_by=self.admin,
            scheduled_start=now - timedelta(hours=1),
            scheduled_end=now + timedelta(hours=2),
            duration_seconds=3600,
            is_published=True,
        )
        self.exam_asgn_a = ExamAssignment.objects.create(
            exam=self.exam, department=self.dept, program=self.prog, semester=5, section="A",
        )
        self.exam_asgn_b = ExamAssignment.objects.create(
            exam=self.exam, department=self.dept, program=self.prog, semester=5, section="B",
        )

        # Exam question
        self.question = Question.objects.create(
            exam=self.exam,
            title="Process Scheduling",
            statement="What is Round Robin scheduling?",
            question_type=QuestionType.LONG_ANSWER,
            marks=10,
            order=1,
        )

        # Exam enrollments & sessions
        self.exam_enroll_student = ExamEnrollment.objects.create(
            exam=self.exam, student=self.student, status=ExamEnrollment.Status.ENROLLED,
        )
        self.session = ExamSession.objects.create(
            enrollment=self.exam_enroll_student,
            status=ExamSession.Status.ACTIVE,
            started_at=now,
            expires_at=now + timedelta(seconds=1800),
        )

    # ═══════════════════════════════════════════════════════════════════════════
    # 1. AUTH-01: PASSWORD RESET TOKEN SECURITY
    # ═══════════════════════════════════════════════════════════════════════════

    def test_auth01_password_reset_token_never_in_api_response(self):
        """Unauthenticated caller must NEVER receive reset_token in HTTP JSON response."""
        mail.outbox = []
        resp = self.client.post("/api/v1/auth/password-reset/request/", {
            "email": "student@univ.edu",
        })
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        # Token must NOT be reflected in JSON
        self.assertIsNone(resp.data.get("reset_token"))
        self.assertNotIn("reset_token", resp.data)

        # Token must be delivered out-of-band via email
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("student@univ.edu", mail.outbox[0].to)
        self.assertIn("token is:", mail.outbox[0].body)

    # ═══════════════════════════════════════════════════════════════════════════
    # 2. JUDGE-01: EXECUTION FAIL-CLOSED & SUBPROCESS PROHIBITION IN PRODUCTION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_judge01_subprocess_rejected_in_production(self):
        """Subprocess backend is strictly rejected when ENVIRONMENT=production."""
        with override_settings(ENVIRONMENT="production", EXECUTION_BACKEND="subprocess"):
            res = execute(language="python", code="print(1+1)", stdin="")
            self.assertEqual(res.verdict, "internal_error")
            self.assertIn("disabled in production", res.stderr.lower())

    def test_judge01_docker_unavailable_fails_closed_in_execute(self):
        """When Docker backend fails, system fails closed and does not fall back to host subprocess."""
        with override_settings(EXECUTION_BACKEND="docker"):
            with patch("execution.docker_sandbox.execute_in_docker", side_effect=RuntimeError("Docker socket down")):
                res = execute(language="python", code="print('hello')", stdin="")
                self.assertEqual(res.verdict, "internal_error")
                self.assertIn("unavailable", res.stderr.lower())
                self.assertIn("prohibited", res.stderr.lower())

    def test_judge01_docker_unavailable_fails_closed_in_judge(self):
        """Batch judge fails closed if Docker is down and does not execute on host."""
        with override_settings(EXECUTION_BACKEND="docker"):
            with patch("execution.docker_sandbox.execute_in_docker", side_effect=RuntimeError("Docker daemon failure")):
                results = judge(
                    language="python",
                    code="print('hello')",
                    test_cases=[{"id": 1, "input_data": "", "expected_output": "hello"}],
                )
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0]["verdict"], "internal_error")
                self.assertIn("Docker execution failed", results[0]["stderr"])

    # ═══════════════════════════════════════════════════════════════════════════
    # 3. AUTH-02: CORS RESTRICTIVE CONFIGURATION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_auth02_cors_wildcard_disabled(self):
        """Base/production settings must keep CORS_ALLOW_ALL_ORIGINS=False with explicit origins."""
        from config import settings as base_settings

        self.assertFalse(base_settings.CORS_ALLOW_ALL_ORIGINS)
        self.assertTrue(base_settings.CORS_ALLOW_CREDENTIALS)
        self.assertIn("http://localhost:3000", base_settings.CORS_ALLOWED_ORIGINS)

    # ═══════════════════════════════════════════════════════════════════════════
    # 4. PROC-01: PROCTOR OVERRIDE SECURITY & TOKEN AUTHORIZATION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_proc01_primary_password_rejected_from_student_machine(self):
        """Sending proctor primary password from student terminal is strictly prohibited."""
        self.client.force_authenticate(user=self.student)
        resp = self.client.post("/api/v1/security/proctor-override/", {
            "proctor_email": self.proctor.email,
            "proctor_password": "ProctorPassword123!",
            "session_id": self.session.pk,
        })
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("prohibited", resp.data["errors"]["detail"].lower())

    def test_proc01_token_generation_redemption_and_replay_defense(self):
        """Proctor generates short-lived token; student redeems; replay rejected."""
        # 1. Proctor issues token
        self.client.force_authenticate(user=self.proctor)
        gen_resp = self.client.post("/api/v1/security/proctor-override/token/", {
            "session_id": self.session.pk,
            "reason": "Student lab evacuation",
        })
        self.assertEqual(gen_resp.status_code, status.HTTP_201_CREATED)
        token = gen_resp.data["data"]["token"]
        self.assertTrue(token.startswith("OVR-"))

        # 2. Student redeems token to unlock
        self.client.force_authenticate(user=self.student)
        redeem_resp = self.client.post("/api/v1/security/proctor-override/", {
            "override_token": token,
            "session_id": self.session.pk,
        })
        self.assertEqual(redeem_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(redeem_resp.data["data"]["authorized"])
        self.assertEqual(redeem_resp.data["data"]["proctor_email"], self.proctor.email)

        # 3. Replay attack: token is burnt and cannot be used again
        replay_resp = self.client.post("/api/v1/security/proctor-override/", {
            "override_token": token,
            "session_id": self.session.pk,
        })
        self.assertEqual(replay_resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_proc01_token_cannot_unlock_different_session(self):
        """Token generated for session A cannot be redeemed for session B."""
        # Session B for student_b
        enroll_b = ExamEnrollment.objects.create(exam=self.exam, student=self.student_b)
        session_b = ExamSession.objects.create(
            enrollment=enroll_b, status=ExamSession.Status.ACTIVE,
            started_at=timezone.now(), expires_at=timezone.now() + timedelta(seconds=1800),
        )

        # Proctor generates token for session A
        self.client.force_authenticate(user=self.proctor)
        gen_resp = self.client.post("/api/v1/security/proctor-override/token/", {
            "session_id": self.session.pk,
        })
        token = gen_resp.data["data"]["token"]

        # Student B tries to unlock Session B with token for Session A
        self.client.force_authenticate(user=self.student_b)
        mismatch_resp = self.client.post("/api/v1/security/proctor-override/", {
            "override_token": token,
            "session_id": session_b.pk,
        })
        self.assertEqual(mismatch_resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("different", mismatch_resp.data["errors"]["detail"].lower())

    # ═══════════════════════════════════════════════════════════════════════════
    # 5. SESS-02: TIMER CONTRACT & DEADLINE ENFORCEMENT
    # ═══════════════════════════════════════════════════════════════════════════

    def test_sess02_just_before_deadline_accepted(self):
        """Submission arriving before deadline is accepted normally as on-time."""
        self.session.expires_at = timezone.now() + timedelta(seconds=60)
        self.session.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.student)
        resp = self.client.post(f"/api/v1/sessions/{self.session.pk}/answers/submit/", {
            "question_id": self.question.pk,
            "answer": {"text_answer": "Round Robin shares CPU time in quantum."},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        sub = Submission.objects.get(pk=resp.data["data"]["submission_id"])
        self.assertNotEqual(sub.status, "LATE")

    def test_sess02_just_after_deadline_within_inflight_transit_marked_late(self):
        """Submission arriving within 2s in-flight network transit is accepted and marked LATE."""
        # Expired 1 second ago (in flight packet)
        self.session.expires_at = timezone.now() - timedelta(seconds=1)
        self.session.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.student)
        resp = self.client.post(f"/api/v1/sessions/{self.session.pk}/answers/submit/", {
            "question_id": self.question.pk,
            "answer": {"text_answer": "In flight answer submitted right at deadline."},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        sub = Submission.objects.get(pk=resp.data["data"]["submission_id"])
        self.assertEqual(sub.status, "LATE")
        self.assertIn("in-flight", sub.feedback.lower())

    def test_sess02_delayed_request_rejected(self):
        """Submission arriving after deadline (> 2s) is strictly rejected."""
        # Expired 10 seconds ago
        self.session.expires_at = timezone.now() - timedelta(seconds=10)
        self.session.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.student)
        resp = self.client.post(f"/api/v1/sessions/{self.session.pk}/answers/submit/", {
            "question_id": self.question.pk,
            "answer": {"text_answer": "Too late."},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("expired", resp.data["errors"]["detail"].lower())

    def test_sess02_draft_autosave_zero_grace_after_deadline(self):
        """Saving drafts after deadline has passed has zero grace and is strictly rejected."""
        self.session.expires_at = timezone.now() - timedelta(seconds=1)
        self.session.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.student)
        resp = self.client.post(f"/api/v1/sessions/{self.session.pk}/answers/draft/", {
            "question_id": self.question.pk,
            "answer": {"text_answer": "Draft after deadline"},
        }, format="json")
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_sess02_repeated_request_idempotent_replay(self):
        """Repeated submission with same idempotency_key returns original submission even after deadline."""
        self.session.expires_at = timezone.now() + timedelta(seconds=10)
        self.session.save(update_fields=["expires_at"])

        self.client.force_authenticate(user=self.student)
        # First submission
        resp1 = self.client.post(f"/api/v1/sessions/{self.session.pk}/answers/submit/", {
            "question_id": self.question.pk,
            "answer": {"text_answer": "Original answer"},
            "idempotency_key": "unique-idem-key-1234",
        }, format="json")
        self.assertEqual(resp1.status_code, status.HTTP_200_OK)
        sub_id = resp1.data["data"]["submission_id"]

        # Expire session
        self.session.expires_at = timezone.now() - timedelta(seconds=30)
        self.session.save(update_fields=["expires_at"])

        # Replayed request
        resp2 = self.client.post(f"/api/v1/sessions/{self.session.pk}/answers/submit/", {
            "question_id": self.question.pk,
            "answer": {"text_answer": "Original answer"},
            "idempotency_key": "unique-idem-key-1234",
        }, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(resp2.data["data"]["submission_id"], sub_id)
        self.assertTrue(resp2.data["data"]["idempotent_replay"])

    # ═══════════════════════════════════════════════════════════════════════════
    # 6. AAC-01: SOFTWARE ATTESTATION HARDENING
    # ═══════════════════════════════════════════════════════════════════════════

    def test_aac01_plain_lockdown_status_rejected_in_strict_mode(self):
        """When lockdown client is required in strict mode, merely passing lockdown_status=active is rejected."""
        self.exam.require_lockdown_client = True
        self.exam.save(update_fields=["require_lockdown_client"])

        # Third student
        student_c = User.objects.create_user(
            email="student.c@univ.edu", password="Password123!",
            full_name="Charlie Student", role=UserRole.STUDENT,
            enrollment_id="2501010003",
        )
        StudentAcademicEnrollment.objects.create(
            student=student_c, department=self.dept, program=self.prog,
            current_semester=5, section="A", academic_year="2026-27", is_active=True,
        )
        ExamEnrollment.objects.create(exam=self.exam, student=student_c, status=ExamEnrollment.Status.ENROLLED)

        self.client.force_authenticate(user=student_c)
        with override_settings(STRICT_LOCKDOWN_ATTESTATION=True):
            resp = self.client.post(f"/api/v1/sessions/enter/{self.exam.pk}/", {
                "lockdown_status": "active",
            })
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
            self.assertIn("protected examination", resp.data["errors"]["detail"].lower())
            self.assertIn("exam client", resp.data["errors"]["detail"].lower())

    # ═══════════════════════════════════════════════════════════════════════════
    # 7. ACAD-02: BLANK-SECTION LEGACY ASSIGNMENT SCOPE ISOLATION
    # ═══════════════════════════════════════════════════════════════════════════

    def test_acad02_legacy_blank_section_cannot_access_sectioned_submissions(self):
        """A faculty member with blank section assignment cannot access Section A or Section B student results."""
        from grading.authorization import get_accessible_enrollments

        # Faculty Legacy has section=""
        accessible = get_accessible_enrollments(self.faculty_legacy, self.exam)
        # In a section-partitioned exam (Section A and B), legacy faculty gets NONE
        self.assertEqual(accessible.count(), 0)

        # Faculty A gets Section A only
        accessible_a = get_accessible_enrollments(self.faculty_a, self.exam)
        self.assertEqual(accessible_a.count(), 1)
        self.assertEqual(accessible_a.first().student, self.student)

    # ═══════════════════════════════════════════════════════════════════════════
    # 8. ADM-01: BULK PROVISIONING PASSWORD SECURITY & AUDIT PRIVACY
    # ═══════════════════════════════════════════════════════════════════════════

    def test_adm01_provisioned_student_forced_to_change_password(self):
        """Newly created student account has must_change_password=True, credential not logged."""
        from accounts.services import create_student_account

        user, temp_pwd, profile = create_student_account(
            admin_user=self.admin,
            full_name="David Student",
            email="david.student@univ.edu",
            enrollment_id="2501010099",
            department_id=self.dept.pk,
            program_id=self.prog.pk,
            semester=1,
            section="A",
            batch_year=2025,
            academic_year="2025-26",
        )
        self.assertTrue(user.must_change_password)

        # Verify password is NOT in audit log details
        audit_log = AuthAuditLog.objects.filter(email=user.email).first()
        if audit_log and audit_log.details:
            self.assertNotIn("password", audit_log.details)
            self.assertNotIn(temp_pwd, str(audit_log.details))
