"""Security views — event logging and admin review."""

import logging
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import serializers

from accounts.permissions import IsAdmin, IsStudent
from sessions.views import get_active_session
from .models import SecurityEvent, SecurityEventType

from datetime import timedelta
from django.db import models
from django.utils import timezone
from .models import SecurityEvent, SecurityEventType, SecurityEventSeverity

logger = logging.getLogger(__name__)

# Events that count towards the student's violation strikes
COUNTED_VIOLATIONS = {
    SecurityEventType.TAB_SWITCH,
    SecurityEventType.WINDOW_BLUR,
    SecurityEventType.FULLSCREEN_EXIT,
    SecurityEventType.COPY_DETECTED,
    SecurityEventType.PASTE_DETECTED,
    SecurityEventType.CUT_DETECTED,
    SecurityEventType.CONTEXT_MENU,
    SecurityEventType.DEVTOOLS_SHORTCUT,
    SecurityEventType.SCREENSHOT_SHORTCUT,
}


class SecurityEventSerializer(serializers.ModelSerializer):
    attempt_id = serializers.IntegerField(source="session_id", read_only=True)
    student_id = serializers.SerializerMethodField()
    student_name = serializers.SerializerMethodField()
    student_email = serializers.SerializerMethodField()
    exam_id = serializers.SerializerMethodField()
    exam_title = serializers.SerializerMethodField()

    class Meta:
        model = SecurityEvent
        fields = (
            "id", "session", "attempt_id",
            "student_id", "student_name", "student_email",
            "exam_id", "exam_title",
            "event_type", "severity", "violation_count",
            "payload", "timestamp", "ip_address", "source",
        )
        read_only_fields = fields

    def get_student_id(self, obj):
        if obj.student_id:
            return obj.student_id
        if hasattr(obj.session, "enrollment"):
            return obj.session.enrollment.student_id
        return None

    def get_student_name(self, obj):
        if obj.student:
            return obj.student.full_name
        if hasattr(obj.session, "enrollment") and obj.session.enrollment.student:
            return obj.session.enrollment.student.full_name
        return "Unknown"

    def get_student_email(self, obj):
        if obj.student:
            return obj.student.email
        if hasattr(obj.session, "enrollment") and obj.session.enrollment.student:
            return obj.session.enrollment.student.email
        return ""

    def get_exam_id(self, obj):
        if obj.exam_id:
            return obj.exam_id
        if hasattr(obj.session, "enrollment"):
            return obj.session.enrollment.exam_id
        return None

    def get_exam_title(self, obj):
        if obj.exam:
            return obj.exam.title
        if hasattr(obj.session, "enrollment") and obj.session.enrollment.exam:
            return obj.session.enrollment.exam.title
        return ""


class LogSecurityEventView(APIView):
    """
    POST /api/v1/security/events/
    Students report browser-detected events (tab switch, window blur, fullscreen exit, etc.)
    Server-authoritatively manages violation strikes and auto-submits when limit is reached.
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def post(self, request):
        session = get_active_session(request.user)
        if not session:
            return Response(
                {"success": False, "errors": {"detail": "No active session."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        event_type = request.data.get("event_type")
        payload = request.data.get("payload", {})

        valid_types = [choice[0] for choice in SecurityEventType.choices]
        if event_type not in valid_types:
            return Response(
                {"success": False, "errors": {"event_type": f"Invalid event type. Valid: {valid_types}"}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not isinstance(payload, dict):
            payload = {"raw": str(payload)}

        exam = session.enrollment.exam
        max_violations = getattr(exam, "max_violations", 5) or 5
        is_violation = event_type in COUNTED_VIOLATIONS

        # Debounce: avoid duplicate strike if another violation occurred within 1.2s (e.g. blur + tab_switch together)
        is_duplicate = False
        if is_violation:
            cutoff = timezone.now() - timedelta(milliseconds=1200)
            is_duplicate = SecurityEvent.objects.filter(
                session=session,
                event_type__in=COUNTED_VIOLATIONS,
                timestamp__gte=cutoff,
            ).exists()

        if is_violation and not is_duplicate:
            session.violation_count += 1
            session.save(update_fields=["violation_count"])

        current_violations = session.violation_count
        max_reached = current_violations >= max_violations

        # Log the security event
        SecurityEvent.log(
            session=session,
            event_type=event_type,
            payload=payload,
            ip_address=request.META.get("REMOTE_ADDR"),
            source="client",
            violation_count=current_violations,
        )

        # If violation limit exceeded: automatically terminate and flag session
        if max_reached:
            reason = f"Exceeded maximum allowed security violations ({current_violations}/{max_violations}) — Last event: {event_type}"
            session.flag_and_submit(reason=reason)

            # Log critical milestone event
            SecurityEvent.log(
                session=session,
                event_type=SecurityEventType.MAX_VIOLATIONS_REACHED,
                payload={"final_event": event_type, "total_violations": current_violations, "max_violations": max_violations},
                ip_address=request.META.get("REMOTE_ADDR"),
                source="server",
                severity=SecurityEventSeverity.CRITICAL,
                violation_count=current_violations,
            )

            return Response({
                "success": True,
                "violation_count": current_violations,
                "max_violations": max_violations,
                "max_violations_reached": True,
                "action": "auto_submitted",
                "message": f"Violation limit reached ({current_violations}/{max_violations}). Your exam has been automatically submitted and flagged for proctor review.",
            }, status=status.HTTP_200_OK)

        return Response({
            "success": True,
            "violation_count": current_violations,
            "max_violations": max_violations,
            "max_violations_reached": False,
            "is_violation": is_violation,
            "message": f"Security event recorded. Strike {current_violations} of {max_violations}." if is_violation else "Event recorded.",
        }, status=status.HTTP_201_CREATED)


class AdminSecurityEventListView(generics.ListAPIView):
    """
    GET /api/v1/security/events/?session_id=&student_id=&exam_id=&severity=&event_type=
    Admin: view and filter security events with full context.
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = SecurityEventSerializer

    def get_queryset(self):
        qs = SecurityEvent.objects.select_related(
            "session__enrollment__student",
            "session__enrollment__exam",
            "student",
            "exam",
        ).order_by("-timestamp")

        session_id = self.request.query_params.get("session_id")
        if session_id:
            qs = qs.filter(session_id=session_id)

        student_id = self.request.query_params.get("student_id")
        if student_id:
            qs = qs.filter(
                models.Q(student_id=student_id) |
                models.Q(session__enrollment__student_id=student_id)
            )

        exam_id = self.request.query_params.get("exam_id")
        if exam_id:
            qs = qs.filter(
                models.Q(exam_id=exam_id) |
                models.Q(session__enrollment__exam_id=exam_id)
            )

        severity = self.request.query_params.get("severity")
        if severity:
            qs = qs.filter(severity=severity)

        event_type = self.request.query_params.get("event_type")
        if event_type:
            qs = qs.filter(event_type=event_type)

        return qs
