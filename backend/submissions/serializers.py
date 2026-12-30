"""Submissions serializers."""

from rest_framework import serializers
from .models import Submission, SubmissionResult, RunRequest, SubmissionVerdict


class RunCodeSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    language = serializers.CharField(max_length=20)
    code = serializers.CharField()
    stdin = serializers.CharField(allow_blank=True, default="")


class SubmitCodeSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    language = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    code = serializers.CharField(required=False, allow_blank=True, default="")
    answer = serializers.JSONField(required=False)
    idempotency_key = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")


class SubmissionResultSerializer(serializers.ModelSerializer):
    """Per-test-case result — redacts stdout and stderr for hidden test cases to prevent stdin echo leakage."""
    test_case_order = serializers.IntegerField(source="test_case.order", read_only=True)
    status = serializers.CharField(source="verdict", read_only=True)

    class Meta:
        model = SubmissionResult
        fields = ("id", "test_case_order", "status", "verdict", "time_ms", "memory_mb", "stdout", "stderr", "output_matched")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.test_case and instance.test_case.is_hidden:
            data["stdout"] = ""
            data["stderr"] = ""
        return data


class AdminSubmissionResultSerializer(serializers.ModelSerializer):
    """Admin per-test-case result — includes full stdout, stderr, and test_case identity."""
    test_case_order = serializers.IntegerField(source="test_case.order", read_only=True)
    status = serializers.CharField(source="verdict", read_only=True)

    class Meta:
        model = SubmissionResult
        fields = ("id", "test_case", "test_case_order", "status", "verdict", "time_ms", "memory_mb", "stdout", "stderr", "output_matched")


class SubmissionSerializer(serializers.ModelSerializer):
    """Student-facing submission detail with deterministic live test-case progress."""
    test_results = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = (
            "id", "question", "language", "submitted_at",
            "verdict", "score", "passed_test_cases", "total_test_cases",
            "compiler_output", "judged_at", "test_results",
        )
        read_only_fields = fields

    def get_test_results(self, obj):
        # Fetch question's test cases in deterministic display order
        test_cases = list(obj.question.test_cases.all().order_by("order"))
        existing_results = {
            r.test_case_id: r
            for r in obj.test_results.select_related("test_case").all()
        }

        output = []
        for idx, tc in enumerate(test_cases):
            res = existing_results.get(tc.id)
            if res:
                output.append({
                    "id": res.id,
                    "test_case_order": tc.order,
                    "order": tc.order,
                    "verdict": res.verdict,
                    "status": res.verdict,
                    "time_ms": res.time_ms,
                    "memory_mb": float(res.memory_mb) if res.memory_mb is not None else None,
                    "output_matched": res.output_matched,
                    # Strict security invariant: hidden stdout/stderr redacted
                    "stdout": "" if tc.is_hidden else res.stdout,
                    "stderr": "" if tc.is_hidden else res.stderr,
                })
            else:
                # Test case is still in progress or waiting
                status_val = "running" if obj.verdict == SubmissionVerdict.RUNNING else "pending"
                output.append({
                    "id": None,
                    "test_case_order": tc.order,
                    "order": tc.order,
                    "verdict": status_val,
                    "status": status_val,
                    "time_ms": None,
                    "memory_mb": None,
                    "output_matched": None,
                    "stdout": "",
                    "stderr": "",
                })
        return output


class RunRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = RunRequest
        fields = (
            "id", "language", "verdict", "stdout", "stderr",
            "compiler_output", "exit_code", "time_ms", "requested_at", "completed_at",
        )
        read_only_fields = fields


class AdminSubmissionSerializer(serializers.ModelSerializer):
    """Admin view — includes student identity and full unredacted results."""
    test_results = AdminSubmissionResultSerializer(many=True, read_only=True)
    student_email = serializers.EmailField(source="session.enrollment.student.email", read_only=True)
    student_name = serializers.CharField(source="session.enrollment.student.full_name", read_only=True)

    class Meta:
        model = Submission
        fields = (
            "id", "student_email", "student_name",
            "question", "language", "code", "submitted_at",
            "verdict", "score", "passed_test_cases", "total_test_cases",
            "compiler_output", "judged_at", "worker_id", "test_results",
        )
        read_only_fields = fields
