#!/usr/bin/env python3
"""
Phase 15 Stage 3 — Real Docker Integration Smoke Test.

This script exercises the ACTUAL preview container lifecycle end-to-end
against real Docker, verifying every Stage 3 invariant without mocks.

Checkpoints:
  1. Start a preview through the real backend lifecycle.
  2. Confirm the Docker container is actually created.
  3. Confirm Django starts and reaches READY/healthy state.
  4. Confirm the preview remains alive after start completes.
  5. Confirm heartbeat updates activity.
  6. Stop the preview through the real lifecycle.
  7. Confirm the container is actually removed.
  8. Confirm the preview workspace is cleaned up.
  9. Confirm no public host exposure or unintended network access.
 10. Repeat start/stop to verify cleanup is idempotent.

Requirements:
  - Docker running.
  - `examportal-django:5.0` image present.
  - Django ORM available (run via manage.py shell or with DJANGO_SETTINGS_MODULE).

Usage:
  source venv/bin/activate
  python manage.py shell < tests/smoke_test_preview_docker.py
  
  Or:
  cd backend && python -c "
  import django; import os
  os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
  django.setup()
  exec(open('tests/smoke_test_preview_docker.py').read())
  "
"""

import datetime
import os
import subprocess
import sys
import time

# ── Django bootstrap (if not already set up) ─────────────────────────────────
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()

from django.utils import timezone
from django.test.utils import override_settings

from accounts.models import User
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import Exam, Question, QuestionType, QuestionPaper, ExamEnrollment
from sessions.models import ExamSession
from execution.models import PreviewSession
from execution.preview_container import (
    start_preview_container,
    stop_preview_container,
    _container_is_running,
    _check_dev_server_health,
)
from execution.preview_network import PREVIEW_NETWORK_NAME, ensure_preview_network
from execution.docker_sandbox import get_docker_bin


# ── Styling ──────────────────────────────────────────────────────────────────
class C:
    PASS = "\033[92m✅ PASS\033[0m"
    FAIL = "\033[91m❌ FAIL\033[0m"
    WARN = "\033[93m⚠️  WARN\033[0m"
    INFO = "\033[94mℹ️  INFO\033[0m"
    BOLD = "\033[1m"
    END = "\033[0m"

results = []

def checkpoint(num, desc, passed, detail=""):
    status = C.PASS if passed else C.FAIL
    msg = f"  [{num:>2}] {status}  {desc}"
    if detail:
        msg += f"  →  {detail}"
    print(msg)
    results.append((num, desc, passed, detail))

def section(title):
    print(f"\n{C.BOLD}{'─' * 70}")
    print(f"  {title}")
    print(f"{'─' * 70}{C.END}")


# ── Minimal Django project files for the preview container ───────────────────
# These create a REAL runnable Django project inside the container.
SMOKE_FILES = {
    "manage.py": (
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'project.settings')\n"
        "if __name__ == '__main__':\n"
        "    from django.core.management import execute_from_command_line\n"
        "    execute_from_command_line(sys.argv)\n"
    ),
    "project/__init__.py": "",
    "project/settings.py": (
        "import os\n"
        "BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n"
        "SECRET_KEY = 'smoke-test-key-not-real'\n"
        "DEBUG = True\n"
        "ALLOWED_HOSTS = ['*']\n"
        "INSTALLED_APPS = [\n"
        "    'django.contrib.contenttypes',\n"
        "    'django.contrib.auth',\n"
        "]\n"
        "DATABASES = {\n"
        "    'default': {\n"
        "        'ENGINE': 'django.db.backends.sqlite3',\n"
        "        'NAME': '/tmp/smoke_db.sqlite3',\n"
        "    }\n"
        "}\n"
        "ROOT_URLCONF = 'project.urls'\n"
        "DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'\n"
    ),
    "project/urls.py": (
        "from django.http import JsonResponse\n"
        "from django.urls import path\n"
        "def health(request):\n"
        "    return JsonResponse({'status': 'ok', 'smoke': True})\n"
        "urlpatterns = [path('', health)]\n"
    ),
}


# ── Setup: create DB objects in a transaction so we can rollback ─────────────
from django.db import transaction


def _setup_objects():
    """Create all necessary DB objects for the smoke test."""
    # Use unique suffixes to avoid collisions with existing data
    suffix = f"_smoke_{int(time.time())}"
    
    admin = User.objects.create_superuser(
        email=f"smoke_admin{suffix}@test.local", password="smokepw"
    )
    student = User.objects.create_user(
        email=f"smoke_student{suffix}@test.local", password="smokepw", role="student"
    )
    faculty = User.objects.create_user(
        email=f"smoke_fac{suffix}@test.local", password="smokepw", role="faculty"
    )
    dept = Department.objects.create(name=f"SmokeCS{suffix}", code=f"SC{suffix[:4]}")
    prog = Program.objects.create(name=f"SmokeBT{suffix}", code=f"SB{suffix[:4]}", department=dept)
    subj = Subject.objects.create(name=f"SmokeWb{suffix}", code=f"SW{suffix[:4]}", department=dept)
    StudentAcademicEnrollment.objects.create(
        student=student, department=dept, program=prog,
        current_semester=3, is_active=True,
    )
    paper = QuestionPaper.objects.create(
        title=f"Smoke Paper{suffix}", subject=subj, department=dept,
        program=prog, created_by=faculty, version=1,
    )
    now = timezone.now()
    exam = Exam.objects.create(
        title=f"Smoke Exam{suffix}",
        subject=subj,
        question_paper=paper,
        question_paper_version=1,
        scheduled_start=now - timezone.timedelta(minutes=10),
        scheduled_end=now + timezone.timedelta(hours=2),
        duration_seconds=7200,
        is_published=True,
        created_by=admin,
    )
    q = Question.objects.create(
        exam=exam, order=1, title="Smoke Django Q",
        statement="Smoke test question.",
        question_type=QuestionType.DJANGO,
        marks=10,
        type_config={
            "starter_files": [
                {"path": "manage.py", "content": SMOKE_FILES["manage.py"], "is_protected": True},
                {"path": "project/settings.py", "content": SMOKE_FILES["project/settings.py"], "is_protected": False},
            ],
        },
    )
    enrollment = ExamEnrollment.objects.create(exam=exam, student=student)
    session = ExamSession.objects.create(
        enrollment=enrollment,
        started_at=now - timezone.timedelta(minutes=5),
        expires_at=now + timezone.timedelta(hours=1, minutes=55),
        status=ExamSession.Status.ACTIVE,
    )
    return admin, student, faculty, dept, prog, subj, paper, exam, q, enrollment, session


def _cleanup_objects(admin, student, faculty, dept, prog, subj, paper, exam, q, enrollment, session):
    """Clean up DB objects created during the smoke test."""
    # Delete in reverse dependency order
    PreviewSession.objects.filter(enrollment=enrollment).delete()
    session.delete()
    enrollment.delete()
    q.delete()
    exam.delete()
    paper.delete()
    StudentAcademicEnrollment.objects.filter(student=student).delete()
    subj.delete()
    prog.delete()
    dept.delete()
    for u in [admin, student, faculty]:
        u.delete()


# ═════════════════════════════════════════════════════════════════════════════
# MAIN SMOKE TEST
# ═════════════════════════════════════════════════════════════════════════════

def run_smoke_test():
    docker_bin = get_docker_bin()
    if not docker_bin:
        print(f"\n{C.FAIL}  Docker binary not found. Cannot run smoke test.")
        return False

    print(f"\n{C.BOLD}Phase 15 Stage 3 — Docker Integration Smoke Test{C.END}")
    print(f"  Docker: {docker_bin}")
    print(f"  Image:  examportal-django:5.0")
    print(f"  Time:   {timezone.now().isoformat()}")

    # ── Setup ─────────────────────────────────────────────────────────────────
    section("Setup: Creating DB objects")
    objs = _setup_objects()
    admin, student, faculty, dept, prog, subj, paper, exam, q, enrollment, session = objs
    print(f"  {C.INFO}  Student: {student.email}")
    print(f"  {C.INFO}  Exam:    {exam.title}")
    print(f"  {C.INFO}  Question: {q.title} (type={q.question_type})")

    preview1 = None
    preview2 = None
    all_passed = True

    try:
        # ══════════════════════════════════════════════════════════════════════
        # CYCLE 1: Full start → verify → stop
        # ══════════════════════════════════════════════════════════════════════
        section("Cycle 1: Start Preview Container")

        # Create PreviewSession
        now = timezone.now()
        preview1 = PreviewSession.objects.create(
            enrollment=enrollment,
            exam_session=session,
            question=q,
            status=PreviewSession.Status.STARTING,
            expires_at=now + datetime.timedelta(hours=1),
        )
        print(f"  {C.INFO}  PreviewSession PK={preview1.pk}, token={preview1.token}")

        # ── CP 1: Start through real lifecycle ────────────────────────────────
        t0 = time.monotonic()
        success, error = start_preview_container(preview1, SMOKE_FILES)
        elapsed = time.monotonic() - t0
        
        checkpoint(1, "Start preview through real lifecycle",
                   success,
                   f"{'✓ started' if success else f'✗ {error}'} in {elapsed:.1f}s")

        if not success:
            print(f"\n  {C.FAIL}  Cannot continue — container failed to start.")
            print(f"         Error: {error}")
            all_passed = False
            return False

        preview1.refresh_from_db()

        # ── CP 2: Docker container actually exists ────────────────────────────
        container_exists = _container_is_running(docker_bin, preview1.container_name)
        checkpoint(2, "Docker container actually exists and is running",
                   container_exists,
                   f"container={preview1.container_name}")

        # ── CP 3: Django dev server is healthy ────────────────────────────────
        healthy = _check_dev_server_health(docker_bin, preview1.container_name)
        checkpoint(3, "Django dev server is healthy (responds to HTTP)",
                   healthy)

        # ── CP 4: Preview remains alive after start ───────────────────────────
        time.sleep(2)  # Brief pause to confirm it doesn't die immediately
        still_running = _container_is_running(docker_bin, preview1.container_name)
        checkpoint(4, "Preview container remains alive 2s after start",
                   still_running)

        # Verify DB state is RUNNING
        preview1.refresh_from_db()
        checkpoint(4.1, "DB status is RUNNING",
                   preview1.status == PreviewSession.Status.RUNNING,
                   f"status={preview1.status}")
        checkpoint(4.2, "Container IP assigned on preview network",
                   preview1.container_ip is not None,
                   f"ip={preview1.container_ip}")
        checkpoint(4.3, "Workspace directory exists on host",
                   os.path.isdir(preview1.workspace_path),
                   f"path={preview1.workspace_path}")

        # ── CP 5: Heartbeat updates last_activity_at ──────────────────────────
        section("Checkpoint 5: Heartbeat")
        old_activity = preview1.last_activity_at
        time.sleep(1)
        touch_result = preview1.touch()
        preview1.refresh_from_db()
        checkpoint(5, "Heartbeat (touch) updates last_activity_at",
                   touch_result and preview1.last_activity_at > old_activity,
                   f"old={old_activity.isoformat()} → new={preview1.last_activity_at.isoformat()}")

        # ── CP 9: No public host exposure ─────────────────────────────────────
        section("Checkpoint 9: Network Isolation")
        
        # 9a: Container has no published ports
        port_result = subprocess.run(
            [docker_bin, "inspect", "--format",
             "{{range $p, $conf := .NetworkSettings.Ports}}{{$p}}={{$conf}}{{end}}",
             preview1.container_name],
            capture_output=True, text=True, timeout=8,
        )
        port_bindings = port_result.stdout.strip()
        no_published_ports = "<nil>" in port_bindings or port_bindings == "" or "HostPort" not in port_bindings
        checkpoint(9.1, "No published ports (no --publish)",
                   no_published_ports,
                   f"ports={port_bindings[:100] if port_bindings else '(none)'}")

        # 9b: Container is on the internal preview network
        net_result = subprocess.run(
            [docker_bin, "inspect", "--format",
             "{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}",
             preview1.container_name],
            capture_output=True, text=True, timeout=8,
        )
        networks = net_result.stdout.strip().split()
        on_preview_net = PREVIEW_NETWORK_NAME in networks
        not_on_default = "testportal_default" not in networks
        checkpoint(9.2, f"Container on '{PREVIEW_NETWORK_NAME}' network",
                   on_preview_net,
                   f"networks={networks}")
        checkpoint(9.3, "Container NOT on testportal_default (prod DB/Redis)",
                   not_on_default,
                   f"networks={networks}")

        # 9c: Network has --internal flag
        net_inspect = subprocess.run(
            [docker_bin, "network", "inspect", "--format", "{{.Internal}}",
             PREVIEW_NETWORK_NAME],
            capture_output=True, text=True, timeout=8,
        )
        is_internal = net_inspect.stdout.strip().lower() == "true"
        checkpoint(9.4, "Preview network has --internal flag (no internet)",
                   is_internal,
                   f"internal={net_inspect.stdout.strip()}")

        # 9d: Container runs as non-root (UID 1000)
        uid_result = subprocess.run(
            [docker_bin, "exec", preview1.container_name, "id", "-u"],
            capture_output=True, text=True, timeout=8,
        )
        uid = uid_result.stdout.strip()
        checkpoint(9.5, "Container runs as non-root (UID 1000)",
                   uid == "1000",
                   f"uid={uid}")

        # 9e: Container has read-only root FS
        ro_result = subprocess.run(
            [docker_bin, "inspect", "--format", "{{.HostConfig.ReadonlyRootfs}}",
             preview1.container_name],
            capture_output=True, text=True, timeout=8,
        )
        is_readonly = ro_result.stdout.strip().lower() == "true"
        checkpoint(9.6, "Container root filesystem is read-only",
                   is_readonly,
                   f"ReadonlyRootfs={ro_result.stdout.strip()}")

        # 9f: No dangerous capabilities
        caps_result = subprocess.run(
            [docker_bin, "inspect", "--format",
             "CapAdd={{.HostConfig.CapAdd}} CapDrop={{.HostConfig.CapDrop}}",
             preview1.container_name],
            capture_output=True, text=True, timeout=8,
        )
        caps = caps_result.stdout.strip()
        checkpoint(9.7, "Capabilities: drop ALL, add only NET_BIND_SERVICE",
                   "ALL" in caps and "NET_BIND_SERVICE" in caps,
                   caps)

        # 9g: no-new-privileges
        sec_result = subprocess.run(
            [docker_bin, "inspect", "--format",
             "{{.HostConfig.SecurityOpt}}",
             preview1.container_name],
            capture_output=True, text=True, timeout=8,
        )
        has_no_new_priv = "no-new-privileges" in sec_result.stdout
        checkpoint(9.8, "SecurityOpt includes no-new-privileges",
                   has_no_new_priv,
                   f"SecurityOpt={sec_result.stdout.strip()}")

        # 9h: Verify container cannot reach the internet
        inet_result = subprocess.run(
            [docker_bin, "exec", preview1.container_name,
             "sh", "-c",
             "python3 -c \"import urllib.request; urllib.request.urlopen('http://1.1.1.1', timeout=3)\" 2>&1 || echo BLOCKED"],
            capture_output=True, text=True, timeout=15,
        )
        internet_blocked = "BLOCKED" in inet_result.stdout or inet_result.returncode != 0
        checkpoint(9.9, "Container cannot reach internet (1.1.1.1 blocked)",
                   internet_blocked,
                   f"exit={inet_result.returncode}")

        # ══════════════════════════════════════════════════════════════════════
        # CP 6: Stop through real lifecycle
        # ══════════════════════════════════════════════════════════════════════
        section("Checkpoint 6–8: Stop and Cleanup")
        saved_container_name = preview1.container_name
        saved_workspace = preview1.workspace_path

        stop_preview_container(preview1, expired=False)
        preview1.refresh_from_db()

        checkpoint(6, "Stop preview through real lifecycle",
                   preview1.status == PreviewSession.Status.STOPPED,
                   f"status={preview1.status}")

        # ── CP 7: Container actually removed ──────────────────────────────────
        container_gone = not _container_is_running(docker_bin, saved_container_name)
        # Also verify docker inspect fails
        inspect_result = subprocess.run(
            [docker_bin, "inspect", saved_container_name],
            capture_output=True, timeout=8,
        )
        fully_removed = inspect_result.returncode != 0
        checkpoint(7, "Docker container actually removed (not just stopped)",
                   container_gone and fully_removed,
                   f"running={not container_gone}, inspectable={not fully_removed}")

        # ── CP 8: Workspace cleaned up ────────────────────────────────────────
        workspace_gone = not os.path.exists(saved_workspace)
        checkpoint(8, "Preview workspace directory cleaned up",
                   workspace_gone,
                   f"path={saved_workspace} exists={not workspace_gone}")

        # ══════════════════════════════════════════════════════════════════════
        # CP 10: Repeat start/stop — idempotency
        # ══════════════════════════════════════════════════════════════════════
        section("Checkpoint 10: Idempotent Start/Stop Cycle 2")

        preview2 = PreviewSession.objects.create(
            enrollment=enrollment,
            exam_session=session,
            question=q,
            status=PreviewSession.Status.STARTING,
            expires_at=timezone.now() + datetime.timedelta(hours=1),
        )

        t0 = time.monotonic()
        success2, error2 = start_preview_container(preview2, SMOKE_FILES)
        elapsed2 = time.monotonic() - t0
        checkpoint(10.1, "Second start succeeds after first cleanup",
                   success2,
                   f"{'✓' if success2 else f'✗ {error2}'} in {elapsed2:.1f}s")

        if success2:
            preview2.refresh_from_db()
            running2 = _container_is_running(docker_bin, preview2.container_name)
            checkpoint(10.2, "Second container is running",
                       running2)

            saved_name2 = preview2.container_name
            saved_ws2 = preview2.workspace_path

            stop_preview_container(preview2, expired=False)
            preview2.refresh_from_db()

            checkpoint(10.3, "Second stop succeeds",
                       preview2.status == PreviewSession.Status.STOPPED,
                       f"status={preview2.status}")

            gone2 = not _container_is_running(docker_bin, saved_name2)
            ws_gone2 = not os.path.exists(saved_ws2)
            checkpoint(10.4, "Second container removed and workspace cleaned",
                       gone2 and ws_gone2)

            # Idempotent: calling stop again should not error
            try:
                stop_preview_container(preview2, expired=False)
                checkpoint(10.5, "Third stop (idempotent) does not error",
                           True)
            except Exception as exc:
                checkpoint(10.5, "Third stop (idempotent) does not error",
                           False, str(exc))

    except Exception as exc:
        import traceback
        print(f"\n  {C.FAIL}  UNEXPECTED EXCEPTION: {exc}")
        traceback.print_exc()
        all_passed = False

    finally:
        # ── Aggressive cleanup ────────────────────────────────────────────────
        section("Cleanup")
        docker_bin = get_docker_bin()
        
        # Remove any containers that might still exist
        for p in [preview1, preview2]:
            if p and p.container_name:
                try:
                    subprocess.run(
                        [docker_bin, "rm", "-f", p.container_name],
                        capture_output=True, timeout=10,
                    )
                except Exception:
                    pass
            if p and p.workspace_path and os.path.exists(p.workspace_path):
                import shutil
                shutil.rmtree(p.workspace_path, ignore_errors=True)

        # Clean up DB objects
        try:
            _cleanup_objects(*objs)
            print(f"  {C.INFO}  DB objects cleaned up.")
        except Exception as exc:
            print(f"  {C.WARN}  DB cleanup error (non-fatal): {exc}")

    # ── Summary ───────────────────────────────────────────────────────────────
    section("SUMMARY")
    passed = sum(1 for _, _, p, _ in results if p)
    failed = sum(1 for _, _, p, _ in results if not p)
    total = len(results)
    
    print(f"  Total checkpoints: {total}")
    print(f"  Passed: {C.PASS.replace('PASS', str(passed))}")
    print(f"  Failed: {C.FAIL.replace('FAIL', str(failed)) if failed else '0'}")
    
    if failed:
        print(f"\n  {C.BOLD}Failed checkpoints:{C.END}")
        for num, desc, p, detail in results:
            if not p:
                print(f"    [{num:>5}] {desc}: {detail}")
    
    all_passed = failed == 0
    if all_passed:
        print(f"\n  {C.BOLD}{C.PASS}  Stage 3 is SAFE to hand off to Stage 4.{C.END}")
    else:
        print(f"\n  {C.BOLD}{C.FAIL}  Stage 3 has failures. Do NOT proceed to Stage 4.{C.END}")
    
    return all_passed


# ── Entry point ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    success = run_smoke_test()
    sys.exit(0 if success else 1)
else:
    # Running via `python manage.py shell < script.py`
    run_smoke_test()
