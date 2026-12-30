"""
Custom User model.

Replaces Django's default User with role-aware accounts.
All authentication decisions go through this model.
"""

import logging
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

logger = logging.getLogger(__name__)


class UserRole(models.TextChoices):
    STUDENT = "student", "Student"
    FACULTY = "faculty", "Faculty"
    ADMIN = "admin", "Administrator"
    PROCTOR = "proctor", "Proctor"


class UserManager(BaseUserManager):
    """Manager that supports email-based authentication."""

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email address is required")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        logger.info("Created user %s with role %s", email, extra_fields.get("role", UserRole.STUDENT))
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("role", UserRole.ADMIN)
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("role") != UserRole.ADMIN:
            raise ValueError("Superuser must have role=admin")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    Central user model for the exam platform.

    Using email as the primary login identifier instead of username
    to match institutional email conventions.
    """

    email = models.EmailField(unique=True, db_index=True)
    full_name = models.CharField(max_length=255)
    roll_number = models.CharField(
        max_length=50,
        blank=True,
        db_index=True,
        help_text="Institutional roll/registration number for students",
    )
    institution = models.CharField(max_length=255, blank=True)
    department = models.CharField(max_length=255, blank=True)
    batch_year = models.PositiveSmallIntegerField(null=True, blank=True)
    role = models.CharField(max_length=20, choices=UserRole.choices, default=UserRole.STUDENT)

    # Canonical Institutional Identifiers
    internal_id = models.CharField(
        max_length=50,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text="Institutional internal system identifier (e.g. FAC-2026-AB12CD, STU-2026-EF34GH)",
    )
    enrollment_id = models.CharField(
        max_length=50,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text="Official college/university enrollment ID (e.g. 2502140110)",
    )

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)  # Django admin access
    must_change_password = models.BooleanField(
        default=False,
        help_text="Forces user to change password before proceeding into normal application",
    )

    date_joined = models.DateTimeField(default=timezone.now)
    last_login = models.DateTimeField(null=True, blank=True)

    # Password reset token fields (avoids a separate model for MVP)
    password_reset_token = models.CharField(max_length=64, blank=True, db_index=True)
    password_reset_expires = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "accounts_user"
        verbose_name = "User"
        verbose_name_plural = "Users"
        indexes = [
            models.Index(fields=["role", "institution"]),
            models.Index(fields=["roll_number", "institution"]),
            models.Index(fields=["internal_id"]),
            models.Index(fields=["enrollment_id"]),
        ]

    def __str__(self):
        return f"{self.full_name} <{self.email}>"

    @property
    def is_admin(self):
        return self.role == UserRole.ADMIN

    @property
    def is_faculty(self):
        return self.role == UserRole.FACULTY

    @property
    def is_student(self):
        return self.role == UserRole.STUDENT

    @property
    def is_proctor(self):
        return self.role == UserRole.PROCTOR

    def clean_fields(self, exclude=None):
        super().clean_fields(exclude=exclude)
        self.email = self.email.lower().strip()


class AuthAuditEventType(models.TextChoices):
    LOGIN_SUCCESS = "login_success", "Successful Login"
    LOGIN_FAILED = "login_failed", "Failed Login Attempt"
    LOGOUT = "logout", "Logout"
    PASSWORD_CHANGED = "password_changed", "Password Changed"
    PASSWORD_RESET_REQUESTED = "password_reset_requested", "Password Reset Requested"
    PASSWORD_RESET_COMPLETED = "password_reset_completed", "Password Reset Completed"
    ACCOUNT_ACTIVATED = "account_activated", "Account Activated"
    ACCOUNT_DEACTIVATED = "account_deactivated", "Account Deactivated"
    FORCED_PASSWORD_RESET = "forced_password_reset", "Forced Password Reset by Admin"
    TEMP_CREDENTIAL_ISSUED = "temp_credential_issued", "Temporary Credential Issued"
    FACULTY_CREATED = "faculty_created", "Faculty Account Created"
    STUDENT_CREATED = "student_created", "Student Account Created"
    STUDENT_BULK_IMPORTED = "student_bulk_imported", "Student Bulk CSV Imported"
    UNAUTHORIZED_ACCESS = "unauthorized_access", "Unauthorized Access Blocked"
    ACADEMIC_MAPPING_PARSED = "academic_mapping_parsed", "Academic Mapping Parsed"
    ACADEMIC_MAPPING_CREATED = "academic_mapping_created", "Academic Mapping Created"
    ACADEMIC_MAPPING_PENDING = "academic_mapping_pending", "Academic Mapping Pending"
    ACADEMIC_MAPPING_RESOLVED = "academic_mapping_resolved", "Academic Mapping Resolved"
    ACADEMIC_MAPPING_CONFLICT = "academic_mapping_conflict", "Academic Mapping Conflict"
    ACADEMIC_MAPPING_INVALID = "academic_mapping_invalid", "Academic Mapping Invalid"
    ACADEMIC_RECONCILIATION = "academic_reconciliation", "Academic Mapping Reconciled"
    OTP_REQUESTED = "otp_requested", "Password Reset OTP Requested"
    OTP_VERIFICATION_SUCCESS = "otp_verification_success", "Password Reset OTP Verified Successfully"
    OTP_VERIFICATION_FAILED = "otp_verification_failed", "Password Reset OTP Verification Failed"
    OTP_EXPIRED = "otp_expired", "Password Reset OTP Expired"
    STUDENT_UPDATED = "student_updated", "Student Account Updated"
    ACCOUNT_SETUP_EMAIL_SENT = "account_setup_email_sent", "Account Setup Email Sent"
    PASSWORD_RESET_EMAIL_SENT = "password_reset_email_sent", "Password Reset Email Sent"
    BULK_SETUP_EMAIL_SENT = "bulk_setup_email_sent", "Bulk Account Setup Emails Sent"
    BULK_PASSWORD_RESET_EMAIL_SENT = "bulk_password_reset_email_sent", "Bulk Password Reset Emails Sent"
    ACCOUNT_SETUP_COMPLETED = "account_setup_completed", "Account Setup Completed"


class AuthAuditLog(models.Model):
    """
    Immutable audit trail of authentication, account provisioning, and credential lifecycle events.
    """
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="auth_audit_logs",
    )
    email = models.CharField(max_length=255, db_index=True)
    event_type = models.CharField(max_length=50, choices=AuthAuditEventType.choices, db_index=True)
    success = models.BooleanField(default=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    details = models.JSONField(default=dict, blank=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "accounts_auth_audit_log"
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["email", "event_type"]),
            models.Index(fields=["timestamp", "event_type"]),
        ]

    def __str__(self):
        status_str = "OK" if self.success else "FAILED"
        return f"[{self.timestamp.strftime('%Y-%m-%d %H:%M:%S')}] {self.event_type} - {self.email} ({status_str})"

    @classmethod
    def log(cls, event_type, email, user=None, success=True, ip_address=None, user_agent="", details=None):
        if details is None:
            details = {}
        # Ensure passwords or secrets are never logged
        sanitized_details = {
            k: v for k, v in details.items()
            if "password" not in k.lower()
            and "token" not in k.lower()
            and "secret" not in k.lower()
            and "otp" not in k.lower()
        }
        return cls.objects.create(
            user=user,
            email=email.lower().strip() if email else "unknown",
            event_type=event_type,
            success=success,
            ip_address=ip_address,
            user_agent=str(user_agent)[:500] if user_agent else "",
            details=sanitized_details,
        )


class OTPPurpose(models.TextChoices):
    RECOVERY = "recovery", "Password Recovery"
    SETUP = "setup", "Account Setup"


class PasswordResetOTP(models.Model):
    """
    Database-backed single-use verification code model (Phase P6 Stage 2).
    Never stores plaintext OTPs; only stores cryptographically salted hashes.
    """
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="password_reset_otps",
    )
    email = models.EmailField(db_index=True)
    otp_hash = models.CharField(max_length=128, db_index=True)
    purpose = models.CharField(
        max_length=20,
        choices=OTPPurpose.choices,
        default=OTPPurpose.RECOVERY,
        db_index=True,
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    expires_at = models.DateTimeField(db_index=True)
    is_used = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "accounts_password_reset_otp"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["email", "purpose", "is_used"]),
            models.Index(fields=["user", "purpose", "is_used"]),
            models.Index(fields=["expires_at", "is_used"]),
        ]

    def __str__(self):
        status_str = "USED" if self.is_used else ("EXPIRED" if self.expires_at <= timezone.now() else "ACTIVE")
        return f"OTP[{self.purpose}] for {self.email} ({status_str}, attempts={self.attempts}/{self.max_attempts})"

