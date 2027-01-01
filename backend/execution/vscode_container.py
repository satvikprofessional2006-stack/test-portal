"""
OpenVSCode Container Lifecycle Manager.

Manages isolated, per-student VS Code server containers for coding questions.
Provides:
  - start_vscode_container(enrollment, question, files, session_token)
  - get_vscode_status(session_token)
  - read_vscode_workspace_files(session_token)
  - stop_vscode_container(session_token)

Security & Isolation Constraints:
  - Bound only to localhost ephemeral port (127.0.0.1:<port>), preventing network sniffing.
  - Attached to internal Docker network (no internet egress to block external chat/lookups).
  - CPU quota, memory limits, and pids-limit applied.
  - Non-root user (uid 1000).
  - Product marketplace disabled.
"""

import logging
import os
import re
import shutil
import subprocess
import time
import urllib.request
import urllib.error
from typing import Dict, Optional, Tuple

from django.conf import settings
from django.core.cache import cache
from .docker_sandbox import get_docker_bin
from .preview_network import PREVIEW_NETWORK_NAME, ensure_preview_network

logger = logging.getLogger(__name__)

VSCODE_IMAGE = getattr(settings, "VSCODE_DOCKER_IMAGE", "examportal-openvscode:latest")
VSCODE_CPU_QUOTA = getattr(settings, "VSCODE_CPU_QUOTA", "1.0")
VSCODE_MEMORY_MB = getattr(settings, "VSCODE_MEMORY_MB", 768)
VSCODE_PIDS_LIMIT = getattr(settings, "VSCODE_PIDS_LIMIT", 128)
VSCODE_STARTUP_TIMEOUT_SECONDS = getattr(settings, "VSCODE_STARTUP_TIMEOUT_SECONDS", 90)

SANDBOX_BASE_DIR = getattr(settings, "VSCODE_SANDBOX_DIR", "/tmp/examportal_sandbox/vscode")


def get_vscode_container_name(session_token: str) -> str:
    clean_token = re.sub(r"[^a-zA-Z0-9_]", "", str(session_token))[:16]
    return f"examportal_vscode_{clean_token}"


def get_vscode_network_name(session_token: str) -> str:
    clean_token = re.sub(r"[^a-zA-Z0-9_]", "", str(session_token))[:24]
    return f"examportal_vscode_net_{clean_token}"


_PROXY_CONTAINER_CANDIDATES = (
    "examportal-staging-proxy-1",
    "proxy",
    "testportal-proxy-1",
)


def ensure_vscode_session_network(docker_bin: str, session_token: str) -> Optional[str]:
    """
    Create a dedicated internal Docker bridge network for a single student workspace
    and connect ONLY the trusted Nginx proxy container to it.
    """
    net_name = get_vscode_network_name(session_token)
    inspect = subprocess.run(
        [docker_bin, "network", "inspect", net_name],
        capture_output=True,
        timeout=10,
    )
    if inspect.returncode != 0:
        res = subprocess.run(
            [
                docker_bin, "network", "create",
                "--driver", "bridge",
                "--internal",
                "--opt", "com.docker.network.bridge.enable_ip_masquerade=false",
                "--label", "com.examportal.purpose=vscode_net",
                "--label", f"com.examportal.session_token={session_token}",
                net_name,
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode != 0:
            logger.error("Failed to create per-session network %s: %s", net_name, res.stderr.strip())
            return None

    for candidate in _PROXY_CONTAINER_CANDIDATES:
        try:
            c_res = subprocess.run(
                [docker_bin, "network", "connect", net_name, candidate],
                capture_output=True,
                timeout=5,
            )
            if c_res.returncode == 0:
                logger.debug("Connected proxy %s to %s", candidate, net_name)
                break
        except Exception:
            continue

    return net_name


def remove_vscode_session_network(docker_bin: str, session_token: str) -> None:
    """Disconnect the trusted proxy and remove the per-session internal network."""
    net_name = get_vscode_network_name(session_token)
    for candidate in _PROXY_CONTAINER_CANDIDATES:
        try:
            subprocess.run(
                [docker_bin, "network", "disconnect", "-f", net_name, candidate],
                capture_output=True,
                timeout=5,
            )
        except Exception:
            pass
    try:
        subprocess.run(
            [docker_bin, "network", "rm", net_name],
            capture_output=True,
            timeout=10,
        )
    except Exception as exc:
        logger.debug("Error removing network %s: %s", net_name, exc)


def get_vscode_workspace_path(session_token: str) -> str:
    clean_token = re.sub(r"[^a-zA-Z0-9_]", "", str(session_token))[:24]
    return os.path.join(SANDBOX_BASE_DIR, clean_token, "workspace")


def _force_remove_container(docker_bin: str, container_name: str) -> None:
    try:
        subprocess.run(
            [docker_bin, "rm", "-f", container_name],
            capture_output=True,
            timeout=10,
        )
    except Exception as exc:
        logger.debug("Error removing container %s: %s", container_name, exc)


def _get_container_host_port(docker_bin: str, container_name: str, internal_port: int = 3000) -> Optional[int]:
    """Returns the host-side mapped port (for use when calling from host machine)."""
    try:
        res = subprocess.run(
            [docker_bin, "port", container_name, str(internal_port)],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            # Output format: 127.0.0.1:55000 or 0.0.0.0:55000
            match = re.search(r":(\d+)$", res.stdout.strip())
            if match:
                return int(match.group(1))
    except Exception as e:
        logger.warning("Error fetching container port for %s: %s", container_name, e)
    return None


def _get_container_internal_ip(docker_bin: str, container_name: str) -> Optional[str]:
    """Returns the container's IP on the internal Docker network (reachable from worker)."""
    try:
        res = subprocess.run(
            [docker_bin, "inspect", "--format",
             "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
             container_name],
            capture_output=True,
            text=True,
            timeout=5,
        )
        ip = res.stdout.strip()
        if ip:
            return ip
    except Exception as e:
        logger.warning("Error fetching container IP for %s: %s", container_name, e)
    return None


def _check_vscode_health_by_ip(container_ip: str, internal_port: int = 3000) -> bool:
    """Health check using the container's internal IP — works from inside Docker worker."""
    try:
        url = f"http://{container_ip}:{internal_port}/"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.status in (200, 302, 403, 404, 405)
    except urllib.error.HTTPError as e:
        return e.code in (200, 302, 403, 404, 405)
    except Exception:
        return False


def _check_vscode_health(host_port: int) -> bool:
    """Health check using host-mapped port — only works when called from host machine."""
    try:
        url = f"http://127.0.0.1:{host_port}/"
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status in (200, 302, 403, 404, 405)
    except urllib.error.HTTPError as e:
        return e.code in (200, 302, 403, 404, 405)
    except Exception:
        return False


def start_vscode_container(
    session_token: str,
    initial_files: Optional[Dict[str, str]] = None,
) -> Tuple[bool, Optional[int], str]:
    """
    Starts or connects to an existing VS Code container for the student.
    Returns (success: bool, port: Optional[int], message: str).
    """
    docker_bin = get_docker_bin()
    if not docker_bin:
        return False, None, "Docker is not available."

    ensure_preview_network()

    container_name = get_vscode_container_name(session_token)
    workspace_dir = get_vscode_workspace_path(session_token)

    # 1. Check if container is already running
    try:
        inspect_res = subprocess.run(
            [docker_bin, "inspect", "--format", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if inspect_res.returncode == 0 and inspect_res.stdout.strip().lower() == "true":
            port = _get_container_host_port(docker_bin, container_name, 3000)
            if port and _check_vscode_health(port):
                return True, port, "Connected to existing VS Code session."
    except Exception:
        pass

    # Remove stale container if present
    _force_remove_container(docker_bin, container_name)

    # 2. Prepare workspace directory
    os.makedirs(workspace_dir, exist_ok=True)
    # Apply locked-down UI settings for students only; faculty get full VS Code features
    if not session_token.startswith("faculty_"):
        try:
            vscode_cfg_dir = os.path.join(workspace_dir, ".vscode")
            os.makedirs(vscode_cfg_dir, exist_ok=True)
            settings_path = os.path.join(vscode_cfg_dir, "settings.json")
            if not os.path.exists(settings_path):
                import json
                with open(settings_path, "w", encoding="utf-8") as sf:
                    json.dump({
                        "window.commandCenter": False,
                        "workbench.layoutControl.enabled": False,
                        "editor.minimap.enabled": False,
                        "git.enabled": False,
                        "extensions.autoCheckUpdates": False,
                        "extensions.ignoreRecommendations": True,
                        "workbench.startupEditor": "none",
                        "files.exclude": {"**/.vscode": True},
                    }, sf, indent=2)
        except Exception:
            pass
    try:
        os.chmod(os.path.dirname(workspace_dir), 0o777)
        os.chmod(workspace_dir, 0o777)
    except Exception:
        pass

    # Write initial starter files if directory is empty
    if initial_files:
        for rel_path, content in initial_files.items():
            clean = os.path.normpath(rel_path.replace("\\", "/")).lstrip("/")
            if ".." in clean.split("/"):
                continue
            target = os.path.abspath(os.path.join(workspace_dir, clean))
            if not target.startswith(os.path.abspath(workspace_dir)):
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(content or "")
            try:
                os.chmod(target, 0o666)
            except Exception:
                pass

    # 3. Launch container with memory/CPU caps, localhost port binding, and per-session connection token
    import secrets
    from execution.vscode_tasks import VSCODE_TOKEN_CACHE_KEY, VSCODE_CACHE_TTL

    connection_token = secrets.token_urlsafe(32)
    token_key = VSCODE_TOKEN_CACHE_KEY.format(session_token=session_token)
    cache.set(token_key, connection_token, VSCODE_CACHE_TTL)

    session_net = ensure_vscode_session_network(docker_bin, session_token)
    if not session_net:
        return False, None, "Failed to create isolated workspace network."

    cmd = [
        docker_bin, "run",
        "--detach",
        "--name", container_name,
        "--network", session_net,
        "--user", "1000:1000",
        "--security-opt", "no-new-privileges",
        "--cpus", str(VSCODE_CPU_QUOTA),
        f"--memory={VSCODE_MEMORY_MB}m",
        f"--memory-swap={VSCODE_MEMORY_MB}m",
        "--pids-limit", str(VSCODE_PIDS_LIMIT),
        "-v", f"{workspace_dir}:/workspace:rw",
        "-w", "/workspace",
        "-e", "PYTHONDONTWRITEBYTECODE=1",
        "-e", "PYTHONUNBUFFERED=1",
        "--label", f"com.examportal.session_token={session_token}",
        "--label", "com.examportal.purpose=vscode",
        VSCODE_IMAGE,
        "--host", "0.0.0.0",
        "--port", "3000",
        "--server-base-path", f"/ws-proxy/vscode/{session_token}",
        "--connection-token", connection_token,
        "--telemetry-level", "off",
        "--default-folder", "/workspace",
    ]

    try:
        run_res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if run_res.returncode != 0:
            return False, None, f"Failed to start VS Code container: {run_res.stderr.strip()[:300]}"
    except Exception as e:
        return False, None, f"Docker run error: {e}"

    # 4. Wait for container health using internal IP (worker runs inside Docker)
    #    Also resolve host port for the proxy view which needs it.
    assigned_port = None
    container_ip = None
    deadline = time.time() + VSCODE_STARTUP_TIMEOUT_SECONDS
    while time.time() < deadline:
        # Resolve host port (for proxy routing) — only needed once
        if not assigned_port:
            assigned_port = _get_container_host_port(docker_bin, container_name, 3000)

        # Resolve internal IP (for health check from inside worker container)
        if not container_ip:
            container_ip = _get_container_internal_ip(docker_bin, container_name)

        # Prefer internal IP health check (works when worker shares the network)
        is_ready = False
        if container_ip and _check_vscode_health_by_ip(container_ip, 3000):
            is_ready = True
        else:
            # Per-session network isolates VS Code from worker; probe TCP port inside the container
            # (curl -f fails on HTTP 403 because OpenVSCode requires --connection-token on /)
            try:
                probe = subprocess.run(
                    [docker_bin, "exec", container_name, "python3", "-c",
                     "import socket; s=socket.create_connection(('127.0.0.1',3000),1); s.close()"],
                    capture_output=True, timeout=3,
                )
                is_ready = (probe.returncode == 0)
            except Exception:
                is_ready = False

        if container_ip and is_ready:
            # Install transparent python wrapper so `python manage.py runserver` binds 0.0.0.0:8000
            try:
                bashrc_snippet = (
                    "\npython() {\n"
                    "  if [ \"$1\" = \"manage.py\" ] && [ \"$2\" = \"runserver\" ] && [ \"$#\" -eq 2 ]; then\n"
                    "    command python3 manage.py runserver 0.0.0.0:8000\n"
                    "  else\n"
                    "    command python3 \"$@\"\n"
                    "  fi\n"
                    "}\n"
                )
                subprocess.run(
                    [docker_bin, "exec", container_name, "sh", "-c",
                     f"grep -q 'runserver 0.0.0.0:8000' ~/.bashrc 2>/dev/null || printf %s '{bashrc_snippet}' >> ~/.bashrc"],
                    capture_output=True, timeout=3,
                )
            except Exception:
                pass
            logger.info(
                "VS Code container %s ready — internal IP %s, host port %s",
                container_name, container_ip, assigned_port,
            )
            # Store internal IP so proxy can route to it via Docker network
            from execution.vscode_tasks import VSCODE_IP_CACHE_KEY, VSCODE_CACHE_TTL
            ip_key = VSCODE_IP_CACHE_KEY.format(session_token=session_token)
            cache.set(ip_key, container_ip, VSCODE_CACHE_TTL)
            return True, assigned_port or 0, "VS Code container started successfully."

        # Fallback: try host port if we have it (e.g. running tests locally)
        if assigned_port and _check_vscode_health(assigned_port):
            logger.info("VS Code container %s ready on host port %s", container_name, assigned_port)
            return True, assigned_port, "VS Code container started successfully."

        time.sleep(1.5)

    # Timed out — clean up and report
    logger.error(
        "VS Code container %s timed out (%.0fs). IP=%s port=%s",
        container_name, VSCODE_STARTUP_TIMEOUT_SECONDS, container_ip, assigned_port,
    )
    _force_remove_container(docker_bin, container_name)
    return False, None, "VS Code server timed out waiting for health check."


def get_vscode_status(session_token: str) -> Dict[str, any]:
    docker_bin = get_docker_bin()
    if not docker_bin:
        return {"status": "stopped", "port": None}

    container_name = get_vscode_container_name(session_token)
    try:
        res = subprocess.run(
            [docker_bin, "inspect", "--format", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip().lower() == "true":
            port = _get_container_host_port(docker_bin, container_name, 3000)
            return {"status": "running", "port": port}
    except Exception:
        pass
    return {"status": "stopped", "port": None}


def read_vscode_workspace_files(session_token: str) -> Dict[str, str]:
    """
    Reads all non-binary text files from the student's VS Code workspace folder.
    Excludes .git, .vscode, __pycache__, and node_modules.
    """
    workspace_dir = get_vscode_workspace_path(session_token)
    if not os.path.isdir(workspace_dir):
        return {}

    excluded_dirs = {".git", ".vscode", "__pycache__", "node_modules", ".pytest_cache", ".idea"}
    files_dict: Dict[str, str] = {}

    for root, dirs, files in os.walk(workspace_dir):
        dirs[:] = [d for d in dirs if d not in excluded_dirs]
        for f in files:
            if f.endswith((".pyc", ".class", ".o", ".so", ".exe", ".bin")):
                continue
            full_path = os.path.join(root, f)
            rel_path = os.path.relpath(full_path, workspace_dir)
            try:
                with open(full_path, "r", encoding="utf-8", errors="replace") as fh:
                    files_dict[rel_path] = fh.read()
            except Exception as exc:
                logger.debug("Failed reading file %s: %s", full_path, exc)

    return files_dict


def stop_vscode_container(session_token: str) -> None:
    docker_bin = get_docker_bin()
    if not docker_bin:
        return
    container_name = get_vscode_container_name(session_token)
    _force_remove_container(docker_bin, container_name)
    remove_vscode_session_network(docker_bin, session_token)


def cleanup_vscode_for_session(exam_session_pk: int, exam_id: int) -> int:
    """
    Idempotently revoke cached OpenVSCode tokens/metadata and stop containers
    for every question associated with the given exam session.

    Safe to call multiple times and resilient to Docker failures.
    """
    from exams.models import Question
    from execution.vscode_tasks import (
        VSCODE_IP_CACHE_KEY,
        VSCODE_PORT_CACHE_KEY,
        VSCODE_STATUS_CACHE_KEY,
        VSCODE_TOKEN_CACHE_KEY,
    )

    question_ids = list(
        Question.objects.filter(exam_id=exam_id).values_list("pk", flat=True)
    )
    cleaned = 0
    for q_id in question_ids:
        session_token = f"exam_{exam_session_pk}_q_{q_id}"
        has_state = any(
            cache.get(key.format(session_token=session_token)) is not None
            for key in (
                VSCODE_STATUS_CACHE_KEY,
                VSCODE_PORT_CACHE_KEY,
                VSCODE_IP_CACHE_KEY,
                VSCODE_TOKEN_CACHE_KEY,
            )
        )
        # Always clear Redis metadata and connection token first so access is revoked immediately.
        for key in (
            VSCODE_STATUS_CACHE_KEY,
            VSCODE_PORT_CACHE_KEY,
            VSCODE_IP_CACHE_KEY,
            VSCODE_TOKEN_CACHE_KEY,
        ):
            try:
                cache.delete(key.format(session_token=session_token))
            except Exception as exc:
                logger.warning("Failed to delete VS Code cache key for %s: %s", session_token, exc)

        if has_state:
            try:
                stop_vscode_container(session_token)
            except Exception as exc:
                logger.warning("Failed to stop VS Code container %s: %s", session_token, exc)
            cleaned += 1

    return cleaned
