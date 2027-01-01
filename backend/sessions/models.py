"""
Session-layer models.

ExamSession: tracks a student's active exam attempt.
CodeDraft: autosaved code per question/language.

The backend validates every submission against the active session.
Only one active session per enrollment is allowed at any time.
"""

import logging
from django.db import models, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def _schedule_vscode_cleanup(session_pk: int, exam_id: int) -> None:
    """Schedule idempotent post-commit OpenVSCode container stop and token revocation."""
    def _run_cleanup():
        try:
            from execution.vscode_container import cleanup_vscode_for_session
            cleanup_vscode_for_session(session_pk, exam_id)
        except Exception as exc:
            logger.warning("Post-commit VS Code cleanup failed for session %d: %s", session_pk, exc)

    transaction.on_commit(_run_cleanup)


class ExamSession(models.Model):
    """
    Represents a student's active exam attempt.

    Key invariant: at most ONE active session per enrollment.
    If a student reconnects (crash, network drop), the existing session
    is resumed rather than creating a duplicate.

    The backend is authoritative for:
    - started_at (when the student's personal timer began)
    - expires_at (started_at + exam.duration_seconds)
    - is_active (only the backend can deactivate a session)
    """

    class Status(models.TextChoices):
        NOT_STARTED = "not_started", "Not Started"
        ACTIVE = "active", "Active"
        SUBMITTED = "submitted", "Submitted"
        COMPLETED = "completed", "Completed — student submitted all questions"
        AUTO_SUBMITTED = "auto_submitted", "Auto-Submitted — timer or policy expired"
        EXPIRED = "expired", "Expired — exam window closed"
        TIMED_OUT = "timed_out", "Timed Out — time expired"
        TERMINATED = "terminated", "Terminated — admin or system action"
        DISCONNECTED = "disconnected", "Disconnected — student left mid-exam"
        RECOVERY_REQUIRED = "recovery_required", "Recovery Required — reconnection pending verification"

    class LockdownStatus(models.TextChoices):
        ACTIVE = "active", "Active — OS-level lockdown fully engaged"
        INACTIVE = "inactive", "Inactive — lockdown not engaged"
        LOST = "lost", "Lost — lockdown state unexpectedly lost"
        UNAVAILABLE = "unavailable", "Unavailable — platform does not support required lockdown"
        NOT_REQUIRED = "not_required", "Not Required — standard web examination"

    enrollment = models.ForeignKey(
        "exams.ExamEnrollment",
        on_delete=models.PROTECT,
        related_name="sessions",
    )

    # Timing (all server-side)
    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(
        help_text="Computed as started_at + exam.duration_seconds. Never trust the client.",
    )
    last_heartbeat_at = models.DateTimeField(default=timezone.now)
    last_saved_at = models.DateTimeField(
        null=True, blank=True, db_index=True,
        help_text="Timestamp of latest confirmed autosave by the server",
    )
    disconnected_at = models.DateTimeField(
        null=True, blank=True,
        help_text="Timestamp when heartbeat was first noted missing",
    )

    status = models.CharField(
        max_length=25, choices=Status.choices, default=Status.ACTIVE, db_index=True,
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    score = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)

    # OS-Level Lockdown state
    lockdown_status = models.CharField(
        max_length=30, choices=LockdownStatus.choices, default=LockdownStatus.NOT_REQUIRED, db_index=True,
    )

    # Device & Network audit
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    device_fingerprint = models.JSONField(default=dict, blank=True)
    device_info = models.JSONField(default=dict, blank=True, help_text="Client OS, app version, architecture, kiosk flags")
    network_info = models.JSONField(default=dict, blank=True, help_text="Reported network parameters, round-trip latency")

    # Last question the student was viewing
    current_question_order = models.PositiveSmallIntegerField(default=1)

    # Security & Anti-cheat tracking
    violation_count = models.PositiveSmallIntegerField(default=0)
    is_flagged = models.BooleanField(default=False, db_index=True)
    flag_reason = models.TextField(blank=True)

    class Meta:
        db_table = "sessions_examsession"
        indexes = [
            models.Index(fields=["enrollment", "status"]),
            models.Index(fields=["status", "expires_at"]),
            models.Index(fields=["lockdown_status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["enrollment"],
                condition=models.Q(status="active"),
                name="unique_active_session_per_enrollment",
            ),
        ]

    def __str__(self):
        return f"Session({self.enrollment}, {self.status})"

    @property
    def seconds_remaining(self):
        """Server-authoritative remaining seconds. Returns 0 if expired."""
        remaining = (self.expires_at - timezone.now()).total_seconds()
        return max(0, int(remaining))

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    def touch(self):
        """Update heartbeat timestamp. Called on every authenticated API request."""
        ExamSession.objects.filter(pk=self.pk).update(
            last_heartbeat_at=timezone.now()
        )

    def complete(self):
        """Mark session as completed."""
        with transaction.atomic():
            locked = ExamSession.objects.select_for_update().get(pk=self.pk)
            if locked.status in [self.Status.SUBMITTED, self.Status.AUTO_SUBMITTED, self.Status.COMPLETED, self.Status.TERMINATED]:
                return
            locked.status = self.Status.COMPLETED
            locked.completed_at = timezone.now()
            locked.save(update_fields=["status", "completed_at"])
            locked.enrollment.status = locked.enrollment.Status.COMPLETED
            locked.enrollment.completed_at = timezone.now()
            locked.enrollment.save(update_fields=["status", "completed_at"])
            self.status = locked.status
            self.completed_at = locked.completed_at

            try:
                from evaluation.aggregation import aggregate_exam_score
                aggregate_exam_score(locked)
            except Exception as e:
                logger.error("Error aggregating score during complete: %s", e)

            _schedule_vscode_cleanup(locked.pk, locked.enrollment.exam_id)
            logger.info("Session %d completed", self.pk)

    def time_out(self):
        """Called when expires_at passes — marks TIMED_OUT."""
        with transaction.atomic():
            locked = ExamSession.objects.select_for_update().get(pk=self.pk)
            if locked.status in [self.Status.SUBMITTED, self.Status.AUTO_SUBMITTED, self.Status.COMPLETED, self.Status.TIMED_OUT, self.Status.TERMINATED]:
                return
            locked.status = self.Status.TIMED_OUT
            locked.completed_at = timezone.now()
            locked.save(update_fields=["status", "completed_at"])
            locked.enrollment.status = locked.enrollment.Status.COMPLETED
            locked.enrollment.completed_at = timezone.now()
            locked.enrollment.save(update_fields=["status", "completed_at"])
            self.status = locked.status
            self.completed_at = locked.completed_at
            _schedule_vscode_cleanup(locked.pk, locked.enrollment.exam_id)
            logger.info("Session %d timed out", self.pk)

    def auto_submit(self, reason="Exam duration or grace period expired"):
        """
        Server-authoritative auto-submission:
        Gathers all latest CodeDrafts for this session, generates submissions
        for grading against hidden test cases, marks session as AUTO_SUBMITTED,
        and finalizes enrollment.
        """
        with transaction.atomic():
            locked = ExamSession.objects.select_for_update().get(pk=self.pk)
            if locked.status in [self.Status.SUBMITTED, self.Status.AUTO_SUBMITTED, self.Status.COMPLETED, self.Status.TERMINATED]:
                return

            locked.status = self.Status.AUTO_SUBMITTED
            locked.completed_at = timezone.now()
            locked.save(update_fields=["status", "completed_at"])

            locked.enrollment.status = locked.enrollment.Status.COMPLETED
            locked.enrollment.completed_at = timezone.now()
            locked.enrollment.save(update_fields=["status", "completed_at"])
            self.status = locked.status
            self.completed_at = locked.completed_at

            # Auto-create graded submissions from latest autosaved coding drafts only
            try:
                from exams.models import QuestionType
                from execution.models import ExecutionJob
                from submissions.models import Submission, SubmissionVerdict
                from execution.tasks import execute_submission

                drafts = (
                    locked.code_drafts
                    .select_related("question")
                    .filter(
                        question__question_type__in=(
                            QuestionType.CODING,
                            QuestionType.SQL,
                            QuestionType.DJANGO,
                        )
                    )
                )
                seen_questions = set()
                for draft in drafts:
                    if draft.question_id in seen_questions:
                        continue
                    seen_questions.add(draft.question_id)
                    if not draft.code.strip():
                        continue

                    sub = Submission.objects.create(
                        session=locked,
                        question=draft.question,
                        language=draft.language,
                        code=draft.code,
                        verdict=SubmissionVerdict.PENDING,
                        status="PENDING",
                        max_score=draft.question.marks,
                    )
                    job = ExecutionJob.objects.create(
                        job_type=ExecutionJob.JobType.SUBMIT,
                        submission=sub,
                    )
                    try:
                        task = execute_submission.apply_async(args=[sub.pk], queue="execution")
                        ExecutionJob.objects.filter(pk=job.pk).update(celery_task_id=task.id)
                        Submission.objects.filter(pk=sub.pk).update(celery_task_id=task.id)
                    except Exception as exc:
                        job.mark_failed(f"Failed to queue auto-submission: {exc}")
                        logger.warning("Failed to queue auto-submission %d: %s", sub.pk, exc)
            except Exception as e:
                logger.error("Error generating submissions during auto_submit: %s", e)

            # Log security audit event
            try:
                from security.models import SecurityEvent, SecurityEventType, SecurityEventSeverity
                SecurityEvent.log(
                    session=locked,
                    event_type=SecurityEventType.AUTO_SUBMITTED,
                    payload={"reason": reason},
                    ip_address=locked.ip_address,
                    source="server",
                    severity=SecurityEventSeverity.INFO,
                )
            except Exception as e:
                logger.error("Failed to log auto_submitted security event: %s", e)

            try:
                from evaluation.aggregation import aggregate_exam_score
                aggregate_exam_score(locked)
            except Exception as e:
                logger.error("Error aggregating score during auto_submit: %s", e)

            _schedule_vscode_cleanup(locked.pk, locked.enrollment.exam_id)
            logger.info("Session %d AUTO-SUBMITTED: %s", self.pk, reason)

    def mark_disconnected(self):
        """Mark session as disconnected when heartbeat missing beyond grace threshold."""
        if self.status == self.Status.ACTIVE:
            self.status = self.Status.DISCONNECTED
            self.disconnected_at = timezone.now()
            self.save(update_fields=["status", "disconnected_at"])
            try:
                from security.models import SecurityEvent, SecurityEventType, SecurityEventSeverity
                SecurityEvent.log(
                    session=self,
                    event_type=SecurityEventType.NETWORK_DISCONNECTED,
                    payload={"disconnected_at": self.disconnected_at.isoformat()},
                    ip_address=self.ip_address,
                    source="server",
                    severity=SecurityEventSeverity.LOW,
                )
            except Exception:
                pass
            logger.warning("Session %d marked DISCONNECTED", self.pk)

    def recover(self):
        """Student re-entered within recovery policy window."""
        self.status = self.Status.ACTIVE
        self.disconnected_at = None
        self.last_heartbeat_at = timezone.now()
        self.save(update_fields=["status", "disconnected_at", "last_heartbeat_at"])
        try:
            from security.models import SecurityEvent, SecurityEventType, SecurityEventSeverity
            SecurityEvent.log(
                session=self,
                event_type=SecurityEventType.NETWORK_RECONNECTED,
                payload={"resumed_at": timezone.now().isoformat()},
                ip_address=self.ip_address,
                source="server",
                severity=SecurityEventSeverity.INFO,
            )
        except Exception:
            pass
        logger.info("Session %d RECOVERED and set to ACTIVE", self.pk)

    def flag_and_submit(self, reason="Exceeded maximum allowed security violations"):
        """Automatically submit drafts, aggregate score, and flag the exam attempt for review."""
        with transaction.atomic():
            locked = ExamSession.objects.select_for_update().get(pk=self.pk)
            if locked.status in [
                self.Status.SUBMITTED,
                self.Status.AUTO_SUBMITTED,
                self.Status.COMPLETED,
                self.Status.TERMINATED,
            ]:
                return

            now = timezone.now()
            locked.status = self.Status.TERMINATED
            locked.completed_at = now
            locked.is_flagged = True
            locked.flag_reason = reason
            locked.save(update_fields=["status", "completed_at", "is_flagged", "flag_reason"])

            locked.enrollment.status = locked.enrollment.Status.COMPLETED
            locked.enrollment.completed_at = now
            locked.enrollment.save(update_fields=["status", "completed_at"])

            self.status = locked.status
            self.completed_at = locked.completed_at
            self.is_flagged = locked.is_flagged
            self.flag_reason = locked.flag_reason

            # Convert latest coding CodeDrafts into Submissions
            try:
                from exams.models import QuestionType
                from execution.models import ExecutionJob
                from submissions.models import Submission, SubmissionVerdict
                from execution.tasks import execute_submission

                drafts = (
                    locked.code_drafts
                    .select_related("question")
                    .filter(
                        question__question_type__in=(
                            QuestionType.CODING,
                            QuestionType.SQL,
                            QuestionType.DJANGO,
                        )
                    )
                )
                seen_questions = set()
                for draft in drafts:
                    if draft.question_id in seen_questions:
                        continue
                    seen_questions.add(draft.question_id)
                    if not draft.code.strip():
                        continue
                    if Submission.objects.filter(session=locked, question=draft.question).exists():
                        continue

                    sub = Submission.objects.create(
                        session=locked,
                        question=draft.question,
                        language=draft.language,
                        code=draft.code,
                        verdict=SubmissionVerdict.PENDING,
                        status="PENDING",
                        max_score=draft.question.marks,
                    )
                    job = ExecutionJob.objects.create(
                        job_type=ExecutionJob.JobType.SUBMIT,
                        submission=sub,
                    )
                    try:
                        task = execute_submission.apply_async(args=[sub.pk], queue="execution")
                        ExecutionJob.objects.filter(pk=job.pk).update(celery_task_id=task.id)
                        Submission.objects.filter(pk=sub.pk).update(celery_task_id=task.id)
                    except Exception as exc:
                        job.mark_failed(f"Failed to queue flagged submission: {exc}")
                        logger.warning("Failed to queue flagged submission %d: %s", sub.pk, exc)
            except Exception as e:
                logger.error("Error generating submissions during flag_and_submit: %s", e)

            # Convert unsubmitted AnswerDrafts and aggregate final score
            try:
                from evaluation.aggregation import aggregate_exam_score
                aggregate_exam_score(locked)
            except Exception as e:
                logger.error("Error aggregating score during flag_and_submit: %s", e)

            _schedule_vscode_cleanup(locked.pk, locked.enrollment.exam_id)
            logger.warning("Session %d FLAGGED and auto-submitted: %s", self.pk, reason)


class CodeDraft(models.Model):
    """
    Autosaved code for a specific question within a session.

    One record per (session, question, language) combination.
    Upserted on every autosave — not versioned (keep it simple for MVP).
    Students can switch languages; each gets its own draft.
    """

    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        related_name="code_drafts",
    )
    question = models.ForeignKey(
        "exams.Question",
        on_delete=models.CASCADE,
        related_name="code_drafts",
    )
    language = models.CharField(max_length=20)
    code = models.TextField(blank=True)

    # Track when and how the draft was last saved
    saved_at = models.DateTimeField(auto_now=True)
    save_count = models.PositiveIntegerField(
        default=0,
        help_text="Number of times this draft has been autosaved",
    )
    # The last language the student had selected (for restoring UI state)
    is_primary_language = models.BooleanField(
        default=True,
        help_text="True for the language the student last had selected for this question",
    )

    class Meta:
        db_table = "sessions_codedraft"
        unique_together = [("session", "question", "language")]
        indexes = [
            models.Index(fields=["session", "question"]),
        ]

    def __str__(self):
        return f"Draft({self.session_id}, Q{self.question_id}, {self.language})"


class AnswerDraft(models.Model):
    """
    Universal autosaved answer draft for any question type within an exam session.
    Guaranteed unique per (session, question).
    """

    session = models.ForeignKey(
        ExamSession,
        on_delete=models.CASCADE,
        related_name="answer_drafts",
    )
    question = models.ForeignKey(
        "exams.Question",
        on_delete=models.CASCADE,
        related_name="answer_drafts",
    )
    answer_payload = models.JSONField(
        default=dict,
        help_text="Structured typed response payload for the question type",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "sessions_answer_draft"
        unique_together = [("session", "question")]
        indexes = [
            models.Index(fields=["session", "question"]),
            models.Index(fields=["session", "-updated_at"]),
        ]

    def __str__(self):
        return f"AnswerDraft(session={self.session_id}, Q{self.question_id})"
