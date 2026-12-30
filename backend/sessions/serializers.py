"""
Sessions serializers — ExamSession and CodeDraft.
"""

from rest_framework import serializers
from .models import ExamSession, CodeDraft, AnswerDraft


class ExamSessionSerializer(serializers.ModelSerializer):
    seconds_remaining = serializers.IntegerField(read_only=True)
    student_email = serializers.EmailField(source="enrollment.student.email", read_only=True)
    student_name = serializers.CharField(source="enrollment.student.full_name", read_only=True)
    exam_title = serializers.CharField(source="enrollment.exam.title", read_only=True)
    exam_id = serializers.IntegerField(source="enrollment.exam_id", read_only=True)
    max_violations = serializers.IntegerField(source="enrollment.exam.max_violations", read_only=True)
    require_lockdown_client = serializers.BooleanField(source="enrollment.exam.require_lockdown_client", read_only=True)
    disconnect_grace_seconds = serializers.IntegerField(source="enrollment.exam.disconnect_grace_seconds", read_only=True)

    class Meta:
        model = ExamSession
        fields = (
            "id", "enrollment", "status", "lockdown_status",
            "started_at", "expires_at", "seconds_remaining",
            "last_heartbeat_at", "last_saved_at", "disconnected_at",
            "ip_address", "current_question_order",
            "device_info", "network_info",
            "student_email", "student_name", "exam_title", "exam_id",
            "violation_count", "max_violations", "is_flagged", "flag_reason",
            "require_lockdown_client", "disconnect_grace_seconds",
        )
        read_only_fields = fields


class CodeDraftSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodeDraft
        fields = ("id", "question", "language", "code", "saved_at", "save_count", "is_primary_language")
        read_only_fields = ("saved_at", "save_count")


class AutosaveSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    language = serializers.CharField(max_length=20)
    code = serializers.CharField(allow_blank=True)
    is_primary_language = serializers.BooleanField(default=True)


class HeartbeatSerializer(serializers.Serializer):
    current_question_order = serializers.IntegerField(min_value=1, required=False)
    lockdown_status = serializers.CharField(max_length=30, required=False)
    device_info = serializers.DictField(required=False)
    network_info = serializers.DictField(required=False)


class AnswerDraftSerializer(serializers.ModelSerializer):
    question_id = serializers.IntegerField(source="question.id", read_only=True)
    answer = serializers.JSONField(source="answer_payload", read_only=True)

    class Meta:
        model = AnswerDraft
        fields = ("id", "question_id", "answer", "updated_at")
        read_only_fields = ("id", "question_id", "answer", "updated_at")


class AnswerDraftAutosaveSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    answer = serializers.DictField()
