import hashlib
import logging
import secrets
import time
from datetime import timedelta

from django.core.cache import cache
from django.db import models, transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import generics, status
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdmin, IsStudent, IsProctorOrAdmin
from config.throttling import DeviceEnrollmentRateThrottle, HeartbeatRateThrottle
from sessions.models import ExamSession
from sessions.views import get_active_session
from .models import (
    SecurityEvent,
    SecurityEventType,
    SecurityEventSeverity,
    DeviceRegistration,
    DeviceRegistrationStatus,
)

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
    throttle_classes = [HeartbeatRateThrottle]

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
        raw_max_violations = getattr(exam, "max_violations", 5)
        max_violations = 5 if raw_max_violations is None else raw_max_violations
        is_violation = event_type in COUNTED_VIOLATIONS

        with transaction.atomic():
            locked_session = ExamSession.objects.select_for_update().get(pk=session.pk)
            if locked_session.status != ExamSession.Status.ACTIVE:
                return Response(
                    {"success": False, "errors": {"detail": "Session is no longer active."}},
                    status=status.HTTP_409_CONFLICT,
                )

            # Debounce: avoid duplicate strike if another violation occurred within 1.2s (e.g. blur + tab_switch together)
            is_duplicate = False
            if is_violation:
                cutoff = timezone.now() - timedelta(milliseconds=1200)
                is_duplicate = SecurityEvent.objects.filter(
                    session=locked_session,
                    event_type__in=COUNTED_VIOLATIONS,
                    timestamp__gte=cutoff,
                ).exists()

            if is_violation and not is_duplicate:
                ExamSession.objects.filter(pk=locked_session.pk).update(
                    violation_count=F("violation_count") + 1
                )
                locked_session.refresh_from_db(fields=["violation_count"])

            current_violations = locked_session.violation_count
            max_reached = max_violations > 0 and current_violations >= max_violations

            # Log the security event
            SecurityEvent.log(
                session=locked_session,
                event_type=event_type,
                payload=payload,
                ip_address=request.META.get("REMOTE_ADDR"),
                source="client",
                violation_count=current_violations,
            )

            # If violation limit exceeded: automatically terminate and flag session
            if max_reached:
                reason = f"Exceeded maximum allowed security violations ({current_violations}/{max_violations}) — Last event: {event_type}"
                locked_session.flag_and_submit(reason=reason)

                # Log critical milestone event
                SecurityEvent.log(
                    session=locked_session,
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
            "message": (
                f"Security event recorded. Strike {current_violations} of {max_violations}."
                if (is_violation and max_violations > 0)
                else "Event recorded."
            ),
        }, status=status.HTTP_201_CREATED)


class AdminSecurityEventListView(generics.ListAPIView):
    """
    GET /api/v1/security/events/?session_id=&student_id=&exam_id=&severity=&event_type=
    Admin / Proctor: view and filter security events with full context.
    """
    permission_classes = [IsAuthenticated, IsProctorOrAdmin]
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


class ProctorOverrideTokenGenerateView(APIView):
    """
    POST /api/v1/security/proctor-override/token/
    Called from a proctor or administrator's authenticated session.
    Generates a cryptographically strong, short-lived (5 min), single-use token
    tied specifically to a target ExamSession.
    """
    permission_classes = [IsAuthenticated, IsProctorOrAdmin]

    def post(self, request):
        session_id = request.data.get("session_id")
        reason = request.data.get("reason", "Proctor emergency exit authorization")

        if not session_id:
            return Response(
                {"success": False, "errors": {"session_id": "Target session_id is required."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            session = ExamSession.objects.select_related("enrollment__student").get(pk=session_id)
        except ExamSession.DoesNotExist:
            return Response(
                {"success": False, "errors": {"session_id": "Exam session not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        raw_token = f"OVR-{secrets.token_hex(16).upper()}"
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expires_at = time.time() + 300  # 5 minutes TTL

        token_record = {
            "token_hash": token_hash,
            "session_id": session.pk,
            "proctor_id": request.user.pk,
            "proctor_name": request.user.full_name,
            "proctor_email": request.user.email,
            "reason": reason,
            "created_at": time.time(),
            "expires_at": expires_at,
            "used": False,
        }
        cache.set(f"proctor_token:{token_hash}", token_record, timeout=300)

        logger.info(
            "Proctor %s (%d) issued one-time override token for session %d (student %s). Reason: %s",
            request.user.email, request.user.pk, session.pk, session.enrollment.student.email, reason,
        )

        return Response({
            "success": True,
            "data": {
                "token": raw_token,
                "session_id": session.pk,
                "student_email": session.enrollment.student.email,
                "expires_in_seconds": 300,
                "expires_at": (timezone.now() + timedelta(seconds=300)).isoformat(),
            },
        }, status=status.HTTP_201_CREATED)


class ProctorDirectAuthorizeView(APIView):
    """
    POST /api/v1/security/proctor-override/authorize-session/
    Called directly by a proctor/admin from their device to unlock a student session remotely.
    """
    permission_classes = [IsAuthenticated, IsProctorOrAdmin]

    def post(self, request):
        session_id = request.data.get("session_id")
        reason = request.data.get("reason", "Proctor remote unlock authorized")

        if not session_id:
            return Response(
                {"success": False, "errors": {"session_id": "Target session_id is required."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            session = ExamSession.objects.select_related("enrollment__student").get(pk=session_id)
        except ExamSession.DoesNotExist:
            return Response(
                {"success": False, "errors": {"session_id": "Exam session not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        SecurityEvent.log(
            session=session,
            event_type=SecurityEventType.PROCTOR_OVERRIDE,
            payload={
                "proctor_id": request.user.pk,
                "proctor_name": request.user.full_name,
                "proctor_email": request.user.email,
                "reason": reason,
                "direct_authorization": True,
            },
            ip_address=request.META.get("REMOTE_ADDR"),
            source="server",
            severity=SecurityEventSeverity.HIGH,
        )

        cache.set(f"proctor_direct_unlock:{session.pk}", {
            "authorized": True,
            "proctor_email": request.user.email,
            "proctor_name": request.user.full_name,
            "authorized_at": timezone.now().isoformat(),
        }, timeout=300)

        logger.warning(
            "Proctor %s (%d) directly authorized emergency exit for session %d (student %s). Reason: %s",
            request.user.email, request.user.pk, session.pk, session.enrollment.student.email, reason,
        )

        return Response({
            "success": True,
            "data": {
                "authorized": True,
                "session_id": session.pk,
                "proctor_email": request.user.email,
                "proctor_name": request.user.full_name,
                "timestamp": timezone.now().isoformat(),
            },
        }, status=status.HTTP_200_OK)


class ProctorOverrideView(APIView):
    """
    POST /api/v1/security/proctor-override/
    Requires active student authentication.
    Consumes a single-use override token generated by a proctor, OR checks remote direct unlock.
    Primary proctor password submission from student machine is strictly rejected.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        # PROC-01 Security Invariant: Primary password submission from student machine is strictly rejected
        if "proctor_password" in request.data:
            return Response(
                {
                    "success": False,
                    "errors": {
                        "detail": "Proctor primary password transmission from student terminal is strictly prohibited. Provide a one-time override token generated from the proctor dashboard."
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        override_token = (request.data.get("override_token") or request.data.get("token") or "").strip()

        session = get_active_session(request.user)
        if not session:
            session = ExamSession.objects.filter(enrollment__student=request.user).order_by("-id").first()

        target_session_id = request.data.get("session_id")
        if target_session_id and session and str(session.pk) != str(target_session_id):
            return Response(
                {"success": False, "errors": {"detail": "Target session mismatch."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Check for remote direct unlock by proctor
        if not override_token and session:
            direct_unlock = cache.get(f"proctor_direct_unlock:{session.pk}")
            if direct_unlock:
                cache.delete(f"proctor_direct_unlock:{session.pk}")
                return Response({
                    "success": True,
                    "data": {
                        "authorized": True,
                        "proctor_name": direct_unlock["proctor_name"],
                        "proctor_email": direct_unlock["proctor_email"],
                        "timestamp": direct_unlock["authorized_at"],
                    },
                }, status=status.HTTP_200_OK)

        if not override_token:
            return Response(
                {"success": False, "errors": {"detail": "Override token is required."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        token_hash = hashlib.sha256(override_token.encode("utf-8")).hexdigest()
        token_record = cache.get(f"proctor_token:{token_hash}")

        if not token_record:
            return Response(
                {"success": False, "errors": {"detail": "Invalid or expired proctor override token."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        if token_record.get("used"):
            return Response(
                {"success": False, "errors": {"detail": "Override token has already been used (replay defense)."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        if session and token_record["session_id"] != session.pk:
            return Response(
                {"success": False, "errors": {"detail": "Override token was issued for a different exam session."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        if time.time() > token_record["expires_at"]:
            cache.delete(f"proctor_token:{token_hash}")
            return Response(
                {"success": False, "errors": {"detail": "Override token has expired."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Burn token immediately to prevent replay
        token_record["used"] = True
        cache.delete(f"proctor_token:{token_hash}")

        # Log security audit event
        if session:
            SecurityEvent.log(
                session=session,
                event_type=SecurityEventType.PROCTOR_OVERRIDE,
                payload={
                    "proctor_id": token_record["proctor_id"],
                    "proctor_name": token_record["proctor_name"],
                    "proctor_email": token_record["proctor_email"],
                    "reason": token_record["reason"],
                    "token_hash_prefix": token_hash[:8],
                },
                ip_address=request.META.get("REMOTE_ADDR"),
                source="server",
                severity=SecurityEventSeverity.HIGH,
            )

        logger.warning(
            "Proctor %s (%d) authorized emergency exit via token for student %s (session %s). Reason: %s",
            token_record["proctor_email"], token_record["proctor_id"], request.user.email,
            session.pk if session else "N/A", token_record["reason"],
        )

        return Response({
            "success": True,
            "data": {
                "authorized": True,
                "proctor_name": token_record["proctor_name"],
                "proctor_email": token_record["proctor_email"],
                "timestamp": timezone.now().isoformat(),
            },
        }, status=status.HTTP_200_OK)


class DeviceRegistrationSerializer(serializers.ModelSerializer):
    enrolled_by_email = serializers.EmailField(source="enrolled_by.email", read_only=True)
    revoked_by_email = serializers.EmailField(source="revoked_by.email", read_only=True)

    class Meta:
        model = DeviceRegistration
        fields = (
            "id", "device_id", "public_key", "key_id", "status",
            "label", "model_name", "client_version",
            "enrolled_by", "enrolled_by_email", "enrolled_at",
            "revoked_by", "revoked_by_email", "revoked_at",
            "revocation_reason", "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "enrolled_by", "enrolled_by_email", "enrolled_at",
            "revoked_by", "revoked_by_email", "revoked_at",
            "created_at", "updated_at",
        )
        extra_kwargs = {
            "public_key": {"validators": []},
        }

    def validate_public_key(self, value):
        val = str(value).strip().lower()
        if not val.startswith("04") or len(val) != 130:
            raise serializers.ValidationError("Public key must be a 65-byte uncompressed SECP256R1 hex string (130 characters starting with 04).")
        try:
            bytes.fromhex(val)
        except ValueError:
            raise serializers.ValidationError("Public key must be valid hexadecimal.")
        return val


class DeviceEnrollmentView(APIView):
    """
    POST /api/v1/security/devices/enroll/
    Admin-only endpoint for authorizing and registering a device-bound hardware public key.
    Strictly forbids student self-registration (enforced by IsAdmin permission).
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    throttle_classes = [DeviceEnrollmentRateThrottle]

    def post(self, request):
        serializer = DeviceRegistrationSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        device_id = serializer.validated_data["device_id"]
        public_key = serializer.validated_data["public_key"]
        label = serializer.validated_data.get("label", "")
        model_name = serializer.validated_data.get("model_name", "")
        client_version = serializer.validated_data.get("client_version", "")
        key_id = serializer.validated_data.get("key_id", "mac-device-se-p256")

        # Check if this public key or device_id is already registered
        device, created = DeviceRegistration.objects.get_or_create(
            public_key=public_key,
            defaults={
                "device_id": device_id,
                "key_id": key_id,
                "label": label,
                "model_name": model_name,
                "client_version": client_version,
                "status": DeviceRegistrationStatus.APPROVED,
                "enrolled_by": request.user,
                "enrolled_at": timezone.now(),
            }
        )

        if not created:
            device.device_id = device_id
            device.status = DeviceRegistrationStatus.APPROVED
            device.revoked_at = None
            device.revoked_by = None
            device.revocation_reason = ""
            if label:
                device.label = label
            if model_name:
                device.model_name = model_name
            if client_version:
                device.client_version = client_version
            device.enrolled_by = request.user
            device.enrolled_at = timezone.now()
            device.save()
            msg = "Device re-enrolled and approved successfully."
            resp_status = status.HTTP_200_OK
        else:
            msg = "Device enrolled and approved successfully."
            resp_status = status.HTTP_201_CREATED

        logger.info(
            "Device [%s] enrolled with key %s... by admin %s",
            device.device_id, device.public_key[:16], request.user.email,
        )

        return Response({
            "success": True,
            "message": msg,
            "data": DeviceRegistrationSerializer(device).data,
        }, status=resp_status)


class DeviceListView(generics.ListAPIView):
    """
    GET /api/v1/security/devices/
    List all enrolled devices and their status.
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = DeviceRegistrationSerializer
    queryset = DeviceRegistration.objects.all().order_by("-enrolled_at")


class DeviceRevocationView(APIView):
    """
    POST /api/v1/security/devices/<int:pk>/revoke/ or POST /api/v1/security/devices/revoke/
    Admin-only endpoint for immediately invalidating a compromised device key.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk=None):
        device = None
        if pk:
            device = DeviceRegistration.objects.filter(pk=pk).first()
        else:
            public_key = request.data.get("public_key")
            device_id = request.data.get("device_id")
            if public_key:
                device = DeviceRegistration.objects.filter(public_key__iexact=public_key.strip()).first()
            elif device_id:
                device = DeviceRegistration.objects.filter(device_id=device_id.strip()).first()

        if not device:
            return Response(
                {"success": False, "errors": {"detail": "Device registration record not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        reason = request.data.get("reason", "Revoked by administrator")
        device.revoke(user=request.user, reason=reason)

        logger.warning(
            "Device [%s] revoked by admin %s. Reason: %s",
            device.device_id, request.user.email, reason,
        )

        return Response({
            "success": True,
            "message": "Device key has been revoked. All further lockdown attestations from this device will be rejected.",
            "data": DeviceRegistrationSerializer(device).data,
        }, status=status.HTTP_200_OK)

