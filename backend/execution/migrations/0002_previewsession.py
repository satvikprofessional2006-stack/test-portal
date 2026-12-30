"""
Migration: add PreviewSession model.

Dependencies:
 - execution 0001_initial  (ExecutionJob)
 - sessions  0006_examsession_score
 - exams     (ExamEnrollment, Question)
"""

from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone
import uuid


class Migration(migrations.Migration):

    dependencies = [
        ("execution", "0001_initial"),
        ("exam_sessions", "0006_examsession_score"),
        ("exams", "0008_paperreview_paperquestionfeedback"),
    ]

    operations = [
        migrations.CreateModel(
            name="PreviewSession",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "token",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        unique=True,
                        db_index=True,
                        help_text="Opaque per-session token used for future proxy routing (Stage 4).",
                    ),
                ),
                (
                    "enrollment",
                    models.ForeignKey(
                        help_text="Binds preview to a specific student-exam pair.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="preview_sessions",
                        to="exams.examenrollment",
                    ),
                ),
                (
                    "exam_session",
                    models.ForeignKey(
                        help_text="Active ExamSession at the time the preview was started.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="preview_sessions",
                        to="exam_sessions.examsession",
                    ),
                ),
                (
                    "question",
                    models.ForeignKey(
                        help_text="The specific Django question this preview is bound to.",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="preview_sessions",
                        to="exams.question",
                    ),
                ),
                (
                    "container_id",
                    models.CharField(
                        blank=True,
                        max_length=128,
                        help_text="Docker container full ID. Empty until container starts.",
                    ),
                ),
                (
                    "container_name",
                    models.CharField(
                        blank=True,
                        max_length=128,
                        help_text="Human-readable Docker container name.",
                    ),
                ),
                (
                    "workspace_path",
                    models.CharField(
                        blank=True,
                        max_length=512,
                        help_text="Absolute path of the host-side ephemeral workspace directory.",
                    ),
                ),
                (
                    "container_ip",
                    models.GenericIPAddressField(
                        blank=True,
                        null=True,
                        help_text="Container IP on the preview_internal network.",
                    ),
                ),
                (
                    "container_port",
                    models.PositiveSmallIntegerField(
                        default=8000,
                        help_text="Port the Django dev server listens on inside the container.",
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("starting", "Starting — container being provisioned"),
                            ("running", "Running — dev server healthy"),
                            ("stopping", "Stopping — container being torn down"),
                            ("stopped", "Stopped — cleanly terminated"),
                            ("failed", "Failed — startup or runtime error"),
                            ("expired", "Expired — heartbeat timeout exceeded"),
                        ],
                        db_index=True,
                        default="starting",
                        max_length=20,
                    ),
                ),
                (
                    "error_detail",
                    models.TextField(
                        blank=True,
                        help_text="Internal error message for FAILED state. Not shown to students.",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, db_index=True),
                ),
                (
                    "started_at",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        help_text="When the container transitioned to RUNNING.",
                    ),
                ),
                (
                    "last_activity_at",
                    models.DateTimeField(
                        db_index=True,
                        default=django.utils.timezone.now,
                        help_text="Updated on every /preview/ping/ call.",
                    ),
                ),
                (
                    "stopped_at",
                    models.DateTimeField(
                        blank=True,
                        null=True,
                        help_text="When the container transitioned to STOPPED or EXPIRED.",
                    ),
                ),
                (
                    "expires_at",
                    models.DateTimeField(
                        db_index=True,
                        help_text="Absolute wall-clock expiry. Preview forcibly stopped after this.",
                    ),
                ),
            ],
            options={
                "db_table": "execution_previewsession",
                "indexes": [
                    models.Index(
                        fields=["enrollment", "question", "status"],
                        name="exec_prev_enroll_q_status_idx",
                    ),
                    models.Index(
                        fields=["status", "last_activity_at"],
                        name="exec_prev_status_activity_idx",
                    ),
                    models.Index(
                        fields=["status", "expires_at"],
                        name="exec_prev_status_expiry_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(status__in=["starting", "running"]),
                        fields=["enrollment", "question"],
                        name="unique_active_preview_per_enrollment_question",
                    )
                ],
            },
        ),
    ]
