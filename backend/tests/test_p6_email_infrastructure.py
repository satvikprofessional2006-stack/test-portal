"""
Tests for Phase P6 Stage 1: Email Infrastructure & Templating Foundation.

Verifies:
1. Email configuration resolves cleanly from settings/defaults.
2. Plain-text email templates render with variable substitution.
3. HTML email templates render with responsive formatting.
4. Email service sends multipart (plain-text + HTML) messages via Django's backend.
5. Outbox captures recipient, subject, text body, and HTML alternative accurately.
6. Security checks: no plaintext passwords in payloads or templates; context sanitization.
7. Test runner preserves Django's locmem EmailBackend without external network calls.
8. Error handling: invalid emails or missing templates raise or fail cleanly per configuration.
"""

from django.test import TestCase, override_settings
from django.core import mail
from django.template.loader import render_to_string
from django.conf import settings
from accounts.email_service import (
    send_templated_email,
    send_account_invitation_email,
    send_password_reset_otp_email,
    _sanitize_log_context,
)


class EmailConfigurationTests(TestCase):
    def test_01_email_configuration_defaults(self):
        """Settings provide clean, secure defaults for all email parameters."""
        self.assertTrue(hasattr(settings, "EMAIL_BACKEND"))
        self.assertTrue(hasattr(settings, "EMAIL_HOST"))
        self.assertTrue(hasattr(settings, "EMAIL_PORT"))
        self.assertTrue(hasattr(settings, "DEFAULT_FROM_EMAIL"))
        self.assertTrue(hasattr(settings, "EMAIL_TIMEOUT"))
        self.assertTrue(bool(settings.DEFAULT_FROM_EMAIL))
        self.assertGreater(settings.EMAIL_TIMEOUT, 0)

    def test_02_test_runner_preserves_locmem_backend(self):
        """Django test suite operates entirely in-memory using locmem backend."""
        self.assertIn("locmem", settings.EMAIL_BACKEND.lower())
        mail.outbox = []
        mail.send_mail(
            "Test Subject",
            "Test Body",
            "noreply@university.edu",
            ["student@university.edu"],
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["student@university.edu"])


class EmailTemplateRenderingTests(TestCase):
    def test_03_account_invitation_templates_render(self):
        """Account invitation templates render with context and contain no plaintext passwords."""
        context = {
            "user_name": "Jane Candidate",
            "email": "jane.candidate@university.edu",
            "setup_url": "https://portal.university.edu/setup?token=secure_invitation_token_123",
            "institution_name": "State University Examination Board",
            "expires_hours": 48,
        }

        # 1. Plain text rendering
        txt_body = render_to_string("emails/account_invitation.txt", context)
        self.assertIn("Jane Candidate", txt_body)
        self.assertIn("https://portal.university.edu/setup?token=secure_invitation_token_123", txt_body)
        self.assertIn("DHRONA Exam Portal", txt_body)
        self.assertIn("24 hours", txt_body)
        self.assertNotIn("password:", txt_body.lower())
        self.assertIn("create your own permanent password", txt_body.lower())
        self.assertIn("no temporary password is required", txt_body.lower())

        # 2. HTML rendering
        html_body = render_to_string("emails/account_invitation.html", context)
        self.assertIn("Jane Candidate", html_body)
        self.assertIn("href=\"https://portal.university.edu/setup?token=secure_invitation_token_123\"", html_body)
        self.assertIn("DHRONA Exam Portal", html_body)
        self.assertNotIn("password:", html_body.lower())
        self.assertNotIn("no temporary passwords have been stored", html_body.lower())
        self.assertIn("create your own permanent password", html_body.lower())
        self.assertIn("no temporary password is required", html_body.lower())

    def test_04_password_reset_otp_templates_render(self):
        """Password recovery OTP templates render verification code and expiration cleanly."""
        context = {
            "user_name": "Alex Scholar",
            "email": "alex.scholar@university.edu",
            "otp": "849201",
            "expires_minutes": 10,
            "institution_name": "State University Examination Board",
        }

        # 1. Plain text rendering
        txt_body = render_to_string("emails/password_reset_otp.txt", context)
        self.assertIn("Alex Scholar", txt_body)
        self.assertIn("849201", txt_body)
        self.assertIn("alex.scholar@university.edu", txt_body)
        self.assertIn("10 minutes", txt_body)
        self.assertNotIn("hash", txt_body.lower())

        # 2. HTML rendering
        html_body = render_to_string("emails/password_reset_otp.html", context)
        self.assertIn("Alex Scholar", html_body)
        self.assertIn("849201", html_body)
        self.assertIn("alex.scholar@university.edu", html_body)
        self.assertIn("10 minutes", html_body)


class EmailServiceMultipartTests(TestCase):
    def setUp(self):
        mail.outbox = []

    def test_05_send_templated_email_creates_multipart_message(self):
        """Email service produces multipart message containing both text and HTML alternatives."""
        success = send_templated_email(
            to_email="student.test@university.edu",
            subject="Verification Notification",
            template_prefix="password_reset_otp",
            context={
                "user_name": "Test Student",
                "email": "student.test@university.edu",
                "otp": "123456",
                "expires_minutes": 10,
                "institution_name": "Test Academy",
            },
        )
        self.assertTrue(success)
        self.assertEqual(len(mail.outbox), 1)

        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["student.test@university.edu"])
        self.assertEqual(msg.subject, "Verification Notification")
        self.assertEqual(msg.from_email, settings.DEFAULT_FROM_EMAIL)
        # Check text body
        self.assertIn("123456", msg.body)
        self.assertIn("Test Student", msg.body)
        # Check HTML alternative
        self.assertEqual(len(msg.alternatives), 1)
        html_content, mime_type = msg.alternatives[0]
        self.assertEqual(mime_type, "text/html")
        self.assertIn("123456", html_content)
        self.assertIn("<html", html_content.lower())

    def test_06_send_account_invitation_email_helper(self):
        """Helper constructs complete invitation email with no plaintext password."""
        success = send_account_invitation_email(
            to_email="newstudent@university.edu",
            user_name="New Student",
            setup_url="https://portal.university.edu/setup?token=inv_998877",
            institution_name="Global University",
            expires_hours=24,
        )
        self.assertTrue(success)
        self.assertEqual(len(mail.outbox), 1)

        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["newstudent@university.edu"])
        self.assertIn("Account Setup Invitation", msg.subject)
        self.assertIn("https://portal.university.edu/setup?token=inv_998877", msg.body)
        self.assertNotIn("temporary_password", msg.body.lower())
        self.assertNotIn("password:", msg.body.lower())

    def test_07_send_password_reset_otp_email_helper(self):
        """Helper constructs complete OTP email with 6-digit code and expiration."""
        success = send_password_reset_otp_email(
            to_email="recovery@university.edu",
            user_name="Recovery User",
            otp="654321",
            expires_minutes=15,
            institution_name="Institutional Portal",
        )
        self.assertTrue(success)
        self.assertEqual(len(mail.outbox), 1)

        msg = mail.outbox[0]
        self.assertEqual(msg.to, ["recovery@university.edu"])
        self.assertIn("Verification Code", msg.subject)
        self.assertIn("654321", msg.body)
        self.assertIn("15 minutes", msg.body)

    def test_08_invalid_recipient_email_rejected(self):
        """Invalid recipient email fails validation cleanly."""
        # fail_silently=False raises ValidationError
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            send_templated_email(
                to_email="not-an-email",
                subject="Test",
                template_prefix="password_reset_otp",
                context={},
                fail_silently=False,
            )

        # fail_silently=True returns False without raising
        result = send_templated_email(
            to_email="not-an-email",
            subject="Test",
            template_prefix="password_reset_otp",
            context={},
            fail_silently=True,
        )
        self.assertFalse(result)

    def test_09_context_sanitization_masks_secrets(self):
        """Context dictionary logging masks sensitive values such as otp and password."""
        raw = {
            "user_name": "Test",
            "email": "test@test.edu",
            "otp": "123456",
            "temp_password": "SecretPassword1!",
            "token": "abc_token",
            "institution_name": "Academy",
        }
        sanitized = _sanitize_log_context(raw)
        self.assertEqual(sanitized["user_name"], "Test")
        self.assertEqual(sanitized["email"], "test@test.edu")
        self.assertEqual(sanitized["otp"], "[REDACTED]")
        self.assertEqual(sanitized["temp_password"], "[REDACTED]")
        self.assertEqual(sanitized["token"], "[REDACTED]")
        self.assertEqual(sanitized["institution_name"], "Academy")
