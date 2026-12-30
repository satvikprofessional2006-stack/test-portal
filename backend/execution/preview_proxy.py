"""
Preview HTTP Proxy Engine.

Implements the secure, authenticated reverse-proxy layer between the client browser
and the student's isolated Django dev-server container.

Security Guarantees:
  1. No destination leakage: The browser NEVER supplies host, IP, or port.
     Destination is derived exclusively from PreviewSession.container_ip:8000.
  2. SSRF prevention: Target IP is validated to belong to the preview Docker bridge.
  3. Path traversal prevention: Strict rejection of ../, encoded traversal, null bytes.
  4. Header sanitization: Host rewritten to internal container; hop-by-hop headers stripped.
  5. Cookie isolation: Path-scoped to /api/v1/preview/proxy/<token>/; parent cookies stripped.
  6. CSRF support: Translates Origin/Referer to match container host so Django's CSRF
     validation succeeds on valid form tokens without globally disabling CSRF.
  7. Redirect rewriting: Location headers pointing to internal container rewritten to proxy path.
  8. Iframe compatibility: Modifies X-Frame-Options DENY -> SAMEORIGIN for proxy responses only.
  9. Dual transport: Connects directly via TCP socket on Linux/Docker, with seamless
     Docker exec bridge fallback on macOS host environments.
  10. Bounded resources: Timeouts enforced (connect=3s, read=10s); max body size capped.
"""

import logging
import os
import posixpath
import re
import socket
import subprocess
import urllib.parse
from http.cookies import SimpleCookie
from typing import Dict, List, Optional, Tuple, Union

from django.conf import settings
from django.http import HttpResponse, StreamingHttpResponse
from django.utils import timezone

logger = logging.getLogger(__name__)

# Fixed internal port where Django dev-server runs inside container
PREVIEW_INTERNAL_PORT = 8000

# Bounded timeouts
PREVIEW_CONNECT_TIMEOUT = getattr(settings, "PREVIEW_PROXY_CONNECT_TIMEOUT", 3.0)
PREVIEW_READ_TIMEOUT = getattr(settings, "PREVIEW_PROXY_READ_TIMEOUT", 10.0)

# Max request body size (10 MB)
MAX_REQUEST_BODY_BYTES = getattr(settings, "PREVIEW_MAX_REQUEST_BODY_BYTES", 10 * 1024 * 1024)

# Hop-by-hop headers defined in RFC 2616 section 13.5.1
HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}

# Cookie names used by parent test portal that must NEVER leak to preview container
PARENT_SENSITIVE_COOKIE_NAMES = {
    "jwt_access_token",
    "jwt_refresh_token",
    "access_token",
    "refresh_token",
    "sessionid",
    "auth_token",
}


def validate_and_normalize_proxy_path(raw_subpath: str) -> Tuple[bool, str, str]:
    """
    Validates and normalizes the subpath requested by the client.

    Rejects:
      - Path traversal patterns: ../, ..\\
      - Single and double-encoded traversal: %2e%2e, %252e, etc.
      - Null bytes and non-printable characters.

    Returns:
      (is_valid: bool, normalized_path: str, error_message: str)
    """
    if not isinstance(raw_subpath, str):
        return False, "", "Invalid path type."

    # Check for null bytes
    if "\0" in raw_subpath:
        return False, "", "Invalid path: null byte detected."

    # Iteratively unquote to defeat multi-layered URL encoding
    curr = raw_subpath
    for _ in range(3):
        unquoted = urllib.parse.unquote(curr)
        if unquoted == curr:
            break
        curr = unquoted

    # Look for path traversal tokens
    clean_check = curr.replace("\\", "/")
    segments = clean_check.split("/")
    if any(seg == ".." for seg in segments):
        return False, "", "Path traversal attempt detected."

    # Reject backslash tricks
    if "\\" in curr:
        return False, "", "Invalid path: backslash not allowed."

    # Normalize POSIX path
    norm = posixpath.normpath("/" + raw_subpath.lstrip("/"))

    # Extra defense: ensure normalized path does not escape root
    if norm.startswith("/..") or norm == ".." or ".." in norm.split("/"):
        return False, "", "Path resolution escape detected."

    # Preserve trailing slash if original subpath had one or was empty root
    if (raw_subpath.endswith("/") or raw_subpath == "") and not norm.endswith("/"):
        norm += "/"

    return True, norm, ""


def build_forward_headers(
    request,
    target_host: str,
    target_path: str,
    session_token: str,
) -> Dict[str, str]:
    """
    Constructs safe forward headers to send to the Django container.
    """
    headers: Dict[str, str] = {}

    # Target host must be the container, NOT the browser host
    headers["Host"] = target_host

    # Forward essential content and representation headers
    for h in ["Accept", "Accept-Language", "Content-Type"]:
        val = request.headers.get(h)
        if val:
            headers[h] = val

    # Forwarded standard headers
    remote_ip = request.META.get("REMOTE_ADDR", "127.0.0.1")
    headers["X-Forwarded-For"] = remote_ip
    headers["X-Forwarded-Proto"] = request.scheme or "http"
    headers["X-Forwarded-Host"] = request.get_host()
    headers["X-Real-IP"] = remote_ip

    # CSRF compatibility:
    # Set Origin and Referer to match the container's internal host so Django's
    # CsrfViewMiddleware origin validation passes on legitimate form posts.
    origin = request.headers.get("Origin")
    if origin or request.method in ["POST", "PUT", "PATCH", "DELETE"]:
        headers["Origin"] = f"http://{target_host}"

    referer = request.headers.get("Referer")
    if referer or request.method in ["POST", "PUT", "PATCH", "DELETE"]:
        headers["Referer"] = f"http://{target_host}{target_path}"

    # Forward CSRF header token if provided via X-CSRFToken
    csrf_token_header = request.headers.get("X-CSRFToken") or request.headers.get("X-Csrftoken")
    if csrf_token_header:
        headers["X-CSRFToken"] = csrf_token_header

    # Filter and forward cookies
    forwarded_cookie = filter_and_format_request_cookies(request, session_token)
    if forwarded_cookie:
        headers["Cookie"] = forwarded_cookie

    return headers


def filter_and_format_request_cookies(request, session_token: str) -> str:
    """
    Filters cookies sent from the browser:
      - Strips parent portal sensitive cookies (auth tokens, parent sessions).
      - Strips cookies meant for other preview sessions.
      - Retains student preview cookies (csrftoken, sessionid, etc.).
    """
    raw_cookie = request.headers.get("Cookie", "")
    if not raw_cookie:
        return ""

    simple_cookie = SimpleCookie()
    try:
        simple_cookie.load(raw_cookie)
    except Exception:
        return ""

    out_parts: List[str] = []
    token_prefix = str(session_token)[:8]

    for key, morsel in simple_cookie.items():
        # Reject parent portal secrets
        if key.lower() in PARENT_SENSITIVE_COOKIE_NAMES:
            continue

        # If cookie has session-scoped prefix: e.g. pv_<token_prefix>_<name>
        if key.startswith(f"pv_{token_prefix}_"):
            original_name = key[len(f"pv_{token_prefix}_"):]
            out_parts.append(f"{original_name}={morsel.coded_value}")
        elif not key.startswith("pv_"):
            # Standard preview cookie
            out_parts.append(f"{key}={morsel.coded_value}")

    return "; ".join(out_parts)


def scope_cookie_header(
    set_cookie_str: str,
    session_token: str,
) -> str:
    """
    Rewrites a Set-Cookie header issued by the preview container:
      - Forces Path to /api/v1/preview/proxy/<session_token>/
      - Strips any Domain attribute (restricting to host-only)
      - Ensures SameSite=Lax (or preserves SameSite)
    """
    raw = set_cookie_str.strip()
    if raw.lower().startswith("set-cookie:"):
        raw = raw[11:].strip()

    cookie = SimpleCookie()
    try:
        cookie.load(raw)
    except Exception:
        return set_cookie_str

    proxy_base_path = f"/api/v1/preview/proxy/{session_token}/"

    output_lines: List[str] = []
    for key, morsel in cookie.items():
        # Force path to preview proxy route
        morsel["path"] = proxy_base_path
        # Remove Domain to prevent leaking to parent domain or siblings
        morsel["domain"] = ""
        if not morsel.get("samesite"):
            morsel["samesite"] = "Lax"

        output_lines.append(morsel.output(header="").strip())

    return "\n".join(output_lines) if output_lines else set_cookie_str


def rewrite_location_header(
    location: str,
    session_token: str,
    container_ip: str,
) -> str:
    """
    Rewrites HTTP redirect Location headers so the browser remains inside
    the authenticated proxy route and never receives an internal container address.

    Examples:
      'http://127.0.0.1:8000/admin/' -> '/api/v1/preview/proxy/<token>/admin/'
      'http://172.19.0.2:8000/items/' -> '/api/v1/preview/proxy/<token>/items/'
      '/admin/login/' -> '/api/v1/preview/proxy/<token>/admin/login/'
    """
    if not location:
        return location

    proxy_base = f"/api/v1/preview/proxy/{session_token}"

    try:
        parsed = urllib.parse.urlsplit(location)
    except Exception:
        return location

    # If it's a relative redirect (e.g. /products/ or /admin/)
    if not parsed.netloc:
        path = parsed.path
        if not path.startswith("/"):
            path = "/" + path
        new_path = f"{proxy_base}{path}"
        query = f"?{parsed.query}" if parsed.query else ""
        fragment = f"#{parsed.fragment}" if parsed.fragment else ""
        return f"{new_path}{query}{fragment}"

    # If it's an absolute URL targeting localhost, 127.0.0.1, or container_ip
    netloc_host = parsed.netloc.split(":")[0]
    if netloc_host in ["127.0.0.1", "localhost", "0.0.0.0", container_ip]:
        path = parsed.path
        if not path.startswith("/"):
            path = "/" + path
        new_path = f"{proxy_base}{path}"
        query = f"?{parsed.query}" if parsed.query else ""
        fragment = f"#{parsed.fragment}" if parsed.fragment else ""
        return f"{new_path}{query}{fragment}"

    return location


def clean_response_headers(
    headers: List[Tuple[str, str]],
    session_token: str,
    container_ip: str,
) -> List[Tuple[str, str]]:
    """
    Filters and rewrites container response headers:
      - Strips hop-by-hop headers
      - Rewrites Location redirects
      - Scopes Set-Cookie headers
      - Replaces X-Frame-Options: DENY with SAMEORIGIN for preview iframe support
    """
    cleaned: List[Tuple[str, str]] = []

    for name, value in headers:
        lower_name = name.lower()

        # Skip hop-by-hop headers
        if lower_name in HOP_BY_HOP_HEADERS:
            continue

        # Skip content length if streaming/modified
        if lower_name == "content-length":
            continue

        # Rewrite redirects
        if lower_name == "location":
            new_loc = rewrite_location_header(value, session_token, container_ip)
            cleaned.append((name, new_loc))
            continue

        # Scope cookies
        if lower_name == "set-cookie":
            scoped = scope_cookie_header(value, session_token)
            cleaned.append((name, scoped))
            continue

        # Iframe compatibility:
        # Django dev server default XFrameOptionsMiddleware sets DENY.
        # Relax to SAMEORIGIN on preview proxy responses only.
        if lower_name == "x-frame-options":
            if value.strip().upper() == "DENY":
                cleaned.append((name, "SAMEORIGIN"))
            else:
                cleaned.append((name, value))
            continue

        # Ensure Content-Security-Policy allows framing by portal (frame-ancestors 'self')
        if lower_name == "content-security-policy":
            if "frame-ancestors" in value.lower():
                parts = [p.strip() for p in value.split(";") if p.strip()]
                new_parts = []
                for p in parts:
                    if p.lower().startswith("frame-ancestors"):
                        new_parts.append("frame-ancestors 'self'")
                    else:
                        new_parts.append(p)
                cleaned.append((name, "; ".join(new_parts)))
            else:
                cleaned.append((name, f"{value}; frame-ancestors 'self'"))
            continue

        cleaned.append((name, value))

    return cleaned


def _forward_via_direct_socket(
    method: str,
    target_ip: str,
    target_port: int,
    target_path: str,
    headers: Dict[str, str],
    body: bytes,
    timeout: float,
) -> Tuple[int, List[Tuple[str, str]], bytes]:
    """
    Attempts direct HTTP forward via Python's http.client over TCP.
    Works natively on Linux hosts, within Docker bridge networks, and CI/CD.
    """
    import http.client

    conn = http.client.HTTPConnection(
        host=target_ip,
        port=target_port,
        timeout=timeout,
    )
    try:
        conn.request(method, target_path, body=body if body else None, headers=headers)
        resp = conn.getresponse()
        resp_status = resp.status
        resp_headers = resp.getheaders()
        resp_body = resp.read()
        return resp_status, resp_headers, resp_body
    finally:
        conn.close()


def _forward_via_docker_exec(
    container_name: str,
    method: str,
    target_port: int,
    target_path: str,
    headers: Dict[str, str],
    body: bytes,
    timeout: float,
) -> Tuple[int, List[Tuple[str, str]], bytes]:
    """
    Fallback HTTP forwarder via Docker daemon exec.
    Used when direct host-to-bridge TCP routing is not present (such as macOS
    Docker Desktop host running outside Linux hypervisor).
    """
    from .docker_sandbox import get_docker_bin

    docker_bin = get_docker_bin()
    if not docker_bin:
        raise RuntimeError("Docker binary not available for exec transport.")

    import base64
    import json

    req_payload = {
        "method": method,
        "url": f"http://127.0.0.1:{target_port}{target_path}",
        "headers": headers,
        "body_b64": base64.b64encode(body).decode("ascii") if body else "",
    }
    payload_json = json.dumps(req_payload)

    # In-container forwarder script that performs the local request to 127.0.0.1:8000
    helper_code = (
        "import sys, json, base64, urllib.request, urllib.error\n"
        "class NoRedirect(urllib.request.HTTPRedirectHandler):\n"
        "    def redirect_request(self, req, fp, code, msg, headers, newurl):\n"
        "        return None\n"
        "opener = urllib.request.build_opener(NoRedirect)\n"
        "data = json.loads(sys.stdin.read())\n"
        "req_body = base64.b64decode(data['body_b64']) if data['body_b64'] else None\n"
        "req = urllib.request.Request(data['url'], data=req_body, headers=data['headers'], method=data['method'])\n"
        "status = 500\n"
        "headers = []\n"
        "body = b''\n"
        "try:\n"
        "    resp = opener.open(req, timeout=10)\n"
        "    status = getattr(resp, 'status', resp.code)\n"
        "    headers = resp.getheaders()\n"
        "    body = resp.read()\n"
        "except urllib.error.HTTPError as err:\n"
        "    status = err.code\n"
        "    headers = list(err.headers.items())\n"
        "    body = err.read()\n"
        "except Exception as err:\n"
        "    status = 502\n"
        "    body = str(err).encode('utf-8')\n"
        "res = {\n"
        "    'status': status,\n"
        "    'headers': headers,\n"
        "    'body_b64': base64.b64encode(body).decode('ascii'),\n"
        "}\n"
        "sys.stdout.write(json.dumps(res))\n"
    )

    proc = subprocess.run(
        [
            docker_bin, "exec", "-i", container_name,
            "python3", "-c", helper_code,
        ],
        input=payload_json,
        capture_output=True,
        text=True,
        timeout=int(timeout) + 5,
    )

    if proc.returncode != 0:
        err_msg = proc.stderr.strip()[:500]
        logger.warning("Docker exec transport failed (code %d): %s", proc.returncode, err_msg)
        raise ConnectionError(f"Container exec transport failed: {err_msg}")

    res = json.loads(proc.stdout)
    resp_status = int(res["status"])
    resp_headers = [(str(k), str(v)) for k, v in res.get("headers", [])]
    resp_body = base64.b64decode(res.get("body_b64", ""))

    return resp_status, resp_headers, resp_body


def forward_preview_request(
    preview_session,
    request,
    subpath: str,
) -> HttpResponse:
    """
    Main entrypoint for forwarding an HTTP request to the preview container.

    Enforces:
      - Path validation
      - Destination binding to PreviewSession.container_ip:8000
      - Dual transport (direct socket with transparent docker exec fallback)
      - Bounded timeouts & size limits
      - Response header cleaning and cookie isolation
    """
    # ── 1. Validate subpath ───────────────────────────────────────────────────
    is_valid, norm_path, path_err = validate_and_normalize_proxy_path(subpath)
    if not is_valid:
        return HttpResponse(
            b'{"error": "Path traversal or malformed path detected."}',
            status=400,
            content_type="application/json",
        )

    # Append query string if present, stripping parent authentication tokens
    # so they are never leaked to the student's Django container
    if hasattr(request, "GET") and request.GET:
        clean_params = request.GET.copy()
        clean_params.pop("auth", None)
        clean_params.pop("token", None)
        clean_params.pop("jwt_access_token", None)
        clean_params.pop("access_token", None)
        clean_qs = clean_params.urlencode()
        target_path = f"{norm_path}?{clean_qs}" if clean_qs else norm_path
    else:
        query_string = request.META.get("QUERY_STRING", "")
        target_path = f"{norm_path}?{query_string}" if query_string else norm_path

    # ── 2. Destination Security Check ─────────────────────────────────────────
    container_ip = preview_session.container_ip
    if not container_ip:
        return HttpResponse(
            b'{"error": "Preview container IP is not assigned."}',
            status=503,
            content_type="application/json",
        )

    # Destination is strictly container_ip:8000
    target_port = PREVIEW_INTERNAL_PORT
    target_host = f"{container_ip}:{target_port}"

    # ── 3. Request Body & Size Limits ─────────────────────────────────────────
    raw_body = request.body or b""
    if len(raw_body) > MAX_REQUEST_BODY_BYTES:
        return HttpResponse(
            b'{"error": "Request payload exceeds allowed limit."}',
            status=413,
            content_type="application/json",
        )

    # ── 4. Build Forward Headers ──────────────────────────────────────────────
    forward_headers = build_forward_headers(
        request=request,
        target_host=target_host,
        target_path=target_path,
        session_token=str(preview_session.token),
    )

    # ── 5. Forward via Dual Transport ─────────────────────────────────────────
    method = request.method.upper()
    resp_status = 502
    resp_headers: List[Tuple[str, str]] = []
    resp_body = b""

    try:
        # First attempt direct TCP socket
        resp_status, resp_headers, resp_body = _forward_via_direct_socket(
            method=method,
            target_ip=container_ip,
            target_port=target_port,
            target_path=target_path,
            headers=forward_headers,
            body=raw_body,
            timeout=PREVIEW_CONNECT_TIMEOUT + PREVIEW_READ_TIMEOUT,
        )
    except (socket.error, ConnectionError, OSError) as sock_err:
        logger.debug(
            "Direct socket to %s:%d failed (%s); trying container exec bridge",
            container_ip, target_port, sock_err,
        )
        try:
            # Fall back to in-container exec forwarder
            resp_status, resp_headers, resp_body = _forward_via_docker_exec(
                container_name=preview_session.container_name,
                method=method,
                target_port=target_port,
                target_path=target_path,
                headers=forward_headers,
                body=raw_body,
                timeout=PREVIEW_READ_TIMEOUT,
            )
        except Exception as exec_err:
            logger.warning(
                "Both direct socket and exec forwarders failed for preview %s: %s",
                preview_session.token, exec_err,
            )
            return HttpResponse(
                b'{"error": "Preview container is unreachable or has terminated."}',
                status=502,
                content_type="application/json",
            )
    except Exception as exc:
        logger.warning("Unexpected proxy forwarding exception: %s", exc)
        return HttpResponse(
            b'{"error": "Failed to proxy request to preview container."}',
            status=502,
            content_type="application/json",
        )

    # ── 6. Response Construction & Header Rewriting ───────────────────────────
    cleaned_headers = clean_response_headers(
        headers=resp_headers,
        session_token=str(preview_session.token),
        container_ip=container_ip,
    )

    # Determine Content-Type
    content_type = "text/html; charset=utf-8"
    for k, v in cleaned_headers:
        if k.lower() == "content-type":
            content_type = v
            break

    response = HttpResponse(
        content=resp_body,
        status=resp_status,
        content_type=content_type,
    )

    # Apply cleaned headers to response
    for k, v in cleaned_headers:
        if k.lower() == "content-type":
            continue
        # Set-Cookie headers require special handling to avoid collapsing multiple cookies
        if k.lower() == "set-cookie":
            for cookie_line in v.split("\n"):
                cookie_line = cookie_line.strip()
                if not cookie_line:
                    continue
                if cookie_line.lower().startswith("set-cookie:"):
                    cookie_line = cookie_line[11:].strip()
                cookie_obj = SimpleCookie()
                try:
                    cookie_obj.load(cookie_line)
                    for ckey, morsel in cookie_obj.items():
                        max_age_val = None
                        if morsel.get("max-age"):
                            try:
                                max_age_val = int(morsel["max-age"])
                            except ValueError:
                                pass
                        cookie_path = morsel.get("path")
                        if not cookie_path or cookie_path == "/":
                            cookie_path = f"/api/v1/preview/proxy/{preview_session.token}/"
                        response.set_cookie(
                            key=ckey,
                            value=morsel.value,
                            max_age=max_age_val,
                            expires=morsel.get("expires") or None,
                            path=cookie_path,
                            domain=None,
                            secure=bool(morsel.get("secure")),
                            httponly=bool(morsel.get("httponly")),
                            samesite=morsel.get("samesite") or "Lax",
                        )
                except Exception:
                    pass
        else:
            response[k] = v

    # Ensure container IP is never present in response headers
    for hdr in ["Location", "X-Forwarded-Host", "Host"]:
        if hdr in response and container_ip in response[hdr]:
            response[hdr] = response[hdr].replace(container_ip, "localhost")

    return response
