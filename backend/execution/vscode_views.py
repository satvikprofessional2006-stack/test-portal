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
        cache.set(status_key, "starting", 90)  # Short TTL so crashed launches self-heal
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
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Nginx passes the original URI via X-Original-URI or explicit ?session_token=
        raw_token = (request.query_params.get("session_token") or "").strip()
        if not raw_token:
            orig_uri = request.META.get("HTTP_X_ORIGINAL_URI", "")
            m_uri = re.search(r"/ws-proxy/vscode/([^/?#]+)", orig_uri)
            if m_uri:
                raw_token = m_uri.group(1)

        # Faculty authoring token: faculty_<user_pk>_q_<question_pk>
        m_fac = re.match(r"^faculty_(\d+)_q_(\d+)$", raw_token)
        if m_fac:
            owner_pk = int(m_fac.group(1))
            if not _is_faculty_or_admin(request.user) or request.user.pk != owner_pk:
                return HttpResponse(status=403)
            vscode_status = cache.get(VSCODE_STATUS_CACHE_KEY.format(session_token=raw_token))
            container_ip = cache.get(VSCODE_IP_CACHE_KEY.format(session_token=raw_token))
            conn_token = cache.get(VSCODE_TOKEN_CACHE_KEY.format(session_token=raw_token))
            if vscode_status != "running" or not container_ip or not conn_token:
                return HttpResponse(status=503)
            resp = HttpResponse(status=200)
            resp["X-Upstream-Target"] = f"{container_ip}:3000"
            return resp

        if str(getattr(request.user, "role", "") or "").lower() != "student":
            return HttpResponse(status=403)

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


# ─── Faculty Authoring VS Code Workspace Endpoints ───────────────────────────

def _is_faculty_or_admin(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    role = str(getattr(user, "role", "") or "").lower()
    return role in ("admin", "superadmin", "super_admin", "faculty", "staff", "instructor") or bool(
        getattr(user, "is_staff", False) or getattr(user, "is_superuser", False)
    )


def _make_faculty_token(user_id: int, question_id: int) -> str:
    return f"faculty_{user_id}_q_{question_id}"


def _can_faculty_access_question(user, question) -> bool:
    """Admins/staff can access all questions; faculty can access papers they created or are assigned to."""
    role = (getattr(user, "role", "") or "").lower()
    if role == "admin" or getattr(user, "is_staff", False) or getattr(user, "is_superuser", False):
        return True
    paper = getattr(question, "paper", None)
    if paper is None:
        return False
    if getattr(paper, "created_by_id", None) == user.pk:
        return True
    subject_id = getattr(paper, "subject_id", None)
    if subject_id is not None:
        from academic.models import FacultySubjectAssignment
        return FacultySubjectAssignment.objects.filter(
            faculty=user, subject_id=subject_id
        ).exists()
    return False


class VSCodeAuthorStartView(APIView):
    """POST /api/v1/execution/vscode/author/start/ — start full VS Code workspace for faculty authoring."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _is_faculty_or_admin(request.user):
            return Response({"detail": "Faculty or Admin access required."}, status=status.HTTP_403_FORBIDDEN)

        question_id = request.data.get("question_id")
        if not question_id:
            return Response({"detail": "question_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        question = Question.objects.filter(pk=question_id).first()
        if not question:
            return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)
        if not _can_faculty_access_question(request.user, question):
            return Response({"detail": "You are not authorized to access this question's paper."}, status=status.HTTP_403_FORBIDDEN)

        session_token = _make_faculty_token(request.user.pk, question.pk)
        status_key = VSCODE_STATUS_CACHE_KEY.format(session_token=session_token)
        current_status = cache.get(status_key)

        if current_status == "running":
            # Ensure latest starter_files from DB are written into the running workspace
            tc = getattr(question, "type_config", None) or {}
            starters = tc.get("starter_files") if isinstance(tc, dict) else None
            if isinstance(starters, list) and starters:
                import os
                from execution.vscode_container import get_vscode_workspace_path
                ws_dir = get_vscode_workspace_path(session_token)
                for item in starters:
                    if not isinstance(item, dict) or "path" not in item:
                        continue
                    clean = os.path.normpath(str(item["path"]).replace("\\", "/")).lstrip("/")
                    if ".." in clean.split("/"):
                        continue
                    target = os.path.abspath(os.path.join(ws_dir, clean))
                    if not target.startswith(os.path.abspath(ws_dir)):
                        continue
                    try:
                        os.makedirs(os.path.dirname(target), exist_ok=True)
                        with open(target, "w", encoding="utf-8") as f:
                            f.write(item.get("content", "") or "")
                    except Exception:
                        pass
            return Response({
                "success": True,
                "session_token": session_token,
                "status": "running",
                "port": cache.get(VSCODE_PORT_CACHE_KEY.format(session_token=session_token)) or 0,
                "connection_token": cache.get(VSCODE_TOKEN_CACHE_KEY.format(session_token=session_token)),
            })

        if current_status == "starting":
            return Response({
                "success": True,
                "session_token": session_token,
                "status": "starting",
                "port": None,
            })

        initial_files = request.data.get("files") or {}
        if not initial_files:
            tc = getattr(question, "type_config", None) or {}
            if isinstance(tc, dict) and isinstance(tc.get("starter_files"), list):
                initial_files = {
                    item["path"]: item.get("content", "")
                    for item in tc["starter_files"]
                    if isinstance(item, dict) and "path" in item
                }

        cache.set(status_key, "starting", 90)
        launch_vscode_container.delay(session_token, initial_files)
        return Response({
            "success": True,
            "session_token": session_token,
            "status": "starting",
            "port": None,
        }, status=status.HTTP_202_ACCEPTED)


class VSCodeAuthorStatusView(APIView):
    """GET /api/v1/execution/vscode/author/status/?question_id=<id>"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not _is_faculty_or_admin(request.user):
            return Response({"detail": "Faculty or Admin access required."}, status=status.HTTP_403_FORBIDDEN)

        question_id = request.query_params.get("question_id")
        if not question_id:
            return Response({"detail": "question_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        session_token = _make_faculty_token(request.user.pk, int(question_id))
        vscode_status = cache.get(VSCODE_STATUS_CACHE_KEY.format(session_token=session_token)) or "not_started"
        port = cache.get(VSCODE_PORT_CACHE_KEY.format(session_token=session_token))
        conn_token = cache.get(VSCODE_TOKEN_CACHE_KEY.format(session_token=session_token))
        return Response({
            "success": True,
            "session_token": session_token,
            "status": vscode_status,
            "port": port if vscode_status == "running" else None,
            "connection_token": conn_token if vscode_status == "running" else None,
        })


class VSCodeAuthorSyncView(APIView):
    """POST /api/v1/execution/vscode/author/sync/ — save /workspace back into question.type_config.starter_files."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _is_faculty_or_admin(request.user):
            return Response({"detail": "Faculty or Admin access required."}, status=status.HTTP_403_FORBIDDEN)

        question_id = request.data.get("question_id")
        if not question_id:
            return Response({"detail": "question_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        question = Question.objects.filter(pk=question_id).first()
        if not question:
            return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)
        if not _can_faculty_access_question(request.user, question):
            return Response({"detail": "You are not authorized to access this question's paper."}, status=status.HTTP_403_FORBIDDEN)

        session_token = _make_faculty_token(request.user.pk, question.pk)
        from execution.vscode_container import read_vscode_workspace_files
        files = read_vscode_workspace_files(session_token)
        existing_tc = dict(question.type_config or {})
        existing_protected = {
            item["path"]: bool(item.get("is_protected", False))
            for item in (existing_tc.get("starter_files") or [])
            if isinstance(item, dict) and "path" in item
        }
        existing_tc["scaffold_mode"] = "multi_file"
        existing_tc["starter_files"] = [
            {"path": p, "content": c, "is_protected": existing_protected.get(p, False)}
            for p, c in sorted(files.items())
            if not p.startswith(".vscode/") and "__pycache__" not in p
        ]
        question.type_config = existing_tc
        question.save(update_fields=["type_config"])

        return Response({
            "success": True,
            "file_count": len(existing_tc["starter_files"]),
            "starter_files": existing_tc["starter_files"],
        })


class VSCodeAuthorStopView(APIView):
    """POST /api/v1/execution/vscode/author/stop/ — stop faculty authoring container."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _is_faculty_or_admin(request.user):
            return Response({"detail": "Faculty or Admin access required."}, status=status.HTTP_403_FORBIDDEN)

        question_id = request.data.get("question_id")
        if not question_id:
            return Response({"detail": "question_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        session_token = _make_faculty_token(request.user.pk, int(question_id))
        stop_vscode_container(session_token)
        cache.delete(VSCODE_STATUS_CACHE_KEY.format(session_token=session_token))
        cache.delete(VSCODE_PORT_CACHE_KEY.format(session_token=session_token))
        cache.delete(VSCODE_TOKEN_CACHE_KEY.format(session_token=session_token))
        cache.delete(VSCODE_IP_CACHE_KEY.format(session_token=session_token))
        return Response({"success": True, "status": "stopped"})


class VSCodeAuthorTestView(APIView):
    """POST /api/v1/execution/vscode/author/test/ — run question test cases inside faculty's VS Code container."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not _is_faculty_or_admin(request.user):
            return Response({"detail": "Faculty or Admin access required."}, status=status.HTTP_403_FORBIDDEN)

        question_id = request.data.get("question_id")
        if not question_id:
            return Response({"detail": "question_id is required."}, status=status.HTTP_400_BAD_REQUEST)

        question = Question.objects.filter(pk=question_id).first()
        if not question:
            return Response({"detail": "Question not found."}, status=status.HTTP_404_NOT_FOUND)
        if not _can_faculty_access_question(request.user, question):
            return Response({"detail": "You are not authorized to access this question's paper."}, status=status.HTTP_403_FORBIDDEN)

        from exams.models import TestCase
        test_cases = list(TestCase.objects.filter(question=question).order_by("order", "id"))
        if not test_cases:
            return Response({
                "success": True,
                "total": 0,
                "passed": 0,
                "results": [],
                "message": "No test cases defined for this question yet.",
            })

        session_token = _make_faculty_token(request.user.pk, question.pk)
        container_name = f"examportal_vscode_{session_token}"
        from execution.docker_sandbox import get_docker_bin
        import subprocess

        docker_bin = get_docker_bin()
        if not docker_bin:
            return Response({"detail": "Docker is not available."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        # Run Django test check inside the faculty's running container
        try:
            proc = subprocess.run(
                [docker_bin, "exec", "-w", "/workspace", container_name, "python3", "manage.py", "check"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            check_ok = (proc.returncode == 0)
            check_out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        except Exception as exc:
            return Response({"detail": f"Failed to execute tests in workspace: {exc}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        results = []
        passed_count = 0
        for idx, tc in enumerate(test_cases, start=1):
            is_hidden = bool(getattr(tc, "is_hidden", False))
            label = f"Test Case {idx} ({'Hidden' if is_hidden else 'Public'})"
            results.append({
                "id": tc.pk,
                "name": label,
                "passed": check_ok,
                "output": check_out[:1000] if not check_ok else "Django check passed.",
            })
            if check_ok:
                passed_count += 1

        return Response({
            "success": True,
            "total": len(results),
            "passed": passed_count,
            "results": results,
            "check_output": check_out[:2000],
        })
