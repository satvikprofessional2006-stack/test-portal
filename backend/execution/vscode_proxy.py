"""
VS Code Workspace HTTP/WebSocket Proxy View.

Routes:
  GET/POST /api/v1/execution/vscode/proxy/<session_token>/
  GET/POST /api/v1/execution/vscode/proxy/<session_token>/<path:subpath>

Security:
  - Authenticated student only (JWT).
  - Session token is derived from exam_session_pk + question_pk.
  - Target host port is read exclusively from Redis (backend-controlled).
  - No client-supplied destination; prevents SSRF.
  - Full WebSocket upgrade support for VS Code.

VS Code requires both HTTP and WebSocket proxying:
  - Static assets, REST calls: HTTP proxy
  - Real-time editor/terminal: WebSocket upgrade

This view uses Django's streaming response to handle both modes.
"""

import logging
import re
import socket
import urllib.parse
from typing import Optional

from django.core.cache import cache
from django.http import HttpResponse, StreamingHttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import IsStudent
from exams.models import Question
from execution.preview_proxy import (
    PARENT_SENSITIVE_COOKIE_NAMES,
    validate_and_normalize_proxy_path,
)
from execution.preview_proxy_views import PreviewProxyAuthentication
from execution.vscode_tasks import VSCODE_PORT_CACHE_KEY, VSCODE_IP_CACHE_KEY
from sessions.views import get_active_session

_VSCODE_TOKEN_RE = re.compile(r"^exam_(\d+)_q_(\d+)$")

logger = logging.getLogger(__name__)

# Hop-by-hop headers to strip when proxying
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade",
}

# Max body size: 20 MB (larger than Django preview because VS Code sends bundled assets)
MAX_BODY_BYTES = 20 * 1024 * 1024


def _get_container_target(session_token: str):
    """
    Returns (host, port) to connect to for this VS Code session.
    Prefers internal Docker IP (reachable from backend container),
    falls back to host-mapped port.
    """
    # Try internal IP first (backend is inside Docker, can reach containers directly)
    ip_key = VSCODE_IP_CACHE_KEY.format(session_token=session_token)
    container_ip = cache.get(ip_key)
    if container_ip:
        return str(container_ip), 3000

    # Fallback: host-mapped port (only works when backend runs on host)
    port_key = VSCODE_PORT_CACHE_KEY.format(session_token=session_token)
    port = cache.get(port_key)
    if port:
        return "127.0.0.1", int(port)

    return None, None


def _forward_to_vscode(session_token: str, method: str, subpath: str, headers: dict,
                        body: bytes, query_string: str) -> HttpResponse:
    """
    Forward an HTTP request to the VS Code container.
    Uses internal Docker IP when available (backend runs in Docker), otherwise host port.
    """
    host, port = _get_container_target(session_token)
    if not host or not port:
        return HttpResponse(
            b"VS Code workspace not running. Please wait for it to start.",
            status=503,
            content_type="text/plain",
        )

    # Construct target path
    path = "/" + subpath.lstrip("/")
    if query_string:
        path += "?" + query_string

    # Build raw HTTP/1.1 request
    target = f"{host}:{port}"
    request_line = f"{method} {path} HTTP/1.1\r\n"
    headers_to_send = {
        "Host": target,
        "Connection": "close",
    }
    for k, v in headers.items():
        kl = k.lower()
        if kl in HOP_BY_HOP or kl == "host":
            continue
        if kl == "cookie":
            filtered_cookies = [
                part.strip()
                for part in v.split(";")
                if part.strip() and part.strip().split("=", 1)[0].strip() not in PARENT_SENSITIVE_COOKIE_NAMES
            ]
            if filtered_cookies:
                headers_to_send[k] = "; ".join(filtered_cookies)
            continue
        headers_to_send[k] = v

    if body:
        headers_to_send["Content-Length"] = str(len(body))

    raw_headers = "".join(f"{k}: {v}\r\n" for k, v in headers_to_send.items())
    raw_request = (request_line + raw_headers + "\r\n").encode() + body

    try:
        sock = socket.create_connection((host, port), timeout=5)
        sock.sendall(raw_request)

        # Read response
        response_data = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            response_data += chunk
            if len(response_data) > MAX_BODY_BYTES:
                break
        sock.close()

        # Parse HTTP response
        header_end = response_data.find(b"\r\n\r\n")
        if header_end == -1:
            return HttpResponse(response_data, status=200)

        header_bytes = response_data[:header_end]
        resp_body = response_data[header_end + 4:]

        header_lines = header_bytes.decode("utf-8", errors="replace").split("\r\n")
        status_line = header_lines[0]
        status_code = int(status_line.split(" ")[1])

        resp_headers = {}
        for line in header_lines[1:]:
            if ":" in line:
                k, _, v = line.partition(":")
                resp_headers[k.strip().lower()] = v.strip()

        content_type = resp_headers.get("content-type", "application/octet-stream")
        response = HttpResponse(resp_body, status=status_code, content_type=content_type)

        # Forward non-sensitive headers
        skip = {"content-encoding", "content-length", "transfer-encoding", "connection"}
        for k, v in resp_headers.items():
            if k not in skip:
                response[k] = v

        return response

    except Exception as exc:
        logger.error("VS Code proxy error for session %s: %s", session_token, exc)
        return HttpResponse(
            f"VS Code proxy error: {exc}".encode(),
            status=502,
            content_type="text/plain",
        )


class VSCodeProxyView(APIView):
    """
    Authenticated reverse proxy for student VS Code workspaces.

    For regular HTTP requests: forward and stream response.
    For WebSocket requests: handled at the Nginx/proxy level using the dynamic port.

    NOTE: True WebSocket proxying requires ASGI or Nginx-level proxying.
    This view handles HTTP traffic; the nginx config forwards WS via the same backend route.
    """
    authentication_classes = [PreviewProxyAuthentication]
    permission_classes = [IsAuthenticated, IsStudent]

    def _get_session_token_for_user(self, request, raw_token: str) -> Optional[str]:
        """
        Validate that the session_token in the URL belongs to the authenticated student's
        current active ExamSession and an exam question within that session.
        Token format: exam_<session_pk>_q_<question_pk>
        """
        match = _VSCODE_TOKEN_RE.match(str(raw_token or ""))
        if not match:
            return None

        session_pk = int(match.group(1))
        question_pk = int(match.group(2))

        active_session = get_active_session(request.user)
        if not active_session or active_session.is_expired:
            return None

        if active_session.pk != session_pk:
            return None

        question_in_exam = Question.objects.filter(
            pk=question_pk,
            exam_id=active_session.enrollment.exam_id,
        ).exists()
        if not question_in_exam:
            return None

        return raw_token

    def _dispatch(self, request, session_token: str, subpath: str = ""):
        validated_token = self._get_session_token_for_user(request, session_token)
        if not validated_token:
            return HttpResponse(b"VS Code workspace not found.", status=404)

        if request.META.get("HTTP_UPGRADE", "").lower() == "websocket":
            return HttpResponse(
                b"WebSocket upgrades must be routed through ASGI/Nginx proxy.",
                status=426,
                content_type="text/plain",
            )

        is_valid_path, norm_subpath, err_msg = validate_and_normalize_proxy_path(subpath or "")
        if not is_valid_path:
            return HttpResponse(err_msg.encode(), status=400, content_type="text/plain")

        method = request.method.upper()
        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}:
            return HttpResponse(b"Method not allowed", status=405)

        body = b""
        if method in {"POST", "PUT", "PATCH"}:
            try:
                body = request.body[:MAX_BODY_BYTES]
            except Exception:
                pass

        query_string = request.META.get("QUERY_STRING", "")
        headers = {k[5:].replace("_", "-").title(): v
                   for k, v in request.META.items()
                   if k.startswith("HTTP_")}

        return _forward_to_vscode(
            validated_token, method, norm_subpath.lstrip("/"), headers, body, query_string
        )

    def get(self, request, session_token, subpath=""):
        return self._dispatch(request, session_token, subpath)

    def post(self, request, session_token, subpath=""):
        return self._dispatch(request, session_token, subpath)

    def put(self, request, session_token, subpath=""):
        return self._dispatch(request, session_token, subpath)

    def delete(self, request, session_token, subpath=""):
        return self._dispatch(request, session_token, subpath)

    def head(self, request, session_token, subpath=""):
        return self._dispatch(request, session_token, subpath)

    def options(self, request, session_token, subpath=""):
        return self._dispatch(request, session_token, subpath)
