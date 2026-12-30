"""
Django admin registration for Grading models.
"""
from django.contrib import admin
from .models import ManualEvaluation, GradingAuditLog, ExamResultLock


@admin.register(ManualEvaluation)
class ManualEvaluationAdmin(admin.ModelAdmin):
    list_display = [
        "submission", "original_auto_score", "manual_score",
        "adjustment_delta", "final_score", "max_score",
        "is_manually_graded", "reviewed_by", "reviewed_at",
    ]
    list_filter = ["is_manually_graded"]
    search_fields = ["submission__session__enrollment__student__email"]
    readonly_fields = [
        "submission", "original_auto_score", "final_score", "max_score",
        "reviewed_by", "reviewed_at", "created_at", "updated_at",
    ]


@admin.register(GradingAuditLog)
class GradingAuditLogAdmin(admin.ModelAdmin):
    list_display = [
        "timestamp", "action_type", "submission", "student",
        "old_score", "new_score", "adjustment_amount", "performed_by",
    ]
    list_filter = ["action_type", "timestamp"]
    search_fields = ["student__email", "performed_by__email", "reason"]
    readonly_fields = [f.name for f in GradingAuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ExamResultLock)
class ExamResultLockAdmin(admin.ModelAdmin):
    list_display = ["exam", "is_locked", "is_published", "locked_by", "locked_at", "published_by"]
    list_filter = ["is_locked", "is_published"]
    search_fields = ["exam__title"]
    readonly_fields = ["created_at", "updated_at"]
