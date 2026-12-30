"""
Grading serializers.
"""
from decimal import Decimal
from rest_framework import serializers

from .models import ManualEvaluation, GradingAuditLog, ExamResultLock


class GradingAuditLogSerializer(serializers.ModelSerializer):
    old_score = serializers.FloatField(allow_null=True, required=False)
    new_score = serializers.FloatField(allow_null=True, required=False)
    adjustment_amount = serializers.FloatField(allow_null=True, required=False)
    performed_by_name = serializers.CharField(
        source="performed_by.full_name", read_only=True
    )
    performed_by_email = serializers.CharField(
        source="performed_by.email", read_only=True
    )
    question_title = serializers.CharField(
        source="question.title", read_only=True
    )
    question_order = serializers.IntegerField(
        source="question.order", read_only=True
    )

    class Meta:
        model = GradingAuditLog
        fields = [
            "id",
            "action_type",
            "old_score",
            "new_score",
            "adjustment_amount",
            "reason",
            "performed_by",
            "performed_by_name",
            "performed_by_email",
            "question_title",
            "question_order",
            "timestamp",
        ]
        read_only_fields = fields


class ManualEvaluationSerializer(serializers.ModelSerializer):
    audit_logs = GradingAuditLogSerializer(many=True, read_only=True)
    original_auto_score = serializers.FloatField(allow_null=True, required=False)
    manual_score = serializers.FloatField(allow_null=True, required=False)
    adjustment_delta = serializers.FloatField(allow_null=True, required=False)
    final_score = serializers.FloatField(allow_null=True, required=False)
    max_score = serializers.FloatField(required=False)
    question_title = serializers.CharField(
        source="submission.question.title", read_only=True
    )
    question_type = serializers.CharField(
        source="submission.question.question_type", read_only=True
    )
    question_order = serializers.IntegerField(
        source="submission.question.order", read_only=True
    )
    student_name = serializers.CharField(
        source="submission.session.enrollment.student.full_name", read_only=True
    )
    reviewed_by_name = serializers.CharField(
        source="reviewed_by.full_name", read_only=True, default=None
    )

    class Meta:
        model = ManualEvaluation
        fields = [
            "id",
            "submission",
            "original_auto_score",
            "manual_score",
            "adjustment_delta",
            "final_score",
            "max_score",
            "is_manually_graded",
            "faculty_notes",
            "reviewed_by",
            "reviewed_by_name",
            "reviewed_at",
            "question_title",
            "question_type",
            "question_order",
            "student_name",
            "created_at",
            "updated_at",
            "audit_logs",
        ]
        read_only_fields = [
            "id", "submission", "original_auto_score", "final_score",
            "max_score", "is_manually_graded", "reviewed_by", "reviewed_by_name",
            "reviewed_at", "question_title", "question_type", "question_order",
            "student_name", "created_at", "updated_at", "audit_logs",
        ]


class ManualGradeInputSerializer(serializers.Serializer):
    """Payload for grading a long-answer or short-answer question."""
    manual_score = serializers.DecimalField(
        max_digits=7, decimal_places=2,
        min_value=Decimal("0.00"),
    )
    reason = serializers.CharField(min_length=1, max_length=1000)
    faculty_notes = serializers.CharField(
        max_length=2000, allow_blank=True, required=False
    )


class ScoreAdjustmentInputSerializer(serializers.Serializer):
    """Payload for adjusting a question score."""
    adjustment_delta = serializers.DecimalField(
        max_digits=7, decimal_places=2,
    )
    reason = serializers.CharField(min_length=1, max_length=1000)
    faculty_notes = serializers.CharField(
        max_length=2000, allow_blank=True, required=False
    )


class ExamResultLockSerializer(serializers.ModelSerializer):
    locked_by_name = serializers.CharField(
        source="locked_by.full_name", read_only=True, default=None
    )
    published_by_name = serializers.CharField(
        source="published_by.full_name", read_only=True, default=None
    )

    class Meta:
        model = ExamResultLock
        fields = [
            "id",
            "exam",
            "is_locked",
            "is_published",
            "locked_by",
            "locked_by_name",
            "locked_at",
            "lock_reason",
            "published_by",
            "published_by_name",
            "published_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [f for f in fields if f not in ("is_locked", "is_published", "lock_reason")]


class FacultyExamResultSerializer(serializers.Serializer):
    """Summary of a student's result for a faculty list view."""
    enrollment_id = serializers.IntegerField()
    student_id = serializers.IntegerField()
    student_name = serializers.CharField()
    student_email = serializers.CharField()
    roll_number = serializers.CharField()
    status = serializers.CharField()
    final_score = serializers.FloatField(allow_null=True, required=False)
    max_score = serializers.FloatField()
    has_pending_manual_review = serializers.BooleanField()
    completed_at = serializers.DateTimeField(allow_null=True)


class SubmissionReviewSerializer(serializers.Serializer):
    """Per-question review data returned to faculty."""
    question_id = serializers.IntegerField()
    question_order = serializers.IntegerField()
    question_title = serializers.CharField()
    question_type = serializers.CharField()
    marks = serializers.FloatField()
    negative_marks = serializers.FloatField()

    # Submission data
    submission_id = serializers.IntegerField(allow_null=True)
    answer_payload = serializers.JSONField(allow_null=True)
    verdict = serializers.CharField(allow_null=True)
    auto_score = serializers.FloatField(allow_null=True, required=False)

    # Manual evaluation
    manual_evaluation_id = serializers.IntegerField(allow_null=True)
    original_auto_score = serializers.FloatField(allow_null=True, required=False)
    manual_score = serializers.FloatField(allow_null=True, required=False)
    adjustment_delta = serializers.FloatField(allow_null=True, required=False)
    final_score = serializers.FloatField(allow_null=True, required=False)
    is_manually_graded = serializers.BooleanField()
    faculty_notes = serializers.CharField()
    reviewed_by_name = serializers.CharField(allow_null=True)
    reviewed_at = serializers.DateTimeField(allow_null=True)
    requires_manual_review = serializers.BooleanField()
