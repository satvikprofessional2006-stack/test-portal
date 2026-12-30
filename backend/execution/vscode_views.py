"""
VS Code Assessment Workspace API Views.

Endpoints:
  POST /api/v1/execution/vscode/start/
    Body: { "question_id": <int>, "files": { <path>: <content> } }
    Dispatches a Celery task to launch an isolated VS Code container for the student.
    Returns: { "success": true, "session_token": <token>, "status": "starting" }

  GET  /api/v1/execution/vscode/status/
    Query params: ?question_id=<int>
    Returns: { "status": "starting"|"running"|"failed"|"stopped", "port": <port> }

  GET  /api/v1/execution/vscode/files/
    Query params: ?question_id=<int>
    Reads all workspace files the student has written in VS Code.
    Returns: { "files": { <path>: <content> } }

  POST /api/v1/execution/vscode/stop/
    Body: { "question_id": <int> }
    Stops and removes the VS Code container.
"""

import ipaddress
import logging
import re
from django.core.cache import cache
from django.http import HttpResponse
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsStudent
from exams.models import ExamEnrollment, Question
from execution.preview_proxy_views import PreviewProxyAuthentication
from sessions.views import get_active_session
from .vscode_tasks import (
    launch_vscode_container,
    VSCODE_IP_CACHE_KEY,
    VSCODE_PORT_CACHE_KEY,
    VSCODE_STATUS_CACHE_KEY,
    VSCODE_TOKEN_CACHE_KEY,
)

_VSCODE_SESSION_TOKEN_RE = re.compile(r"^exam_(\d+)_q_(\d+)$")
from .vscode_container import (
    read_vscode_workspace_files,
    stop_vscode_container,
)

logger = logging.getLogger(__name__)


def _make_session_token(exam_session_pk: int, question_pk: int) -> str:
    """Deterministic session token for a (exam_session, question) pair."""
    return f"exam_{exam_session_pk}_q_{question_pk}"


def _get_validated_context(request, question_id):
    """
    Validates authentication + exam session ownership.
    Returns (session_token, question, exam_session, error_response).
    """
    if not question_id:
        return None, None, None, Response(
            {"detail": "question_id is required."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        question = Question.objects.select_related("exam").get(pk=question_id)
    except Question.DoesNotExist:
        return None, None, None, Response(
            {"detail": "Question not found."},
            status=status.HTTP_404_NOT_FOUND,
        )

    exam_session = get_active_session(request.user)
    if not exam_session:
        return None, None, None, Response(
            {"detail": "No active exam session found."},
            status=status.HTTP_403_FORBIDDEN,
        )

    if exam_session.enrollment.exam_id != question.exam_id:
        return None, None, None, Response(
            {"detail": "Question does not belong to your active exam."},
            status=status.HTTP_403_FORBIDDEN,
        )

    enrollment = ExamEnrollment.objects.filter(
        student=request.user,
        exam=question.exam,
    ).first()
    if not enrollment:
        return None, None, None, Response(
            {"detail": "Not enrolled in this exam."},
            status=status.HTTP_403_FORBIDDEN,
        )

    session_token = _make_session_token(exam_session.pk, question.pk)
    return session_token, question, exam_session, None


class VSCodeStartView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def post(self, request):
        question_id = request.data.get("question_id")
        initial_files = request.data.get("files") or {}

        session_token, question, exam_session, err = _get_validated_context(request, question_id)
        if err:
            return err

        # Check if already running
        status_key = VSCODE_STATUS_CACHE_KEY.format(session_token=session_token)
        current_status = cache.get(status_key)
        if current_status == "running":
            port = cache.get(VSCODE_PORT_CACHE_KEY.format(session_token=session_token))
            conn_token = cache.get(VSCODE_TOKEN_CACHE_KEY.format(session_token=session_token))
            return Response({
                "success": True,
                "session_token": session_token,
                "status": "running",
                "port": port,
                "connection_token": conn_token,
            })

        if current_status == "starting":
            return Response({
                "success": True,
                "session_token": session_token,
                "status": "starting",
                "port": None,
            })

        # Collect starter files from question config if not provided
        if not initial_files:
            tc = getattr(question, "type_config", None) or {}
            if isinstance(tc, dict):
                starters = tc.get("starter_files", [])
                if isinstance(starters, list):
                    initial_files = {
                        item["path"]: item.get("content", "")
                        for item in starters
                        if isinstance(item, dict) and "path" in item
                    }

        # Dispatch to Celery worker (which has Docker socket access)
        cache.set(status_key, "starting", 30 * 60)  # 30 min TTL
        launch_vscode_container.delay(session_token, initial_files)

        return Response({
            "success": True,
            "session_token": session_token,
            "status": "starting",
            "port": None,
            "message": "VS Code workspace is starting. Poll /vscode/status/ until status is 'running'.",
        }, status=status.HTTP_202_ACCEPTED)


class VSCodeStatusView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        question_id = request.query_params.get("question_id")
        session_token, question, exam_session, err = _get_validated_context(request, question_id)
        if err:
            return err

        status_key = VSCODE_STATUS_CACHE_KEY.format(session_token=session_token)
        port_key = VSCODE_PORT_CACHE_KEY.format(session_token=session_token)

        vscode_status = cache.get(status_key, "stopped")
        port = cache.get(port_key)
        conn_token = cache.get(VSCODE_TOKEN_CACHE_KEY.format(session_token=session_token))

        return Response({
            "status": vscode_status,
            "port": int(port) if port else None,
            "session_token": session_token,
            "connection_token": conn_token if vscode_status == "running" else None,
        })


class VSCodeFilesView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        question_id = request.query_params.get("question_id")
        session_token, question, exam_session, err = _get_validated_context(request, question_id)
        if err:
            return err

        files = read_vscode_workspace_files(session_token)
        return Response({"files": files, "session_token": session_token})


class VSCodeStopView(APIView):
    permission_classes = [IsAuthenticated, IsStudent]

    def post(self, request):
        question_id = request.data.get("question_id")
        session_token, question, exam_session, err = _get_validated_context(request, question_id)
        if err:
            return err

        stop_vscode_container(session_token)

        # Clear Redis status/port/connection token
        cache.delete(VSCODE_STATUS_CACHE_KEY.format(session_token=session_token))
        cache.delete(VSCODE_PORT_CACHE_KEY.format(session_token=session_token))
        cache.delete(VSCODE_TOKEN_CACHE_KEY.format(session_token=session_token))

        return Response({"success": True, "status": "stopped", "message": "VS Code workspace stopped."})


class VSCodeAuthCheckView(APIView):
    """
    Internal Nginx auth_request endpoint for /ws-proxy/vscode/<session_token>/.

    Validates:
      1. Authenticated student (JWT via Authorization header, cookie, or ?auth=).
      2. Active, non-expired, non-flagged ExamSession owned by the student.
      3. Strict exam_<session_pk>_q_<question_pk> token binding to active session & exam.
      4. Redis state: status == "running", connection_token present, valid RFC1918 container IP.

    Returns 200 OK with X-Upstream-Target: <ip>:3000 (for Nginx internal use only).
    Never returns connection tokens or upstream metadata in the response body.
    """
    authentication_classes = [PreviewProxyAuthentication]
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        # Nginx passes the original URI via X-Original-URI or explicit ?session_token=
        raw_token = (request.query_params.get("session_token") or "").strip()
        if not raw_token:
            orig_uri = request.META.get("HTTP_X_ORIGINAL_URI", "")
            m_uri = re.search(r"/ws-proxy/vscode/([^/?#]+)", orig_uri)
            if m_uri:
                raw_token = m_uri.group(1)

        match = _VSCODE_SESSION_TOKEN_RE.match(raw_token)
        if not match:
            return HttpResponse(status=404)

        session_pk = int(match.group(1))
        question_pk = int(match.group(2))

        active_session = get_active_session(request.user)
        if not active_session or active_session.is_expired or active_session.is_flagged:
            return HttpResponse(status=403)

        if active_session.pk != session_pk:
            return HttpResponse(status=404)

        if not Question.objects.filter(
            pk=question_pk,
            exam_id=active_session.enrollment.exam_id,
        ).exists():
            return HttpResponse(status=404)

        vscode_status = cache.get(VSCODE_STATUS_CACHE_KEY.format(session_token=raw_token))
        container_ip = cache.get(VSCODE_IP_CACHE_KEY.format(session_token=raw_token))
        conn_token = cache.get(VSCODE_TOKEN_CACHE_KEY.format(session_token=raw_token))

        if vscode_status != "running" or not container_ip or not conn_token:
            return HttpResponse(status=503)

        try:
            ip_obj = ipaddress.ip_address(str(container_ip))
            if not ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast:
                logger.warning("Rejected non-private VS Code upstream IP %s for %s", container_ip, raw_token)
                return HttpResponse(status=503)
        except ValueError:
            return HttpResponse(status=503)

        resp = HttpResponse(status=200)
        resp["X-Upstream-Target"] = f"{ip_obj}:3000"
        return resp
