"""
Execution app models.

ExecutionJob: tracks the lifecycle of a code execution in the worker queue.
PreviewSession: tracks a long-lived per-student Django dev-server container.
"""

import logging
import uuid
from django.db import models
from django.utils import timezone

logger = logging.getLogger(__name__)


class ExecutionJob(models.Model):
    """
    Tracks a single code execution task in the worker queue.

    Linked to either a Submission (graded) or a RunRequest (ungraded).
    Exactly one of submission or run_request will be set.
    """

    class JobType(models.TextChoices):
        SUBMIT = "submit", "Submission — graded against hidden test cases"
        RUN = "run", "Run Only — custom input, not graded"

    class JobStatus(models.TextChoices):
        QUEUED = "queued", "Queued"
        STARTED = "started", "Started by worker"
        COMPILING = "compiling", "Compiling"
        RUNNING = "running", "Running test cases"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed — worker error"
        TIMED_OUT = "timed_out", "Timed out — worker did not respond"

    job_type = models.CharField(max_length=10, choices=JobType.choices)

    # Exactly one of these will be non-null
    submission = models.OneToOneField(
        "submissions.Submission",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="execution_job",
    )
    run_request = models.OneToOneField(
        "submissions.RunRequest",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="execution_job",
    )

    celery_task_id = models.CharField(max_length=255, blank=True, db_index=True)
    status = models.CharField(
        max_length=20, choices=JobStatus.choices, default=JobStatus.QUEUED, db_index=True,
    )

    queued_at = models.DateTimeField(default=timezone.now)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    # Worker identity (hostname/container ID)
    worker_id = models.CharField(max_length=100, blank=True)

    # Raw worker error for debugging (not shown to students)
    error_detail = models.TextField(blank=True)

    class Meta:
        db_table = "execution_job"
        indexes = [
            models.Index(fields=["status", "queued_at"]),
        ]

    def __str__(self):
        return f"Job#{self.pk}({self.job_type}, {self.status})"

    def mark_started(self, worker_id=""):
        self.status = self.JobStatus.STARTED
        self.started_at = timezone.now()
        self.worker_id = worker_id
        self.save(update_fields=["status", "started_at", "worker_id"])

    def mark_completed(self):
        self.status = self.JobStatus.COMPLETED
        self.finished_at = timezone.now()
        self.save(update_fields=["status", "finished_at"])

    def mark_failed(self, detail=""):
        self.status = self.JobStatus.FAILED
        self.finished_at = timezone.now()
        self.error_detail = detail[:2000]  # Cap to avoid huge error blobs
        self.save(update_fields=["status", "finished_at", "error_detail"])
        logger.error("ExecutionJob %d failed: %s", self.pk, detail[:200])


class PreviewSession(models.Model):
    """
    Tracks a long-lived, per-student Django dev-server preview container.

    Key invariants:
    - ONE active preview per (enrollment, question) at a time.
    - The preview container runs in an isolated internal Docker network;
      it is NOT reachable from the public internet.
    - Status transitions: STARTING → RUNNING → STOPPED / FAILED / EXPIRED.
    - Heartbeat (ping) extends last_activity_at; cleanup sweeps expired sessions.
    - The container is NEVER reused across questions; stopping creates a clean slate.

    Security bindings:
    - enrollment.student  == authenticated user   (prevents cross-student access)
    - enrollment.exam     == bound exam           (prevents cross-exam access)
    - session             == bound ExamSession    (prevents stale-session access)
    - question            == bound Question       (prevents cross-question access)
    """

    class Status(models.TextChoices):
        STARTING = "starting", "Starting — container being provisioned"
        RUNNING = "running", "Running — dev server healthy"
        STOPPING = "stopping", "Stopping — container being torn down"
        STOPPED = "stopped", "Stopped — cleanly terminated"
        FAILED = "failed", "Failed — startup or runtime error"
        EXPIRED = "expired", "Expired — heartbeat timeout exceeded"

    # ── Identity / auth bindings ──────────────────────────────────────────────
    token = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        db_index=True,
        help_text="Opaque per-session token used for future proxy routing (Stage 4).",
    )

    enrollment = models.ForeignKey(
        "exams.ExamEnrollment",
        on_delete=models.CASCADE,
        related_name="preview_sessions",
        help_text="Binds preview to a specific student-exam pair.",
    )

    # ExamSession snapshot at start time — used for expiry / status validation.
    exam_session = models.ForeignKey(
        "exam_sessions.ExamSession",
        on_delete=models.CASCADE,
        related_name="preview_sessions",
        help_text="Active ExamSession at the time the preview was started.",
    )

    question = models.ForeignKey(
        "exams.Question",
        on_delete=models.CASCADE,
        related_name="preview_sessions",
        help_text="The specific Django question this preview is bound to.",
    )

    # ── Container / workspace ─────────────────────────────────────────────────
    container_id = models.CharField(
        max_length=128,
        blank=True,
        help_text="Docker container full ID (64-char hex). Empty until container starts.",
    )
    container_name = models.CharField(
        max_length=128,
        blank=True,
        help_text="Human-readable Docker container name for identification.",
    )
    workspace_path = models.CharField(
        max_length=512,
        blank=True,
        help_text="Absolute path of the host-side ephemeral workspace directory.",
    )
    container_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
        help_text="Container IP on the preview_internal network (set once running).",
    )
    container_port = models.PositiveSmallIntegerField(
        default=8000,
        help_text="Port the Django dev server listens on inside the container.",
    )

    # ── Status ────────────────────────────────────────────────────────────────
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.STARTING,
        db_index=True,
    )
    error_detail = models.TextField(
        blank=True,
        help_text="Internal error message for FAILED state. Not shown to students.",
    )

    # ── Timing ────────────────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the container transitioned to RUNNING.",
    )
    last_activity_at = models.DateTimeField(
        default=timezone.now,
        db_index=True,
        help_text="Updated on every /preview/ping/ call. Used for heartbeat-based expiry.",
    )
    stopped_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the container transitioned to STOPPED or EXPIRED.",
    )
    expires_at = models.DateTimeField(
        db_index=True,
        help_text="Absolute wall-clock expiry. Preview is forcibly stopped after this.",
    )

    class Meta:
        db_table = "execution_previewsession"
        indexes = [
            models.Index(fields=["enrollment", "question", "status"]),
            models.Index(fields=["status", "last_activity_at"]),
            models.Index(fields=["status", "expires_at"]),
        ]
        constraints = [
            # ONE active/starting preview per (enrollment, question) at a time.
            models.UniqueConstraint(
                fields=["enrollment", "question"],
                condition=models.Q(status__in=["starting", "running"]),
                name="unique_active_preview_per_enrollment_question",
            ),
        ]

    def __str__(self):
        return (
            f"Preview({self.enrollment}, Q{self.question_id}, "
            f"{self.status}, {self.container_name})"
        )

    # ── Convenience helpers ───────────────────────────────────────────────────

    @property
    def is_active(self) -> bool:
        return self.status in (self.Status.STARTING, self.Status.RUNNING)

    @property
    def is_expired_by_wall_clock(self) -> bool:
        return timezone.now() >= self.expires_at

    @property
    def is_expired_by_heartbeat(self) -> bool:
        from django.conf import settings
        idle_seconds = getattr(settings, "PREVIEW_HEARTBEAT_TIMEOUT_SECONDS", 120)
        return (timezone.now() - self.last_activity_at).total_seconds() > idle_seconds

    def touch(self):
        """Extend last_activity_at on ping. Returns False if session is no longer active."""
        if not self.is_active:
            return False
        PreviewSession.objects.filter(pk=self.pk).update(
            last_activity_at=timezone.now()
        )
        self.last_activity_at = timezone.now()
        return True

    def mark_running(self, container_id: str, container_name: str,
                     workspace_path: str, container_ip: str):
        """Transition from STARTING → RUNNING once the dev server is healthy."""
        now = timezone.now()
        PreviewSession.objects.filter(pk=self.pk).update(
            status=self.Status.RUNNING,
            container_id=container_id,
            container_name=container_name,
            workspace_path=workspace_path,
            container_ip=container_ip,
            started_at=now,
            last_activity_at=now,
        )
        self.status = self.Status.RUNNING
        self.container_id = container_id
        self.container_name = container_name
        self.workspace_path = workspace_path
        self.container_ip = container_ip
        self.started_at = now

    def mark_failed(self, detail: str = ""):
        """Transition to FAILED. Partial resource cleanup is the caller's responsibility."""
        PreviewSession.objects.filter(pk=self.pk).update(
            status=self.Status.FAILED,
            error_detail=detail[:4096],
            stopped_at=timezone.now(),
        )
        self.status = self.Status.FAILED
        self.error_detail = detail

    def mark_stopped(self):
        """Transition to STOPPED after clean container removal."""
        PreviewSession.objects.filter(pk=self.pk).update(
            status=self.Status.STOPPED,
            stopped_at=timezone.now(),
        )
        self.status = self.Status.STOPPED

    def mark_expired(self):
        """Transition to EXPIRED during cleanup sweep."""
        PreviewSession.objects.filter(pk=self.pk).update(
            status=self.Status.EXPIRED,
            stopped_at=timezone.now(),
        )
        self.status = self.Status.EXPIRED
