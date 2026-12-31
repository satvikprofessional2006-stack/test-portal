"""
Preview Container Lifecycle.

Manages the full lifecycle of a long-lived Django dev-server preview container:

  start_preview_container(preview_session, reconstructed_files)
    → writes files to workspace
    → starts isolated Docker container
    → runs migrations inside container
    → waits for dev server to become healthy
    → calls preview_session.mark_running(...)

  stop_preview_container(preview_session)
    → stops & removes the Docker container
    → removes the workspace directory
    → calls preview_session.mark_stopped()

  cleanup_stale_preview(preview_session)
    → called by the periodic cleanup task
    → same as stop, but transitions to EXPIRED

Container security controls:
  --network examportal_preview_internal  (internal bridge; no internet)
  --user 1000:1000                       (non-root)
  --security-opt no-new-privileges       (privilege escalation blocked)
  --cap-drop ALL                         (all Linux capabilities dropped)
  --cap-add  NET_BIND_SERVICE            (allow binding port 8000)
  --read-only                            (root FS read-only)
  --tmpfs /tmp:rw,nosuid,noexec,size=64m (writable tmp, no suid/exec bits)
  --tmpfs /run:rw,nosuid,noexec,size=16m (Django runtime socket dir)
  --cpus 0.5                             (CPU quota)
  --memory 384m                          (hard memory limit)
  --memory-swap 384m                     (swap = memory = no swap)
  --pids-limit 64                        (PID limit; prevent fork bombs)
  No --publish                           (NO public port exposure)
  No --env DATABASE_URL / SECRET_KEY     (zero secret leakage)
  Workspace mounted read-write at /workspace (student files only)

The dev server listens on 0.0.0.0:8000 inside the container.
Stage 4 will proxy to the container's IP:8000 on the preview_internal network.

Image: examportal-django:5.0  (same image used by the judge — already has
  Django + DRF + SQLite installed, no internet needed inside container.)
"""

import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from typing import Dict, Optional, Tuple

from django.conf import settings

from .docker_sandbox import get_docker_bin
from .preview_network import PREVIEW_NETWORK_NAME, ensure_preview_network, get_container_ip

logger = logging.getLogger(__name__)

# Django dev server image (same as judge — already installed in CI/CD)
PREVIEW_IMAGE = getattr(settings, "PREVIEW_DOCKER_IMAGE", "examportal-django:5.0")

# ── Limits ────────────────────────────────────────────────────────────────────
PREVIEW_CPU_QUOTA = getattr(settings, "PREVIEW_CPU_QUOTA", "0.5")
PREVIEW_MEMORY_MB = getattr(settings, "PREVIEW_MEMORY_MB", 384)
PREVIEW_PIDS_LIMIT = getattr(settings, "PREVIEW_PIDS_LIMIT", 64)

# Time budget for the full startup sequence
PREVIEW_STARTUP_TIMEOUT_SECONDS = getattr(
    settings, "PREVIEW_STARTUP_TIMEOUT_SECONDS", 60
)
# How often to poll the health check during startup
HEALTH_POLL_INTERVAL = 1.0
# How many consecutive successful health checks before declaring RUNNING
HEALTH_CHECK_PASSES_REQUIRED = 1

# Dev server port inside the container
PREVIEW_INTERNAL_PORT = 8000

# The startup entrypoint script written into the workspace
_ENTRYPOINT_SCRIPT = """\
#!/bin/sh
set -e

cd /workspace

# Apply migrations into in-memory SQLite (already configured in settings.py)
python3 manage.py migrate --noinput --run-syncdb 2>&1

# Start dev server: bind 0.0.0.0 so the backend proxy can reach it
exec python3 manage.py runserver 0.0.0.0:8000
"""


def _detect_django_settings_module(files: Dict[str, str]) -> str:
    """
    Dynamically detect the Django settings module from project files.
    Works with ANY valid Django project structure (e.g., config.settings,
    project.settings, backend.settings, or custom naming).
    """
    manage_py = files.get("manage.py", "")
    if manage_py:
        match = re.search(
            r"""['"]DJANGO_SETTINGS_MODULE['"]\s*,\s*['"]([^'"]+)['"]""",
            manage_py,
        )
        if match:
            return match.group(1).strip()

    for rel_path in files:
        clean = rel_path.replace("\\", "/").strip("/")
        if clean == "settings.py":
            return "settings"
        elif clean.endswith("/settings.py"):
            return clean[:-3].replace("/", ".").rstrip(".")

    return "project.settings"


def _write_project_files(workspace: str, files: Dict[str, str]) -> None:
    """
    Write the reconstructed project files into the workspace directory.
    Assumes files have already been validated & reconstructed by scaffold.py.
    """
    workspace_abs = os.path.abspath(workspace)
    for rel_path, content in files.items():
        # Belt-and-suspenders: normpath + containment check (scaffold already validated)
        clean = os.path.normpath(rel_path.replace("\\", "/")).lstrip("/")
        if ".." in clean.split("/"):
            logger.warning("Skipping potentially unsafe path during preview write: %s", rel_path)
            continue
        target = os.path.abspath(os.path.join(workspace, clean))
        if not target.startswith(workspace_abs):
            logger.warning("Path escape attempt blocked during preview write: %s", rel_path)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            os.chmod(os.path.dirname(target), 0o777)
        except Exception:
            pass
        with open(target, "w", encoding="utf-8") as f:
            f.write(content)
        try:
            os.chmod(target, 0o666)
        except Exception:
            pass

    # Ensure manage.py is executable
    manage_py = os.path.join(workspace, "manage.py")
    if os.path.exists(manage_py):
        os.chmod(manage_py, 0o777)

    # Write the entrypoint script
    entrypoint = os.path.join(workspace, "_preview_start.sh")
    with open(entrypoint, "w", encoding="utf-8") as f:
        f.write(_ENTRYPOINT_SCRIPT)
    os.chmod(entrypoint, 0o777)


def _force_remove_container(docker_bin: str, container_name: str) -> None:
    """Forcibly remove a container. Safe to call even if container doesn't exist."""
    try:
        subprocess.run(
            [docker_bin, "rm", "-f", container_name],
            capture_output=True,
            timeout=15,
        )
    except Exception as exc:
        logger.debug("Ignoring error removing container %s: %s", container_name, exc)


def _container_is_running(docker_bin: str, container_name: str) -> bool:
    """Return True if the named container is in 'running' state."""
    try:
        result = subprocess.run(
            [docker_bin, "inspect", "--format", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            timeout=8,
        )
        return result.returncode == 0 and result.stdout.strip().lower() == "true"
    except Exception:
        return False


def _check_dev_server_health(docker_bin: str, container_name: str) -> bool:
    """
    Run a simple HTTP GET to / inside the container via `docker exec`.
    Avoids exposing any ports publicly. Returns True if the server
    responds with any HTTP status (including 404 — that means it's alive).
    """
    try:
        result = subprocess.run(
            [
                docker_bin, "exec", container_name,
                "sh", "-c",
                f"python3 -c \""
                f"import urllib.request, sys; "
                f"r = urllib.request.urlopen('http://127.0.0.1:{PREVIEW_INTERNAL_PORT}/', timeout=3); "
                f"sys.exit(0)"
                f"\" 2>/dev/null || "
                # Also accept 400/404/500 — any response means server is up
                f"python3 -c \""
                f"import urllib.request, urllib.error, sys; "
                f"try: urllib.request.urlopen('http://127.0.0.1:{PREVIEW_INTERNAL_PORT}/', timeout=3) "
                f"except urllib.error.HTTPError: sys.exit(0) "
                f"except Exception: sys.exit(1)"
                f"\"",
            ],
            capture_output=True,
            timeout=8,
        )
        return result.returncode == 0
    except Exception:
        return False


def start_preview_container(
    preview_session,
    reconstructed_files: Dict[str, str],
) -> Tuple[bool, str]:
    """
    Full startup flow for a Django preview container.

    1. Ensure preview network exists.
    2. Write reconstructed files into a fresh workspace.
    3. Start the Docker container with full security constraints.
    4. Poll for dev-server readiness.
    5. On success: call preview_session.mark_running(...).
    6. On failure: clean up all resources, call preview_session.mark_failed(...).

    Returns (success: bool, error_message: str).
    """
    docker_bin = get_docker_bin()
    if not docker_bin:
        msg = "Docker is not available on this host."
        preview_session.mark_failed(msg)
        return False, msg

    # ── 1. Network ────────────────────────────────────────────────────────────
    if not ensure_preview_network():
        msg = "Could not ensure preview Docker network."
        preview_session.mark_failed(msg)
        return False, msg

    # ── 2. Workspace ──────────────────────────────────────────────────────────
    preview_id = str(preview_session.pk)
    workspace = tempfile.mkdtemp(prefix=f"preview_{preview_id}_")
    try:
        os.chmod(workspace, 0o777)
    except Exception:
        pass
    container_name = preview_session.container_name or f"examportal_preview_{preview_session.token.hex[:16]}"

    try:
        _write_project_files(workspace, reconstructed_files)

        settings_module = _detect_django_settings_module(reconstructed_files)

        # ── 3. Start container ────────────────────────────────────────────────
        mem = PREVIEW_MEMORY_MB
        docker_cmd = [
            docker_bin, "run",
            "--detach",                                # Long-lived; not --rm
            "--name", container_name,
            "--network", PREVIEW_NETWORK_NAME,         # Internal bridge only
            "--user", "1000:1000",                     # Non-root
            "--security-opt", "no-new-privileges",     # No privilege escalation
            "--cap-drop", "ALL",                       # Drop all capabilities
            "--cap-add", "NET_BIND_SERVICE",           # Allow binding :8000
            "--read-only",                             # Read-only root FS
            "--tmpfs", "/tmp:rw,nosuid,noexec,size=64m",
            "--tmpfs", "/run:rw,nosuid,noexec,size=16m",
            "--tmpfs", "/home/user:rw,nosuid,noexec,size=16m",  # Django session dir
            "--cpus", str(PREVIEW_CPU_QUOTA),
            f"--memory={mem}m",
            f"--memory-swap={mem}m",
            "--pids-limit", str(PREVIEW_PIDS_LIMIT),
            # NO --publish: container port is NOT exposed to public internet
            "-v", f"{workspace}:/workspace:rw",        # Student project files
            "-w", "/workspace",
            # No env vars that leak secrets — only question's detected DJANGO_SETTINGS_MODULE
            "-e", f"DJANGO_SETTINGS_MODULE={settings_module}",
            "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-e", "PYTHONUNBUFFERED=1",
            # Labels for easy identification and cleanup
            "--label", f"com.examportal.preview_id={preview_id}",
            "--label", f"com.examportal.preview_token={preview_session.token}",
            "--label", "com.examportal.purpose=preview",
            PREVIEW_IMAGE,
            "/workspace/_preview_start.sh",
        ]

        try:
            result = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            _force_remove_container(docker_bin, container_name)
            shutil.rmtree(workspace, ignore_errors=True)
            msg = "Timeout starting preview container."
            preview_session.mark_failed(msg)
            return False, msg

        if result.returncode != 0:
            _force_remove_container(docker_bin, container_name)
            shutil.rmtree(workspace, ignore_errors=True)
            stderr = result.stderr.strip()[:2000]
            msg = f"docker run failed (exit {result.returncode}): {stderr}"
            preview_session.mark_failed(msg)
            return False, msg

        # Extract full container ID from stdout
        container_id = result.stdout.strip()

        # ── 4. Health-check polling ───────────────────────────────────────────
        deadline = time.monotonic() + PREVIEW_STARTUP_TIMEOUT_SECONDS
        healthy = False
        passes = 0

        while time.monotonic() < deadline:
            # Check container is still alive (migration crash exits it)
            if not _container_is_running(docker_bin, container_name):
                # Grab logs for diagnosis
                try:
                    log_result = subprocess.run(
                        [docker_bin, "logs", "--tail", "50", container_name],
                        capture_output=True,
                        text=True,
                        timeout=8,
                    )
                    logs = (log_result.stdout + log_result.stderr).strip()[-2000:]
                except Exception:
                    logs = "(could not retrieve logs)"
                _force_remove_container(docker_bin, container_name)
                shutil.rmtree(workspace, ignore_errors=True)
                msg = f"Preview container exited unexpectedly. Logs: {logs}"
                preview_session.mark_failed(msg)
                return False, msg

            if _check_dev_server_health(docker_bin, container_name):
                passes += 1
                if passes >= HEALTH_CHECK_PASSES_REQUIRED:
                    healthy = True
                    break
            else:
                passes = 0  # Reset: require consecutive passes

            time.sleep(HEALTH_POLL_INTERVAL)

        if not healthy:
            # Timed out waiting for health
            try:
                log_result = subprocess.run(
                    [docker_bin, "logs", "--tail", "50", container_name],
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                logs = (log_result.stdout + log_result.stderr).strip()[-2000:]
            except Exception:
                logs = "(could not retrieve logs)"
            _force_remove_container(docker_bin, container_name)
            shutil.rmtree(workspace, ignore_errors=True)
            msg = f"Preview startup timed out after {PREVIEW_STARTUP_TIMEOUT_SECONDS}s. Logs: {logs}"
            preview_session.mark_failed(msg)
            return False, msg

        # ── 5. Inspect IP and mark running ────────────────────────────────────
        container_ip = get_container_ip(container_id)
        if not container_ip:
            # Unexpected: container is healthy but has no IP on our network
            _force_remove_container(docker_bin, container_name)
            shutil.rmtree(workspace, ignore_errors=True)
            msg = "Preview container running but has no IP on preview network."
            preview_session.mark_failed(msg)
            return False, msg

        # Persist state
        preview_session.mark_running(
            container_id=container_id,
            container_name=container_name,
            workspace_path=workspace,
            container_ip=container_ip,
        )
        logger.info(
            "Preview %s RUNNING: container=%s ip=%s",
            preview_session.token,
            container_name,
            container_ip,
        )
        return True, ""

    except Exception as exc:
        logger.exception("Unexpected error starting preview container: %s", exc)
        _force_remove_container(docker_bin, container_name)
        shutil.rmtree(workspace, ignore_errors=True)
        msg = f"Unexpected preview startup error: {exc}"
        preview_session.mark_failed(str(msg)[:2000])
        return False, str(msg)


def stop_preview_container(preview_session, *, expired: bool = False) -> None:
    """
    Stop and remove a preview container. Cleans up workspace.
    Transitions the session to STOPPED (or EXPIRED if expired=True).
    Safe to call even if the container is already gone.
    """
    docker_bin = get_docker_bin()

    container_name = preview_session.container_name
    workspace = preview_session.workspace_path

    # Transition to STOPPING first so concurrent requests see it
    from execution.models import PreviewSession
    PreviewSession.objects.filter(pk=preview_session.pk).update(
        status=PreviewSession.Status.STOPPING
    )

    if docker_bin and container_name:
        _force_remove_container(docker_bin, container_name)

    if workspace and os.path.isdir(workspace):
        shutil.rmtree(workspace, ignore_errors=True)

    if expired:
        preview_session.mark_expired()
        logger.info("Preview %s EXPIRED and cleaned up.", preview_session.token)
    else:
        preview_session.mark_stopped()
        logger.info("Preview %s STOPPED and cleaned up.", preview_session.token)


def cleanup_orphaned_preview_containers() -> int:
    """
    Emergency cleanup: find all containers labelled com.examportal.purpose=preview
    and remove any that are NOT currently associated with a RUNNING PreviewSession.

    Returns the number of containers removed.
    Called by the periodic cleanup task for belt-and-suspenders orphan removal.
    """
    docker_bin = get_docker_bin()
    if not docker_bin:
        return 0

    removed = 0
    try:
        result = subprocess.run(
            [
                docker_bin, "ps", "-a",
                "--filter", "label=com.examportal.purpose=preview",
                "--format", "{{.ID}} {{.Names}}",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            return 0

        from execution.models import PreviewSession
        active_names = set(
            PreviewSession.objects.filter(
                status__in=[PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING]
            ).values_list("container_name", flat=True)
        )

        for line in result.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) < 2:
                continue
            cid, cname = parts[0], parts[1]
            if cname not in active_names:
                _force_remove_container(docker_bin, cname)
                logger.warning("Removed orphaned preview container: %s (%s)", cname, cid[:12])
                removed += 1

    except Exception as exc:
        logger.warning("Error during orphan container cleanup: %s", exc)

    return removed
