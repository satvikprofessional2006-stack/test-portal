"""
Preview lifecycle Celery tasks.

Tasks:
  launch_preview_container  — starts the Docker container asynchronously (Celery)
  cleanup_expired_previews  — periodic sweep: expire idle / wall-clock-expired sessions

The launch task is deliberately decoupled from the HTTP request so that the
startup health-check loop (up to 60 s) never blocks the web worker process.
The HTTP POST /preview/start/ creates the PreviewSession record synchronously
and returns immediately; the frontend polls /preview/status/ until RUNNING.

The cleanup task is wired as a Celery Beat periodic task and runs every 60 s.
It is intentionally NOT a cron-spawned daemon — it uses the existing Celery
worker infrastructure to avoid requiring a separate process.
"""

import logging

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=0,              # No retry: each attempt provisions real resources
    name="execution.tasks.launch_preview_container",
    queue="execution",          # Same execution queue as the judge
    time_limit=120,             # Hard limit: allow startup + health poll
    soft_time_limit=110,
)
def launch_preview_container(self, preview_session_id: int, files: dict) -> dict:
    """
    Asynchronously start a Django preview container.

    Arguments:
        preview_session_id: PK of an existing PreviewSession in STARTING state.
        files: Dict[str, str] — reconstructed project files to write into the workspace.

    Returns a dict with keys: success (bool), error (str).
    """
    from execution.models import PreviewSession
    from execution.preview_container import start_preview_container

    try:
        preview = PreviewSession.objects.select_related(
            "enrollment__student",
            "enrollment__exam",
            "exam_session",
            "question",
        ).get(pk=preview_session_id)
    except PreviewSession.DoesNotExist:
        logger.error("launch_preview_container: PreviewSession %d not found.", preview_session_id)
        return {"success": False, "error": "PreviewSession not found."}

    # Guard: only act on STARTING sessions (idempotency)
    if preview.status != PreviewSession.Status.STARTING:
        logger.warning(
            "launch_preview_container: session %d is in status '%s'; skipping.",
            preview_session_id,
            preview.status,
        )
        return {"success": False, "error": f"Session in unexpected status: {preview.status}"}

    success, error = start_preview_container(preview, files)
    return {"success": success, "error": error}


@shared_task(
    name="execution.tasks.cleanup_expired_previews",
    queue="execution",
    time_limit=60,
    soft_time_limit=50,
)
def cleanup_expired_previews() -> dict:
    """
    Periodic sweep: stop preview containers whose sessions have either:
      (a) exceeded their wall-clock expires_at deadline, or
      (b) not received a heartbeat within PREVIEW_HEARTBEAT_TIMEOUT_SECONDS.

    Also runs orphan-container cleanup for belt-and-suspenders leak prevention.

    Returns a summary dict with counts of expired / orphan containers cleaned.
    """
    from django.conf import settings
    from execution.models import PreviewSession
    from execution.preview_container import stop_preview_container, cleanup_orphaned_preview_containers

    now = timezone.now()
    idle_seconds = getattr(settings, "PREVIEW_HEARTBEAT_TIMEOUT_SECONDS", 120)

    # Find sessions to expire: RUNNING or STARTING and past expiry
    expired_by_wall_clock = list(
        PreviewSession.objects.filter(
            status__in=[PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING],
            expires_at__lte=now,
        ).select_related("enrollment")
    )

    # Find sessions idle too long (heartbeat timeout)
    from django.utils import timezone as tz
    idle_cutoff = now - __import__("datetime").timedelta(seconds=idle_seconds)
    expired_by_idle = list(
        PreviewSession.objects.filter(
            status=PreviewSession.Status.RUNNING,
            expires_at__gt=now,              # Not yet past wall-clock expiry
            last_activity_at__lte=idle_cutoff,
        ).select_related("enrollment")
    )

    wall_count = 0
    for preview in expired_by_wall_clock:
        try:
            stop_preview_container(preview, expired=True)
            wall_count += 1
        except Exception as exc:
            logger.warning(
                "cleanup_expired_previews: error expiring preview %d: %s",
                preview.pk,
                exc,
            )

    idle_count = 0
    for preview in expired_by_idle:
        try:
            stop_preview_container(preview, expired=True)
            idle_count += 1
        except Exception as exc:
            logger.warning(
                "cleanup_expired_previews: error expiring idle preview %d: %s",
                preview.pk,
                exc,
            )

    # Find and reap sessions stuck in STARTING status for more than 3 minutes
    import os
    import shutil
    from datetime import timedelta
    from execution.docker_sandbox import get_docker_bin
    from execution.preview_container import _force_remove_container

    stuck_starting_cutoff = now - timedelta(minutes=3)
    stuck_starting = list(
        PreviewSession.objects.filter(
            status=PreviewSession.Status.STARTING,
            created_at__lte=stuck_starting_cutoff,
        ).select_related("enrollment")
    )

    stuck_count = 0
    for preview in stuck_starting:
        try:
            # Atomic conditional update: only update if STILL in STARTING
            # to avoid race if it transitioned to RUNNING
            updated = PreviewSession.objects.filter(
                pk=preview.pk,
                status=PreviewSession.Status.STARTING,
            ).update(
                status=PreviewSession.Status.FAILED,
                error_detail="Preview startup timed out after 3 minutes in queue or initialization.",
                stopped_at=now,
            )
            if updated:
                container_name = preview.container_name or f"examportal_preview_{preview.token.hex[:16]}"
                workspace = preview.workspace_path
                docker_bin = get_docker_bin()
                if docker_bin and container_name:
                    _force_remove_container(docker_bin, container_name)
                if workspace and os.path.isdir(workspace):
                    shutil.rmtree(workspace, ignore_errors=True)
                stuck_count += 1
                logger.warning(
                    "cleanup_expired_previews: reaped stuck STARTING preview %d (token=%s)",
                    preview.pk,
                    preview.token,
                )
        except Exception as exc:
            logger.warning(
                "cleanup_expired_previews: error reaping stuck preview %d: %s",
                preview.pk,
                exc,
            )

    orphan_count = 0
    try:
        orphan_count = cleanup_orphaned_preview_containers()
    except Exception as exc:
        logger.warning("cleanup_expired_previews: orphan cleanup error: %s", exc)

    logger.info(
        "cleanup_expired_previews: wall=%d idle=%d stuck=%d orphans=%d",
        wall_count, idle_count, stuck_count, orphan_count,
    )
    return {
        "wall_clock_expired": wall_count,
        "idle_expired": idle_count,
        "stuck_starting_reaped": stuck_count,
        "orphans_removed": orphan_count,
    }
