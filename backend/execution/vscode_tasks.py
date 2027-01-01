"""
VS Code Workspace Celery Tasks.

Tasks:
  launch_vscode_container — Starts the isolated VS Code server container asynchronously.
  cleanup_vscode_containers — Periodic sweep: stop containers with no active exam session.

Architecture:
  The worker process has Docker socket access and is responsible for launching
  containers. The backend API view dispatches a Celery task to the worker,
  which writes files, starts the container, waits for health check, then stores
  the assigned host port in Redis (keyed by session_token).

  The backend proxy view reads the host port from Redis to route WebSocket + HTTP
  traffic through to the container.
"""

import json
import logging
import time

from celery import shared_task
from django.core.cache import cache

logger = logging.getLogger(__name__)

# Redis cache key prefix for VS Code session ports, container IPs, and connection tokens
VSCODE_PORT_CACHE_KEY = "vscode_port_{session_token}"
VSCODE_STATUS_CACHE_KEY = "vscode_status_{session_token}"
VSCODE_IP_CACHE_KEY = "vscode_ip_{session_token}"
VSCODE_TOKEN_CACHE_KEY = "vscode_token_{session_token}"

# TTL for the port entry in Redis — matches maximum exam duration (4 hours)
VSCODE_CACHE_TTL = 4 * 60 * 60  # 4 hours in seconds


@shared_task(
    bind=True,
    max_retries=0,
    name="execution.vscode_tasks.launch_vscode_container",
    queue="execution",
    time_limit=90,
    soft_time_limit=80,
)
def launch_vscode_container(self, session_token: str, initial_files: dict) -> dict:
    """
    Asynchronously starts a VS Code container for a student's session.

    Arguments:
        session_token: Unique token combining exam_session_pk + question_pk.
        initial_files: Dict[str, str] — starter files to populate /workspace.

    Stores the assigned host port in Redis under vscode_port_<session_token>.
    """
    from execution.vscode_container import start_vscode_container

    port_key = VSCODE_PORT_CACHE_KEY.format(session_token=session_token)
    status_key = VSCODE_STATUS_CACHE_KEY.format(session_token=session_token)

    # Mark as starting
    cache.set(status_key, "starting", VSCODE_CACHE_TTL)

    try:
        success, port, msg = start_vscode_container(session_token, initial_files)
        if success:
            cache.set(port_key, port or 0, VSCODE_CACHE_TTL)
            cache.set(status_key, "running", VSCODE_CACHE_TTL)
            logger.info("VS Code container ready for session %s on port %s", session_token, port)
            return {"success": True, "port": port or 0, "message": msg}
        else:
            cache.set(status_key, "failed", 60)
            logger.error("VS Code container failed for session %s: %s", session_token, msg)
            return {"success": False, "port": None, "message": msg}
    except Exception as exc:
        cache.set(status_key, "failed", 60)
        logger.exception("VS Code container launch exception for session %s: %s", session_token, exc)
        return {"success": False, "port": None, "message": str(exc)}


@shared_task(
    name="execution.vscode_tasks.cleanup_vscode_containers",
    queue="execution",
    time_limit=60,
    soft_time_limit=50,
)
def cleanup_vscode_containers() -> dict:
    """
    Periodic cleanup: finds all running VS Code containers and removes those
    whose exam session has ended (or whose Redis port key has expired).
    """
    from execution.docker_sandbox import get_docker_bin
    import subprocess

    docker_bin = get_docker_bin()
    if not docker_bin:
        return {"removed": 0, "skipped": 0, "error": "Docker not available"}

    removed = 0
    try:
        result = subprocess.run(
            [docker_bin, "ps", "--filter", "label=com.examportal.purpose=vscode",
             "--format", "{{.Names}}\t{{.Label \"com.examportal.session_token\"}}"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        lines = [l.strip() for l in result.stdout.splitlines() if l.strip()]
        for line in lines:
            parts = line.split("\t")
            container_name = parts[0]
            session_token = parts[1] if len(parts) > 1 else ""
            if session_token:
                status_key = VSCODE_STATUS_CACHE_KEY.format(session_token=session_token)
                ip_key = VSCODE_IP_CACHE_KEY.format(session_token=session_token)
                if not cache.get(status_key) and not cache.get(ip_key):
                    # Redis keys expired = session ended → remove container
                    subprocess.run(
                        [docker_bin, "rm", "-f", container_name],
                        capture_output=True,
                        timeout=10,
                    )
                    removed += 1
                    logger.info("Cleaned up expired VS Code container: %s", container_name)

        # Clean up stale per-session VS Code networks whose Redis metadata expired
        net_res = subprocess.run(
            [docker_bin, "network", "ls", "--filter", "label=com.examportal.purpose=vscode_net",
             "--format", "{{.Name}}\t{{.Label \"com.examportal.session_token\"}}"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        for line in (l.strip() for l in net_res.stdout.splitlines() if l.strip()):
            parts = line.split("\t")
            net_name = parts[0]
            session_token = parts[1] if len(parts) > 1 else ""
            if session_token and not cache.get(VSCODE_IP_CACHE_KEY.format(session_token=session_token)):
                from execution.vscode_container import remove_vscode_session_network
                remove_vscode_session_network(docker_bin, session_token)
                logger.info("Cleaned up stale VS Code network: %s", net_name)
    except Exception as exc:
        logger.warning("VS Code cleanup error: %s", exc)

    return {"removed": removed}
