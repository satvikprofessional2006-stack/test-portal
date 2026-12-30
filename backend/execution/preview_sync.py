"""
Preview File Sync — Phase 15 Stage 6.

Synchronizes changed project files into an EXISTING running preview container's
workspace directory. The Django dev server is then restarted so the student sees
updated output in the iframe WITHOUT needing to manually restart the preview.

Architecture:
  ┌─────────────────────────────────────────────────────┐
  │  Browser (DjangoPreviewPane)                        │
  │  POST /execution/preview/sync/                      │
  │  { question_id, files: { "path": "content", ... } } │
  └──────────────────┬──────────────────────────────────┘
                     │  (debounced ~400ms by frontend)
                     ▼
  ┌──────────────────────────────────────────────────────┐
  │  PreviewSyncView                                     │
  │  1. Auth + session + ownership + question guards     │
  │  2. Preview must be RUNNING                          │
  │  3. Path sanitization (reuse scaffold rules)         │
  │  4. Write ONLY changed files to workspace_path       │
  │  5. Touch manage.py to trigger auto-reload           │
  │     (or send SIGHUP to Django dev server)            │
  │  6. Touch last_activity_at (heartbeat extension)     │
  └──────────────────────────────────────────────────────┘

Security invariants (unchanged from Stage 3/4):
  - No container IP, port, or Docker metadata returned to browser.
  - All path validation uses the same sanitize_relative_path() from scaffold.
  - Protected files cannot be overwritten via sync.
  - Files cannot escape /workspace via traversal.
  - Student can only sync to their OWN running preview.
"""

import logging
import os
from typing import Dict

from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsStudent
from exams.models import Question, QuestionType
from exams.scaffold import sanitize_relative_path, DEFAULT_CONSTRAINTS
from sessions.views import get_active_session

logger = logging.getLogger(__name__)

# Maximum number of files per sync request (much lower than start — only changed files)
_MAX_SYNC_FILES = 30

# Maximum individual file size during sync (same as scaffold default)
_MAX_SYNC_FILE_SIZE = getattr(settings, "PREVIEW_SYNC_MAX_FILE_SIZE", 1_048_576)  # 1 MB

# Question types eligible for sync (same as start)
_PREVIEW_QUESTION_TYPES = {QuestionType.DJANGO}


def _sync_files_to_workspace(
    workspace_path: str,
    files: Dict[str, str],
    question,
) -> tuple:
    """
    Write changed files into the existing workspace directory.

    Returns (synced_count: int, error: str | None).

    Security:
      - Every path is sanitized through scaffold.sanitize_relative_path().
      - Protected files are rejected (student cannot overwrite manage.py etc.).
      - Target path is verified to be contained within workspace_path.
      - The entrypoint script (_preview_start.sh) cannot be overwritten.
    """
    workspace_abs = os.path.abspath(workspace_path)
    type_config = question.type_config or {}
    starter_files = type_config.get("starter_files") or []

    # Build protected-file set
    protected_paths = set()
    for sf in starter_files:
        if sf.get("is_protected"):
            norm = os.path.normpath(sf["path"].replace("\\", "/")).lstrip("/")
            protected_paths.add(norm)

    # The entrypoint script is always protected
    protected_paths.add("_preview_start.sh")

    synced = 0
    constraints = {**DEFAULT_CONSTRAINTS, **(type_config.get("submission_constraints") or {})}

    for raw_path, content in files.items():
        # 1. Block protected files before path sanitization
        norm = os.path.normpath(raw_path.replace("\\", "/")).lstrip("/")
        if norm in protected_paths:
            return 0, f"Cannot modify protected file: '{norm}'"

        # 2. Validate path through scaffold sanitizer
        try:
            clean_path = sanitize_relative_path(raw_path, constraints)
        except Exception as e:
            err_msg = str(e.detail.get("path") if hasattr(e, "detail") else e)
            return 0, f"Invalid file path '{raw_path}': {err_msg}"

        # Belt-and-suspenders protected check on sanitized path
        if clean_path in protected_paths:
            return 0, f"Cannot modify protected file: '{clean_path}'"

        # 3. Validate content
        if not isinstance(content, str):
            return 0, f"Content for '{clean_path}' must be a string."

        c_size = len(content.encode("utf-8"))
        if c_size > _MAX_SYNC_FILE_SIZE:
            return 0, f"File '{clean_path}' exceeds maximum size ({_MAX_SYNC_FILE_SIZE} bytes)."

        # 4. Containment check
        target = os.path.abspath(os.path.join(workspace_path, clean_path))
        if not target.startswith(workspace_abs):
            logger.warning("Sync path escape attempt blocked: %s -> %s", raw_path, target)
            return 0, f"Invalid file path: '{raw_path}'"

        # 5. Write file
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as f:
            f.write(content)
        synced += 1

    return synced, None


def _trigger_dev_server_reload(workspace_path: str) -> None:
    """
    Ensure the Django dev server auto-reloader detects file modifications
    by updating the mtime on manage.py. Django's StatReloader polls
    watched files and restarts the server process cleanly.
    """
    manage_py = os.path.join(workspace_path, "manage.py")
    if os.path.exists(manage_py):
        try:
            os.utime(manage_py, None)
        except OSError:
            pass


class PreviewSyncView(APIView):
    """
    POST /api/v1/execution/preview/sync/

    Synchronize changed project files into a RUNNING preview container.
    Does NOT create a new container — reuses the existing one.

    Request body:
      {
        "question_id": <int>,
        "files": { "<relative_path>": "<content>", ... }
      }

    Response 200:
      { "synced": <int>, "message": "Files synchronized." }

    Response 400: validation failure
    Response 403: auth/session/ownership failure
    Response 404: no running preview
    Response 409: preview not in RUNNING state
    """
    permission_classes = [IsAuthenticated, IsStudent]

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
                {"error": "files must be a non-empty object mapping relative paths to content."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(files) > _MAX_SYNC_FILES:
            return Response(
                {"error": f"Too many files in sync request. Maximum is {_MAX_SYNC_FILES}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 2. Active ExamSession guard ───────────────────────────────────────
        exam_session = get_active_session(user)
        if not exam_session:
            return Response(
                {"error": "No active exam session."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if exam_session.is_expired:
            return Response(
                {"error": "Your exam session has expired."},
                status=status.HTTP_403_FORBIDDEN,
            )

        enrollment = exam_session.enrollment

        # ── 3. Question validation ────────────────────────────────────────────
        try:
            question = Question.objects.select_related("exam").get(pk=question_id)
        except Question.DoesNotExist:
            return Response(
                {"error": "Question not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Ownership: question must belong to the enrolled exam
        if not Question.objects.filter(pk=question.pk, exam=enrollment.exam).exists():
            return Response(
                {"error": "Question does not belong to your enrolled exam."},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Type guard: only Django questions
        if question.question_type not in _PREVIEW_QUESTION_TYPES:
            return Response(
                {"error": "File sync is only available for Django preview questions."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 4. Find RUNNING preview session ───────────────────────────────────
        from execution.models import PreviewSession

        preview = PreviewSession.objects.filter(
            enrollment=enrollment,
            question=question,
            enrollment__student=user,
            status=PreviewSession.Status.RUNNING,
        ).first()

        if not preview:
            return Response(
                {"error": "No running preview found for this question. Start a preview first."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Wall-clock expiry check
        if preview.is_expired_by_wall_clock:
            from execution.preview_container import stop_preview_container
            try:
                stop_preview_container(preview, expired=True)
            except Exception:
                pass
            return Response(
                {"error": "Preview session has expired.", "status": "expired"},
                status=status.HTTP_410_GONE,
            )

        # ── 5. Validate workspace exists ──────────────────────────────────────
        workspace = preview.workspace_path
        if not workspace or not os.path.isdir(workspace):
            return Response(
                {"error": "Preview workspace not found. Please restart the preview."},
                status=status.HTTP_409_CONFLICT,
            )

        # ── 6. Sync files ─────────────────────────────────────────────────────
        synced, sync_error = _sync_files_to_workspace(workspace, files, question)
        if sync_error:
            return Response(
                {"error": sync_error},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── 7. Trigger reload + extend heartbeat ──────────────────────────────
        _trigger_dev_server_reload(workspace)
        preview.touch()

        logger.info(
            "Preview %s synced %d file(s) for Q%d",
            preview.token, synced, question.pk,
        )

        return Response(
            {
                "synced": synced,
                "message": f"{synced} file(s) synchronized successfully.",
                "status": preview.status,
            },
            status=status.HTTP_200_OK,
        )
