import logging
from django.contrib import admin, messages
from .models import ExecutionJob, PreviewSession
from .preview_container import stop_preview_container

logger = logging.getLogger(__name__)


@admin.register(ExecutionJob)
class ExecutionJobAdmin(admin.ModelAdmin):
    list_display = ("pk", "job_type", "status", "worker_id", "queued_at", "started_at", "finished_at")
    list_filter = ("job_type", "status")
    search_fields = ("celery_task_id", "worker_id")
    readonly_fields = ("queued_at", "started_at", "finished_at", "celery_task_id")


@admin.action(description="Force Stop Container")
def force_stop_containers(modeladmin, request, queryset):
    """
    Safely and idempotently stop selected preview containers,
    clean up host resources, and transition state to STOPPED.
    """
    count = 0
    errors = 0
    for session in queryset:
        if session.status in (
            PreviewSession.Status.STARTING,
            PreviewSession.Status.RUNNING,
            PreviewSession.Status.STOPPING,
        ):
            try:
                stop_preview_container(session, expired=False)
                count += 1
            except Exception as exc:
                logger.error("Admin force_stop failed for PreviewSession %s: %s", session.pk, exc)
                errors += 1

    if count:
        modeladmin.message_user(
            request,
            f"Successfully stopped and cleaned up {count} preview container(s).",
            messages.SUCCESS,
        )
    if errors:
        modeladmin.message_user(
            request,
            f"Encountered errors while stopping {errors} container(s). Remaining cleanups will occur automatically.",
            messages.WARNING,
        )
    if not count and not errors:
        modeladmin.message_user(
            request,
            "No active containers found in the selected sessions.",
            messages.INFO,
        )


@admin.register(PreviewSession)
class PreviewSessionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "short_token",
        "student_email",
        "exam_title",
        "question_title",
        "status",
        "container_name",
        "created_at",
        "last_activity_at",
        "expires_at",
    )
    list_filter = ("status", "created_at", "expires_at")
    search_fields = (
        "token",
        "container_name",
        "container_id",
        "enrollment__student__email",
        "question__title",
    )
    ordering = ("-created_at",)
    readonly_fields = (
        "token",
        "container_name",
        "container_id",
        "container_ip",
        "container_port",
        "workspace_path",
        "created_at",
        "started_at",
        "last_activity_at",
        "stopped_at",
        "expires_at",
    )
    actions = [force_stop_containers]

    @admin.display(description="Token")
    def short_token(self, obj):
        return str(obj.token)[:8] + "…"

    @admin.display(description="Student")
    def student_email(self, obj):
        return obj.enrollment.student.email if obj.enrollment and obj.enrollment.student else "-"

    @admin.display(description="Exam")
    def exam_title(self, obj):
        return obj.enrollment.exam.title if obj.enrollment and obj.enrollment.exam else "-"

    @admin.display(description="Question")
    def question_title(self, obj):
        return obj.question.title if obj.question else "-"
