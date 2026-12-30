"""
Preview lifecycle API views.

Endpoints (all require IsAuthenticated + IsStudent):

  POST /api/v1/execution/preview/start/
    Body: { question_id, files: {path: content} }
    Creates a PreviewSession record, queues the Docker startup task,
    returns immediately with { preview_id, token, status: "starting" }.

  GET  /api/v1/execution/preview/status/
    Returns the current state of the student's active preview
    (the frontend polls this until status == "running").

  POST /api/v1/execution/preview/ping/
    Heartbeat — extends last_activity_at. Called every ~30 s by the frontend.
    Returns { status, seconds_remaining }.

  POST /api/v1/execution/preview/stop/
    Stops and removes the running container. Idempotent.

Security invariants enforced in every view:
  1. Authentication: JWT Bearer token (IsAuthenticated).
  2. Role guard: IsStudent permission class.
  3. Exam-session guard: student must have an active ExamSession for the exam
     that contains the requested question.
  4. Enrollment guard: enrollment must be for authenticated user (prevents IDOR).
  5. Question guard: question must belong to the exam of the active session.
  6. Question-type guard: question.question_type must be "django_project" (or
     configured PREVIEW_QUESTION_TYPES). Prevents preview of non-Django questions.
  7. One-active-preview constraint: DB-level UniqueConstraint on
     (enrollment, question, status in [starting, running]) + application-level
     graceful 409 response.
  8. Token-scoped lookup: every preview lookup goes through
     PreviewSession.objects.filter(enrollment__student=request.user, ...) —
     students can never look up each other's sessions.
  9. No proxy/port exposure in this stage: the container IP is stored in the DB
     but is NOT returned to the client. Stage 4 will expose a proxied URL via
     the session token only.
"""

import logging
import time
import uuid
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsStudent, IsAdmin
from config.throttling import PreviewLaunchRateThrottle, HeartbeatRateThrottle
from exams.models import ExamEnrollment, Question, QuestionType
from sessions.views import get_active_session

logger = logging.getLogger(__name__)


@contextmanager
def acquire_preview_capacity_lock(timeout: int = 10, max_wait: float = 5.0):
    """
    Distributed spinlock using cache.add to serialize capacity checks under concurrency.
    Falls back gracefully if cache backend is unavailable.
    """
    lock_id = uuid.uuid4().hex
    lock_key = "preview_container_capacity_lock"
    acquired = False
    start_time = time.monotonic()
    try:
        while time.monotonic() - start_time < max_wait:
            try:
                if cache.add(lock_key, lock_id, timeout=timeout):
                    acquired = True
                    break
            except Exception as cache_err:
                logger.debug("Cache lock exception: %s", cache_err)
                break
            time.sleep(0.05)
        yield acquired
    finally:
        if acquired:
            try:
                if cache.get(lock_key) == lock_id:
                    cache.delete(lock_key)
            except Exception:
                pass

# Question types that are eligible for preview containers.
_PREVIEW_QUESTION_TYPES = {
    QuestionType.DJANGO,
}

# Maximum wall-clock lifetime of a preview session (seconds).
# Overridable via settings.PREVIEW_MAX_LIFETIME_SECONDS.
_PREVIEW_MAX_LIFETIME_SECONDS = getattr(settings, "PREVIEW_MAX_LIFETIME_SECONDS", 3600)


def _get_preview_model():
    from execution.models import PreviewSession
    return PreviewSession


def _validate_question_for_preview(question: Question, enrollment: ExamEnrollment):
    """
    Validate that a question is eligible for preview:
      - belongs to the exam of the given enrollment
      - has a Django-project question type

    Returns (ok: bool, error_detail: str, http_status: int).
    """
    exam = enrollment.exam

    # Question must belong to this exam (via Question.exam FK or Question.paper matching exam.question_paper).
    question_belongs = (
        Question.objects
        .filter(pk=question.pk)
        .filter(
            # Direct exam FK match
            exam=exam,
        )
        .exists()
    )
    if not question_belongs:
        return False, "Question does not belong to the enrolled exam.", status.HTTP_403_FORBIDDEN

    if question.question_type not in _PREVIEW_QUESTION_TYPES:
        return (
            False,
            f"Question type '{question.question_type}' does not support preview containers. "
            f"Only Django application questions support live preview.",
            status.HTTP_400_BAD_REQUEST,
        )

    return True, "", 0


class PreviewStartView(APIView):
    """
    POST /api/v1/execution/preview/start/

    Starts a Django preview container for a specific question. Returns
    immediately with status="starting"; the container startup is deferred
    to a Celery task. The client should poll /preview/status/ to detect
    when status transitions to "running".

    Request body:
      {
        "question_id": <int>,
        "files": { "<relative_path>": "<content>", ... }
      }

    Response 202 (accepted):
      {
        "preview_id": <int>,
        "token": "<uuid>",
        "status": "starting",
        "message": "Preview container is starting. Poll /preview/status/ for readiness."
      }

    Response 409 (conflict):
      { "error": "A preview is already running for this question. Stop it first or wait." }

    Response 403 (forbidden):
      { "error": "..." }

    Response 400 (bad request):
      { "error": "..." }
    """
    permission_classes = [IsAuthenticated, IsStudent]
    throttle_classes = [PreviewLaunchRateThrottle]

    def post(self, request):
        user = request.user

        # ── 1. Validate request body ──────────────────────────────────────────
        question_id = request.data.get("question_id")
        files = request.data.get("files")

        if not question_id:
            return Response(
                {"error": "question_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not isinstance(files, dict) or not files:
            return Response(
                {"error": "files must be a non-empty object mapping relative paths to file content."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(files) > 50:
            return Response(
                {"error": "Too many files submitted. Maximum is 50."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 2. Active ExamSession guard ───────────────────────────────────────
        exam_session = get_active_session(user)
        if not exam_session:
            return Response(
                {"error": "No active exam session. You must be in an active exam to use preview."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if exam_session.is_expired:
            return Response(
                {"error": "Your exam session has expired."},
                status=status.HTTP_403_FORBIDDEN,
            )

        enrollment = exam_session.enrollment

        # ── 3. Question existence + ownership ────────────────────────────────
        try:
            question = Question.objects.select_related("exam").get(
                pk=question_id
            )
        except Question.DoesNotExist:
            return Response(
                {"error": "Question not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        ok, err, err_status = _validate_question_for_preview(question, enrollment)
        if not ok:
            return Response({"error": err}, status=err_status)

        # ── 4. Scaffold validation (reuse existing logic) ─────────────────────
        from exams.scaffold import validate_and_reconstruct_multi_file
        valid, reconstructed, scaffold_error = validate_and_reconstruct_multi_file(
            question, files
        )
        if not valid:
            return Response(
                {"error": f"File validation failed: {scaffold_error}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 5. One-active-preview constraint (application layer) ───────────────
        PreviewSession = _get_preview_model()
        existing = PreviewSession.objects.filter(
            enrollment=enrollment,
            question=question,
            status__in=[PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING],
        ).first()
        if existing:
            return Response(
                {
                    "error": "A preview is already running for this question. "
                             "Stop it first or wait for it to become ready.",
                    "preview_id": existing.pk,
                    "token": str(existing.token),
                    "status": existing.status,
                },
                status=status.HTTP_409_CONFLICT,
            )

        # ── 6. Global capacity limit check & PreviewSession creation ─────────
        now = timezone.now()
        # Expiry is capped at the lesser of: exam session expiry and max preview lifetime
        exam_expiry = exam_session.expires_at
        max_expiry = now + timedelta(seconds=_PREVIEW_MAX_LIFETIME_SECONDS)
        expires_at = min(exam_expiry, max_expiry)

        max_concurrent = getattr(settings, "PREVIEW_MAX_CONCURRENT_CONTAINERS", 30)
        preview_token = uuid.uuid4()
        container_name = f"examportal_preview_{preview_token.hex[:16]}"

        with acquire_preview_capacity_lock():
            # Check capacity under lock
            active_count = PreviewSession.objects.filter(
                status__in=[PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING],
            ).count()

            if active_count >= max_concurrent:
                logger.warning(
                    "Preview capacity reached (%d/%d active). Rejecting start for student %s.",
                    active_count,
                    max_concurrent,
                    user.pk,
                )
                return Response(
                    {"error": "Preview capacity is temporarily full. Please wait a moment and try again."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

            try:
                with transaction.atomic():
                    # Row-lock Exam to serialize concurrent attempts within this exam
                    from exams.models import Exam
                    Exam.objects.select_for_update().get(pk=enrollment.exam_id)

                    preview = PreviewSession.objects.create(
                        token=preview_token,
                        container_name=container_name,
                        enrollment=enrollment,
                        exam_session=exam_session,
                        question=question,
                        status=PreviewSession.Status.STARTING,
                        expires_at=expires_at,
                    )
            except IntegrityError:
                # Race condition: another request snuck in with the same enrollment+question
                existing = PreviewSession.objects.filter(
                    enrollment=enrollment,
                    question=question,
                    status__in=[PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING],
                ).first()
                return Response(
                    {
                        "error": "A preview is already starting for this question. "
                                 "Wait for it to become ready.",
                        "preview_id": existing.pk if existing else None,
                        "token": str(existing.token) if existing else None,
                        "status": existing.status if existing else "unknown",
                    },
                    status=status.HTTP_409_CONFLICT,
                )

        # ── 7. Enqueue container startup task (async) ─────────────────────────
        from execution.preview_tasks import launch_preview_container
        try:
            task = launch_preview_container.apply_async(
                args=[preview.pk, reconstructed],
                queue="execution",
            )
            logger.info(
                "Preview %d (token=%s) queued for startup, task=%s",
                preview.pk,
                preview.token,
                task.id,
            )
        except Exception as exc:
            # Celery unavailable (dev mode fallback: run synchronously)
            logger.warning(
                "Celery unavailable; starting preview %d synchronously: %s",
                preview.pk, exc,
            )
            from execution.preview_container import start_preview_container
            start_preview_container(preview, reconstructed)

        return Response(
            {
                "preview_id": preview.pk,
                "token": str(preview.token),
                "status": preview.status,
                "expires_at": expires_at.isoformat(),
                "message": (
                    "Preview container is starting. "
                    "Poll GET /api/v1/execution/preview/status/ for readiness."
                ),
            },
            status=status.HTTP_202_ACCEPTED,
        )


class PreviewStatusView(APIView):
    """
    GET /api/v1/execution/preview/status/?question_id=<int>

    Returns the current status of the student's active preview for a question.
    Intended for polling after POST /preview/start/ returns 202.

    Response 200:
      {
        "preview_id": <int>,
        "token": "<uuid>",
        "status": "starting" | "running" | "stopped" | "failed" | "expired",
        "seconds_remaining": <int>,   # for running sessions only
        "error": "<str>",             # for failed sessions only
        "message": "<human-readable>"
      }

    Response 404:
      { "error": "No active preview found for this question." }
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        user = request.user
        question_id = request.query_params.get("question_id")

        if not question_id:
            return Response(
                {"error": "question_id query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        PreviewSession = _get_preview_model()

        # Scope to this user's previews — no IDOR possible
        qs = PreviewSession.objects.filter(
            enrollment__student=user,
            question_id=question_id,
        ).order_by("-created_at")

        # Return the most recent session for this question
        preview = qs.first()
        if not preview:
            return Response(
                {"error": "No preview found for this question."},
                status=status.HTTP_404_NOT_FOUND,
            )

        seconds_remaining = None
        if preview.is_active and not preview.is_expired_by_wall_clock:
            seconds_remaining = max(
                0,
                int((preview.expires_at - timezone.now()).total_seconds()),
            )

        # Auto-expire if past wall clock (belt-and-suspenders; cleanup task handles this too)
        if preview.is_active and preview.is_expired_by_wall_clock:
            from execution.preview_container import stop_preview_container
            try:
                stop_preview_container(preview, expired=True)
            except Exception as exc:
                logger.warning("Error auto-expiring preview %d in status view: %s", preview.pk, exc)
            preview.refresh_from_db()

        error_msg = ""
        if preview.status == PreviewSession.Status.FAILED:
            # Don't leak internal error details to the student
            error_msg = "Preview container failed to start. Please try again."

        human_messages = {
            PreviewSession.Status.STARTING: "Preview container is starting, please wait…",
            PreviewSession.Status.RUNNING: "Preview is running.",
            PreviewSession.Status.STOPPING: "Preview is shutting down…",
            PreviewSession.Status.STOPPED: "Preview has been stopped.",
            PreviewSession.Status.FAILED: "Preview startup failed.",
            PreviewSession.Status.EXPIRED: "Preview expired due to inactivity or exam time limit.",
        }

        return Response(
            {
                "preview_id": preview.pk,
                "token": str(preview.token),
                "status": preview.status,
                "seconds_remaining": seconds_remaining,
                "error": error_msg,
                "message": human_messages.get(preview.status, ""),
            },
            status=status.HTTP_200_OK,
        )


class PreviewPingView(APIView):
    """
    POST /api/v1/execution/preview/ping/

    Heartbeat endpoint. Must be called every ~30 s while the student has the
    preview open. Failure to ping within PREVIEW_HEARTBEAT_TIMEOUT_SECONDS
    (default: 120 s) causes the cleanup task to stop the container.

    Request body:
      { "question_id": <int> }

    Response 200:
      { "status": "running", "seconds_remaining": <int> }

    Response 404:
      { "error": "No active preview found." }

    Response 410 (Gone):
      { "error": "Preview has expired.", "status": "expired" }
    """
    permission_classes = [IsAuthenticated, IsStudent]
    throttle_classes = [HeartbeatRateThrottle]

    def post(self, request):
        user = request.user
        question_id = request.data.get("question_id")

        if not question_id:
            return Response(
                {"error": "question_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        PreviewSession = _get_preview_model()

        preview = PreviewSession.objects.filter(
            enrollment__student=user,
            question_id=question_id,
            status__in=[PreviewSession.Status.STARTING, PreviewSession.Status.RUNNING],
        ).select_related("enrollment").first()

        if not preview:
            return Response(
                {"error": "No active preview found for this question."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Wall-clock expiry check
        if preview.is_expired_by_wall_clock:
            from execution.preview_container import stop_preview_container
            try:
                stop_preview_container(preview, expired=True)
            except Exception as exc:
                logger.warning("Error stopping expired preview %d in ping: %s", preview.pk, exc)
            return Response(
                {
                    "error": "Your preview session has expired.",
                    "status": PreviewSession.Status.EXPIRED,
                },
                status=status.HTTP_410_GONE,
            )

        preview.touch()

        seconds_remaining = max(
            0,
            int((preview.expires_at - timezone.now()).total_seconds()),
        )

        return Response(
            {
                "status": preview.status,
                "seconds_remaining": seconds_remaining,
            },
            status=status.HTTP_200_OK,
        )


class PreviewStopView(APIView):
    """
    POST /api/v1/execution/preview/stop/

    Explicitly stop a running preview container. Idempotent — safe to call
    even if already stopped/expired.

    Request body:
      { "question_id": <int> }

    Response 200:
      { "status": "stopped", "message": "Preview stopped." }

    Response 404:
      { "error": "No active preview found." }
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def post(self, request):
        user = request.user
        question_id = request.data.get("question_id")

        if not question_id:
            return Response(
                {"error": "question_id is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        PreviewSession = _get_preview_model()

        preview = PreviewSession.objects.filter(
            enrollment__student=user,
            question_id=question_id,
            status__in=[
                PreviewSession.Status.STARTING,
                PreviewSession.Status.RUNNING,
                PreviewSession.Status.STOPPING,
            ],
        ).select_related("enrollment").first()

        if not preview:
            # Idempotent: already stopped
            return Response(
                {"status": "stopped", "message": "No active preview; nothing to stop."},
                status=status.HTTP_200_OK,
            )

        from execution.preview_container import stop_preview_container
        try:
            stop_preview_container(preview, expired=False)
        except Exception as exc:
            logger.exception("Error stopping preview %d: %s", preview.pk, exc)
            return Response(
                {"error": "Failed to stop preview container. It will be cleaned up automatically."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {"status": "stopped", "message": "Preview stopped successfully."},
            status=status.HTTP_200_OK,
        )


class PreviewMonitoringStatsView(APIView):
    """
    GET /api/v1/execution/preview/admin/stats/

    Administrative endpoint returning operational fleet health metrics:
      - active_count: total running + starting containers
      - starting: containers currently initializing
      - running: containers healthy and active
      - failed: containers that suffered startup or runtime failure
      - expired: containers stopped due to wall-clock or idle timeout
      - stopped: cleanly stopped containers
      - max_capacity: configured platform capacity limit

    Security:
      - Only authenticated users with role=admin may access.
      - Students & non-admin users receive 403 Forbidden.
      - Never exposes container IPs, internal Docker IDs, or host paths.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        PreviewSession = _get_preview_model()
        from django.db.models import Count, Q

        stats = PreviewSession.objects.aggregate(
            starting=Count("id", filter=Q(status=PreviewSession.Status.STARTING)),
            running=Count("id", filter=Q(status=PreviewSession.Status.RUNNING)),
            failed=Count("id", filter=Q(status=PreviewSession.Status.FAILED)),
            expired=Count("id", filter=Q(status=PreviewSession.Status.EXPIRED)),
            stopped=Count("id", filter=Q(status=PreviewSession.Status.STOPPED)),
        )

        active_count = (stats["starting"] or 0) + (stats["running"] or 0)
        max_capacity = getattr(settings, "PREVIEW_MAX_CONCURRENT_CONTAINERS", 30)

        return Response(
            {
                "active_count": active_count,
                "starting": stats["starting"] or 0,
                "running": stats["running"] or 0,
                "failed": stats["failed"] or 0,
                "expired": stats["expired"] or 0,
                "stopped": stats["stopped"] or 0,
                "max_capacity": max_capacity,
            },
            status=status.HTTP_200_OK,
        )
