"""
Preview HTTP Proxy Views.

Implements the authenticated DRF view for reverse-proxying requests to a student's
isolated Django dev-server container.

Endpoints:
  GET/POST/HEAD/OPTIONS /api/v1/preview/proxy/<session_token>/<path:subpath>
  GET/POST/HEAD/OPTIONS /api/v1/preview/proxy/<session_token>/

Security Invariants:
  1. Authenticated student only (rejects unauthenticated with 401, non-students with 403).
  2. IDOR / Cross-student access rejected with 404 (does NOT leak token existence).
  3. Strict ExamSession match: student must be in the active exam session that owns the preview.
  4. Question match: preview question must belong to the active exam session's exam.
  5. Status checks: container must be RUNNING and not expired.
  6. Stopped/expired previews return controlled 410 Gone responses.
  7. Starting previews return controlled 409 Conflict responses.
  8. Destination is derived ONLY from PreviewSession.container_ip:8000; never client-supplied.
  9. Allowed methods: GET, POST, HEAD, OPTIONS. Others rejected with 405.
"""

import logging
import uuid
from typing import Optional

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import MethodNotAllowed
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, AuthenticationFailed

from accounts.permissions import IsStudent
from exams.models import Question
from execution.models import PreviewSession
from execution.preview_container import stop_preview_container
from execution.preview_proxy import forward_preview_request
from sessions.views import get_active_session

logger = logging.getLogger(__name__)

# Allowed HTTP methods for web preview interaction
_ALLOWED_PROXY_METHODS = {"GET", "POST", "HEAD", "OPTIONS"}


class PreviewProxyAuthentication(JWTAuthentication):
    """
    Secure JWT authentication for preview proxy requests.

    Supports:
      1. Standard 'Authorization: Bearer <token>' header.
      2. Parent-authenticated cookies ('jwt_access_token' or 'access_token').
      3. Query parameter ('auth' or 'token') for browser iframe navigation requests.

    All mechanisms cryptographically validate the JWT signature and expiration
    against the platform's SECRET_KEY before granting authentication.
    """

    def authenticate(self, request):
        # 1. Standard Authorization header
        header = self.get_header(request)
        if header is not None:
            raw_token = self.get_raw_token(header)
            if raw_token is not None:
                validated_token = self.get_validated_token(raw_token)
                return self.get_user(validated_token), validated_token

        # 2. Cookies (sent automatically by the browser in iframe requests)
        raw_token = request.COOKIES.get("jwt_access_token") or request.COOKIES.get("access_token")
        if raw_token:
            try:
                validated_token = self.get_validated_token(raw_token)
                return self.get_user(validated_token), validated_token
            except (InvalidToken, AuthenticationFailed):
                pass

        # 3. Query parameter (fallback for initial iframe src)
        raw_token = request.query_params.get("auth") or request.query_params.get("token")
        if raw_token:
            try:
                validated_token = self.get_validated_token(raw_token)
                return self.get_user(validated_token), validated_token
            except (InvalidToken, AuthenticationFailed):
                pass

        return None


class PreviewProxyView(APIView):
    """
    Secure reverse proxy endpoint for live Django previews.
    """
    authentication_classes = [PreviewProxyAuthentication]
    permission_classes = [IsAuthenticated, IsStudent]
    renderer_classes = [JSONRenderer]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Enforce method restriction early
        if request.method.upper() not in _ALLOWED_PROXY_METHODS:
            raise MethodNotAllowed(request.method, detail="Method not allowed for preview proxy.")

    def dispatch(self, request, *args, **kwargs):
        # Override dispatch to handle all allowed methods uniformly
        # without standard DRF serializer parsing overhead for non-API bodies
        if request.method.upper() not in _ALLOWED_PROXY_METHODS:
            resp = HttpResponse(
                b'{"error": "Method not allowed for preview proxy."}',
                status=405,
                content_type="application/json",
            )
            resp["Allow"] = ", ".join(sorted(_ALLOWED_PROXY_METHODS))
            return resp

        return super().dispatch(request, *args, **kwargs)

    def _handle_proxy(self, request, session_token, subpath=""):
        user = request.user

        # ── 1. Validate session_token format ──────────────────────────────────
        try:
            token_uuid = uuid.UUID(str(session_token))
        except (ValueError, AttributeError):
            return HttpResponse(
                b'{"error": "Preview session not found."}',
                status=404,
                content_type="application/json",
            )

        # ── 2. Load PreviewSession by token ───────────────────────────────────
        try:
            preview = PreviewSession.objects.select_related(
                "enrollment__student",
                "enrollment__exam",
                "exam_session",
                "question",
            ).get(token=token_uuid)
        except PreviewSession.DoesNotExist:
            return HttpResponse(
                b'{"error": "Preview session not found."}',
                status=404,
                content_type="application/json",
            )

        # ── 3. Authorization Checks ───────────────────────────────────────────
        # 3a. Reject cross-student access: return 404 to avoid leaking existence
        if preview.enrollment.student_id != user.id:
            return HttpResponse(
                b'{"error": "Preview session not found."}',
                status=404,
                content_type="application/json",
            )

        # 3b. Verify student currently has an active ExamSession
        active_exam_session = get_active_session(user)
        if not active_exam_session:
            return HttpResponse(
                b'{"error": "No active exam session. You must be in an active exam to access preview."}',
                status=403,
                content_type="application/json",
            )

        if active_exam_session.is_expired:
            return HttpResponse(
                b'{"error": "Your exam session has expired."}',
                status=403,
                content_type="application/json",
            )

        # 3c. Preview must belong to the student's CURRENT active exam session
        if preview.exam_session_id != active_exam_session.id:
            return HttpResponse(
                b'{"error": "Preview token does not belong to your current active exam session."}',
                status=403,
                content_type="application/json",
            )

        # 3d. Preview must belong to a question in the current exam
        active_exam = active_exam_session.enrollment.exam
        question_in_exam = Question.objects.filter(
            pk=preview.question_id,
            exam=active_exam,
        ).exists()
        if not question_in_exam:
            return HttpResponse(
                b'{"error": "Preview question does not belong to your active exam."}',
                status=403,
                content_type="application/json",
            )

        # ── 4. Lifecycle & Expiry Verification ────────────────────────────────
        # Check wall-clock expiration
        if preview.is_expired_by_wall_clock or preview.status == PreviewSession.Status.EXPIRED:
            if preview.status != PreviewSession.Status.EXPIRED:
                try:
                    stop_preview_container(preview, expired=True)
                except Exception as exc:
                    logger.warning("Error stopping expired preview %s: %s", preview.token, exc)
            return HttpResponse(
                b'{"error": "Preview session has expired.", "status": "expired"}',
                status=410,
                content_type="application/json",
            )

        # Check container status
        if preview.status == PreviewSession.Status.STARTING:
            return HttpResponse(
                b'{"error": "Preview container is still starting. Please wait for readiness.", "status": "starting"}',
                status=409,
                content_type="application/json",
            )

        if preview.status in [PreviewSession.Status.STOPPING, PreviewSession.Status.STOPPED]:
            return HttpResponse(
                b'{"error": "Preview container has been stopped.", "status": "stopped"}',
                status=410,
                content_type="application/json",
            )

        if preview.status == PreviewSession.Status.FAILED:
            return HttpResponse(
                b'{"error": "Preview container failed to run.", "status": "failed"}',
                status=503,
                content_type="application/json",
            )

        if preview.status != PreviewSession.Status.RUNNING:
            return HttpResponse(
                b'{"error": "Preview container is not available.", "status": "unavailable"}',
                status=503,
                content_type="application/json",
            )

        # Verify container IP is assigned
        if not preview.container_ip:
            return HttpResponse(
                b'{"error": "Preview container IP is not available.", "status": "unavailable"}',
                status=503,
                content_type="application/json",
            )

        # ── 5. Heartbeat update ───────────────────────────────────────────────
        preview.touch()

        # ── 6. Forward Request to Container ───────────────────────────────────
        return forward_preview_request(
            preview_session=preview,
            request=request,
            subpath=subpath,
        )

    def get(self, request, session_token, subpath=""):
        return self._handle_proxy(request, session_token, subpath)

    def post(self, request, session_token, subpath=""):
        return self._handle_proxy(request, session_token, subpath)

    def head(self, request, session_token, subpath=""):
        return self._handle_proxy(request, session_token, subpath)

    def options(self, request, session_token, subpath=""):
        return self._handle_proxy(request, session_token, subpath)
