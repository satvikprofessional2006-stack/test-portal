"""
Security event models.

SecurityEvent: structured audit trail of suspicious or noteworthy
student actions during an exam.

Events are logged from both the frontend (JS events) and backend
(IP changes, session anomalies). Admins can review these per-session.
"""

import logging
from django.conf import settings
from django.db import models
from django.utils import timezone

logger = logging.getLogger(__name__)


class SecurityEventType(models.TextChoices):
    """Categorised security event types."""
    # Focus / visibility events (detected client-side)
    TAB_SWITCH = "tab_switch", "Tab Switch — student switched browser tab"
    WINDOW_BLUR = "window_blur", "Window Blur — browser window lost focus"
    WINDOW_FOCUS = "window_focus", "Window Focus — browser window regained focus"
    FULLSCREEN_EXIT = "fullscreen_exit", "Fullscreen Exit"
    FULLSCREEN_ENTER = "fullscreen_enter", "Fullscreen Entered"

    # Copy/paste & interaction events
    COPY_DETECTED = "copy_detected", "Copy Detected in exam window"
    PASTE_DETECTED = "paste_detected", "Paste Detected in editor"
    CUT_DETECTED = "cut_detected", "Cut Detected in exam window"
    CONTEXT_MENU = "context_menu", "Context Menu (Right Click) Attempted"

    # Keyboard shortcuts
    DEVTOOLS_SHORTCUT = "devtools_shortcut", "DevTools shortcut pressed"
    SCREENSHOT_SHORTCUT = "screenshot_shortcut", "Screenshot shortcut pressed"

    # Enforcement & Violation milestones
    MAX_VIOLATIONS_REACHED = "max_violations_reached", "Maximum allowed violations reached — exam auto-submitted"

    # Session anomalies (detected server-side)
    MULTIPLE_SESSION_ATTEMPT = "multiple_session_attempt", "Attempt to open duplicate session"
    IP_CHANGE = "ip_change", "IP address changed during exam"
    SUSPICIOUS_USER_AGENT = "suspicious_user_agent", "Unexpected user-agent change"
    SESSION_REPLAY_ATTEMPT = "session_replay_attempt", "Reuse of an expired token"

    # Network & Lockdown
    NETWORK_OFFLINE = "network_offline", "Student went offline"
    NETWORK_ONLINE = "network_online", "Student came back online"
    NETWORK_DISCONNECTED = "network_disconnected", "Network Disconnected — heartbeat missing"
    NETWORK_RECONNECTED = "network_reconnected", "Network Reconnected — connection restored"
    LOCKDOWN_LOST = "lockdown_lost", "Lockdown Lost — OS-level lockdown disengaged"
    LOCKDOWN_RESTORED = "lockdown_restored", "Lockdown Restored — OS-level lockdown re-engaged"
    HEARTBEAT_TIMEOUT = "heartbeat_timeout", "Heartbeat Timeout — client unreachable past grace window"
    SESSION_CONFLICT = "session_conflict", "Session Conflict — simultaneous access attempt detected"
    UNAUTHORIZED_REQUEST = "unauthorized_request", "Unauthorized Request — rejected server-side"
    APPLICATION_TERMINATED = "application_terminated", "Application Terminated unexpectedly"

    # Submission & Completion
    EXAM_ENTERED = "exam_entered", "Student entered the exam"
    AUTO_SUBMITTED = "auto_submitted", "Exam Auto-Submitted — latest answers persisted"
    MANUAL_SUBMITTED = "manual_submitted", "Exam Manually Submitted by student"
    ADMIN_TERMINATED = "admin_terminated", "Session terminated by administrator"
    PROCTOR_OVERRIDE = "proctor_override", "Proctor Override — invigilator authorized emergency exit"
    EXAM_SUBMITTED = "exam_submitted", "Student submitted the exam"
    EXAM_TIME_EXPIRED = "exam_time_expired", "Exam time expired"


class SecurityEventSeverity(models.TextChoices):
    INFO = "info", "Informational"
    LOW = "low", "Low — possibly accidental"
    MEDIUM = "medium", "Medium — warrants review"
    HIGH = "high", "High — likely cheating attempt"
    CRITICAL = "critical", "Critical — immediate action recommended"


# Map event type → default severity (override in the record if needed)
EVENT_SEVERITY_MAP = {
    SecurityEventType.TAB_SWITCH: SecurityEventSeverity.MEDIUM,
    SecurityEventType.WINDOW_BLUR: SecurityEventSeverity.LOW,
    SecurityEventType.WINDOW_FOCUS: SecurityEventSeverity.INFO,
    SecurityEventType.FULLSCREEN_EXIT: SecurityEventSeverity.MEDIUM,
    SecurityEventType.FULLSCREEN_ENTER: SecurityEventSeverity.INFO,
    SecurityEventType.COPY_DETECTED: SecurityEventSeverity.MEDIUM,
    SecurityEventType.PASTE_DETECTED: SecurityEventSeverity.HIGH,
    SecurityEventType.CUT_DETECTED: SecurityEventSeverity.MEDIUM,
    SecurityEventType.CONTEXT_MENU: SecurityEventSeverity.LOW,
    SecurityEventType.DEVTOOLS_SHORTCUT: SecurityEventSeverity.HIGH,
    SecurityEventType.SCREENSHOT_SHORTCUT: SecurityEventSeverity.MEDIUM,
    SecurityEventType.MAX_VIOLATIONS_REACHED: SecurityEventSeverity.CRITICAL,
    SecurityEventType.MULTIPLE_SESSION_ATTEMPT: SecurityEventSeverity.HIGH,
    SecurityEventType.IP_CHANGE: SecurityEventSeverity.HIGH,
    SecurityEventType.SUSPICIOUS_USER_AGENT: SecurityEventSeverity.HIGH,
    SecurityEventType.SESSION_REPLAY_ATTEMPT: SecurityEventSeverity.CRITICAL,
    SecurityEventType.NETWORK_OFFLINE: SecurityEventSeverity.INFO,
    SecurityEventType.NETWORK_ONLINE: SecurityEventSeverity.INFO,
    SecurityEventType.NETWORK_DISCONNECTED: SecurityEventSeverity.LOW,
    SecurityEventType.NETWORK_RECONNECTED: SecurityEventSeverity.INFO,
    SecurityEventType.LOCKDOWN_LOST: SecurityEventSeverity.HIGH,
    SecurityEventType.LOCKDOWN_RESTORED: SecurityEventSeverity.INFO,
    SecurityEventType.HEARTBEAT_TIMEOUT: SecurityEventSeverity.MEDIUM,
    SecurityEventType.SESSION_CONFLICT: SecurityEventSeverity.HIGH,
    SecurityEventType.UNAUTHORIZED_REQUEST: SecurityEventSeverity.HIGH,
    SecurityEventType.APPLICATION_TERMINATED: SecurityEventSeverity.HIGH,
    SecurityEventType.EXAM_ENTERED: SecurityEventSeverity.INFO,
    SecurityEventType.AUTO_SUBMITTED: SecurityEventSeverity.INFO,
    SecurityEventType.MANUAL_SUBMITTED: SecurityEventSeverity.INFO,
    SecurityEventType.ADMIN_TERMINATED: SecurityEventSeverity.INFO,
    SecurityEventType.EXAM_SUBMITTED: SecurityEventSeverity.INFO,
    SecurityEventType.EXAM_TIME_EXPIRED: SecurityEventSeverity.INFO,
}


class SecurityEvent(models.Model):
    """
    Immutable audit log entry for a security-relevant event.

    Records are NEVER deleted (append-only for audit integrity).
    Admins can view and filter by exam, student, severity, and type.
    """

    session = models.ForeignKey(
        "exam_sessions.ExamSession",
        on_delete=models.PROTECT,  # Never cascade-delete audit events
        related_name="security_events",
    )
    student = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="security_events",
        db_index=True,
    )
    exam = models.ForeignKey(
        "exams.Exam",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="security_events",
        db_index=True,
    )

    event_type = models.CharField(
        max_length=50, choices=SecurityEventType.choices, db_index=True,
    )
    severity = models.CharField(
        max_length=10, choices=SecurityEventSeverity.choices, db_index=True,
    )

    # Cumulative violation count for the session at the time this event occurred
    violation_count = models.PositiveIntegerField(default=1, db_index=True)

    # Arbitrary structured data (screenshot URL, element info, previous IP, etc.)
    payload = models.JSONField(default=dict)

    # When and from where the event was recorded
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    # Source: "client" (browser reported) or "server" (backend detected)
    source = models.CharField(
        max_length=10,
        choices=[("client", "Client"), ("server", "Server")],
        default="client",
    )

    class Meta:
        db_table = "security_event"
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["session", "event_type"]),
            models.Index(fields=["student", "exam"]),
            models.Index(fields=["session", "severity"]),
            models.Index(fields=["event_type", "severity", "-timestamp"]),
        ]
        # Prevent accidental deletion of audit records
        default_permissions = ("add", "view")  # no change/delete permission

    def __str__(self):
        return f"SecurityEvent({self.event_type}, {self.severity}, #{self.violation_count}, {self.timestamp:%Y-%m-%d %H:%M})"

    @classmethod
    def log(cls, session, event_type, payload=None, ip_address=None, source="client", severity=None, violation_count=None):
        """
        Convenience factory method for creating security events.
        Falls back to the severity map if not explicitly provided.
        Automatically links student and exam from session enrollment.
        """
        if severity is None:
            severity = EVENT_SEVERITY_MAP.get(event_type, SecurityEventSeverity.INFO)
        if violation_count is None:
            violation_count = getattr(session, "violation_count", 1)

        student = None
        exam = None
        if hasattr(session, "enrollment"):
            student = getattr(session.enrollment, "student", None)
            exam = getattr(session.enrollment, "exam", None)

        event = cls.objects.create(
            session=session,
            student=student,
            exam=exam,
            event_type=event_type,
            severity=severity,
            violation_count=violation_count,
            payload=payload or {},
            ip_address=ip_address,
            source=source,
        )
        logger.info(
            "SecurityEvent[%s] session=%d student=%s violation_#%d severity=%s",
            event_type, session.pk, student, violation_count, severity,
        )
        return event


class DeviceRegistrationStatus(models.TextChoices):
    """Status for device-bound hardware attestation keys."""
    PENDING = "PENDING", "Pending Approval"
    APPROVED = "APPROVED", "Approved"
    REVOKED = "REVOKED", "Revoked"


class DeviceRegistration(models.Model):
    """
    Registry of hardware/device-bound public keys approved for macOS native lockdown assessment.
    Prevents unauthorized or untrusted clients from submitting fake attestation signatures.
    """
    device_id = models.CharField(
        max_length=128,
        db_index=True,
        help_text="Unique hardware/device identifier, e.g. IOPlatformUUID or serial hash"
    )
    public_key = models.CharField(
        max_length=256,
        unique=True,
        db_index=True,
        help_text="Uncompressed SECP256R1 public key hex (130 hex characters starting with 04)"
    )
    key_id = models.CharField(
        max_length=128,
        blank=True,
        default="mac-device-se-p256",
        help_text="Keychain/Secure Enclave key tag or identifier"
    )
    status = models.CharField(
        max_length=20,
        choices=DeviceRegistrationStatus.choices,
        default=DeviceRegistrationStatus.APPROVED,
        db_index=True,
    )
    label = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Friendly name or lab machine label, e.g. CS Lab Mac #12"
    )
    model_name = models.CharField(
        max_length=128,
        blank=True,
        default="",
        help_text="Hardware model, e.g. MacBookPro18,1"
    )
    client_version = models.CharField(
        max_length=64,
        blank=True,
        default="",
        help_text="Exam client build/version at enrollment"
    )

    enrolled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enrolled_devices",
        help_text="Administrator who authorized this device enrollment"
    )
    enrolled_at = models.DateTimeField(default=timezone.now)

    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="revoked_devices",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "security_device_registration"
        indexes = [
            models.Index(fields=["device_id", "status"]),
            models.Index(fields=["public_key", "status"]),
        ]

    def __str__(self):
        return f"DeviceRegistration({self.device_id}, status={self.status}, key={self.public_key[:16]}...)"

    def revoke(self, user=None, reason=""):
        self.status = DeviceRegistrationStatus.REVOKED
        self.revoked_at = timezone.now()
        self.revoked_by = user
        self.revocation_reason = reason
        self.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason", "updated_at"])
