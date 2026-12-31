#!/usr/bin/env python3
"""
Phase 15 Stage 4 — Real Docker Integration Smoke Test for Secure HTTP Proxy.

Exercises the real preview proxy layer end-to-end against an actual running
Docker preview container.

Checkpoints:
  1. Start a real Stage 3 preview container.
  2. Call the new proxy endpoint: GET /
  3. Verify Django HTML is returned through the proxy.
  4. Test a custom Django route (/route/test/).
  5. Test a POST route (/submit/) with form payload.
  6. Verify redirects remain proxied (Location header rewritten).
  7. Verify no direct container IP/port is exposed to the client.
  8. Verify iframe compatibility header (X-Frame-Options rewritten to SAMEORIGIN).
  9. Stop preview container.
 10. Verify proxy returns controlled 410/503 response after stop.
 11. Verify container and workspace are cleanly removed.
"""

import datetime
import json
import os
import subprocess
import sys
import time

# ── Django bootstrap ─────────────────────────────────────────────────────────
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()

from django.conf import settings
if "testserver" not in settings.ALLOWED_HOSTS:
    settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]

from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from academic.models import Department, Program, Subject, StudentAcademicEnrollment
from exams.models import Exam, Question, QuestionType, QuestionPaper, ExamEnrollment
from sessions.models import ExamSession
from execution.models import PreviewSession
from execution.preview_container import (
    start_preview_container,
    stop_preview_container,
    _container_is_running,
)
from execution.docker_sandbox import get_docker_bin


class C:
    PASS = "\033[92m✅ PASS\033[0m"
    FAIL = "\033[91m❌ FAIL\033[0m"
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


# ── Files for real Django project inside container ───────────────────────────
PROXY_TEST_FILES = {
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
        "SECRET_KEY = 'stage4-proxy-real-smoke-key'\n"
        "DEBUG = True\n"
        "ALLOWED_HOSTS = ['*']\n"
        "INSTALLED_APPS = [\n"
        "    'django.contrib.contenttypes',\n"
        "    'django.contrib.auth',\n"
        "]\n"
        "MIDDLEWARE = [\n"
        "    'django.middleware.security.SecurityMiddleware',\n"
        "    'django.middleware.clickjacking.XFrameOptionsMiddleware',\n"
        "]\n"
        "DATABASES = {\n"
        "    'default': {\n"
        "        'ENGINE': 'django.db.backends.sqlite3',\n"
        "        'NAME': '/tmp/smoke_proxy_db.sqlite3',\n"
        "    }\n"
        "}\n"
        "ROOT_URLCONF = 'project.urls'\n"
        "DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'\n"
        "X_FRAME_OPTIONS = 'DENY'\n"
    ),
    "project/urls.py": (
        "from django.http import HttpResponse, JsonResponse, HttpResponseRedirect\n"
        "from django.urls import path\n"
        "from django.views.decorators.csrf import csrf_exempt\n"
        "\n"
        "def home(request):\n"
        "    html = '<html><head><title>Preview App</title></head><body><h1>Hello from Django Preview</h1><p>Running live</p></body></html>'\n"
        "    resp = HttpResponse(html, content_type='text/html')\n"
        "    resp.set_cookie('stage4_cookie', 'preview_val_987', path='/')\n"
        "    return resp\n"
        "\n"
        "def route_test(request):\n"
        "    return JsonResponse({'route': 'test', 'working': True, 'method': request.method})\n"
        "\n"
        "def redirect_test(request):\n"
        "    return HttpResponseRedirect('/route/test/')\n"
        "\n"
        "@csrf_exempt\n"
        "def submit_test(request):\n"
        "    return JsonResponse({\n"
        "        'submitted': True,\n"
        "        'user_input': request.POST.get('user_input', ''),\n"
        "        'origin': request.headers.get('Origin', ''),\n"
        "    })\n"
        "\n"
        "def static_test(request):\n"
        "    return HttpResponse('body { color: blue; }', content_type='text/css')\n"
        "\n"
        "urlpatterns = [\n"
        "    path('', home),\n"
        "    path('route/test/', route_test),\n"
        "    path('redirect/test/', redirect_test),\n"
        "    path('submit/', submit_test),\n"
        "    path('static/css/test.css', static_test),\n"
        "]\n"
    ),
}


def _setup_objects():
    suffix = f"_proxy_{int(time.time())}"
    admin = User.objects.create_superuser(email=f"p_admin{suffix}@test.local", password="pw")
    student = User.objects.create_user(email=f"p_student{suffix}@test.local", password="pw", role="student")
    faculty = User.objects.create_user(email=f"p_fac{suffix}@test.local", password="pw", role="faculty")
    dept = Department.objects.create(name=f"CS{suffix}", code=f"C{suffix[:4]}")
    prog = Program.objects.create(name=f"BT{suffix}", code=f"B{suffix[:4]}", department=dept)
    subj = Subject.objects.create(name=f"WB{suffix}", code=f"W{suffix[:4]}", department=dept)
    StudentAcademicEnrollment.objects.create(student=student, department=dept, program=prog, current_semester=3, is_active=True)
    paper = QuestionPaper.objects.create(title=f"Paper{suffix}", subject=subj, department=dept, program=prog, created_by=faculty, version=1)
    now = timezone.now()
    exam = Exam.objects.create(
        title=f"Exam{suffix}", subject=subj, question_paper=paper, question_paper_version=1,
        scheduled_start=now - timezone.timedelta(minutes=10),
        scheduled_end=now + timezone.timedelta(hours=2),
        duration_seconds=7200, is_published=True, created_by=admin,
    )
    q = Question.objects.create(
        exam=exam, order=1, title="Proxy Question", statement="Test proxy.",
        question_type=QuestionType.DJANGO, marks=10,
    )
    enrollment = ExamEnrollment.objects.create(exam=exam, student=student)
    session = ExamSession.objects.create(
        enrollment=enrollment, started_at=now - timezone.timedelta(minutes=5),
        expires_at=now + timezone.timedelta(hours=1, minutes=55), status=ExamSession.Status.ACTIVE,
    )
    return admin, student, faculty, dept, prog, subj, paper, exam, q, enrollment, session


def _cleanup_objects(admin, student, faculty, dept, prog, subj, paper, exam, q, enrollment, session):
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


def run_real_docker_proxy_smoke_test():
    docker_bin = get_docker_bin()
    if not docker_bin:
        print(f"\n{C.FAIL} Docker binary not found.")
        return False

    print(f"\n{C.BOLD}Phase 15 Stage 4 — Real Docker Integration Smoke Test{C.END}")
    print(f"  Docker: {docker_bin}")
    print(f"  Time:   {timezone.now().isoformat()}")

    section("Setup: Preparing DB Entities")
    objs = _setup_objects()
    admin, student, faculty, dept, prog, subj, paper, exam, q, enrollment, session = objs

    client = APIClient()
    client.force_authenticate(user=student)

    preview = None
    all_ok = True

    try:
        # ── 1. Start Preview Container ────────────────────────────────────────
        section("Step 1: Start Real Preview Container")
        now = timezone.now()
        preview = PreviewSession.objects.create(
            enrollment=enrollment,
            exam_session=session,
            question=q,
            status=PreviewSession.Status.STARTING,
            expires_at=now + datetime.timedelta(hours=1),
        )

        t0 = time.monotonic()
        started, start_err = start_preview_container(preview, PROXY_TEST_FILES)
        elapsed = time.monotonic() - t0

        checkpoint(1, "Start preview container via real lifecycle",
                   started, f"running in {elapsed:.1f}s (ip={preview.container_ip})")

        if not started:
            print(f"  {C.FAIL} Startup failed: {start_err}")
            return False

        preview.refresh_from_db()
        token = str(preview.token)
        base_proxy_url = f"/api/v1/preview/proxy/{token}/"

        # ── 2. GET / (Django HTML) ────────────────────────────────────────────
        section("Step 2: Proxy GET / (HTML Page)")
        resp = client.get(base_proxy_url)
        is_200 = resp.status_code == 200
        has_html = b"Hello from Django Preview" in resp.content
        checkpoint(2, "Proxy forwards GET / and returns 200 HTML",
                   is_200 and has_html,
                   f"status={resp.status_code}, content_length={len(resp.content)}")

        # ── 3. Cookie Scoping ─────────────────────────────────────────────────
        section("Step 3: Preview Cookie Scoping")
        has_cookie = "stage4_cookie" in resp.cookies
        cookie_path_scoped = False
        if has_cookie:
            cookie_path = resp.cookies["stage4_cookie"]["path"]
            cookie_path_scoped = cookie_path.startswith(f"/api/v1/preview/proxy/{token}/")
        checkpoint(3, "Preview cookie has Path scoped to proxy route",
                   has_cookie and cookie_path_scoped,
                   f"cookie_path={resp.cookies.get('stage4_cookie', {}).get('path', 'none')}")

        # ── 4. Iframe Compatibility ───────────────────────────────────────────
        section("Step 4: Iframe Security Header (X-Frame-Options)")
        x_frame = resp.headers.get("X-Frame-Options", "")
        # Django sent DENY, proxy must rewrite to SAMEORIGIN for iframe compatibility
        checkpoint(4, "X-Frame-Options DENY rewritten to SAMEORIGIN",
                   x_frame == "SAMEORIGIN",
                   f"X-Frame-Options={x_frame}")

        # ── 5. Custom Django Route (JSON) ─────────────────────────────────────
        section("Step 5: Proxy GET /route/test/ (JSON API)")
        route_url = f"/api/v1/preview/proxy/{token}/route/test/"
        resp_route = client.get(route_url)
        route_json = resp_route.json() if resp_route.status_code == 200 else {}
        checkpoint(5, "Proxy forwards subpath route /route/test/ (JSON)",
                   resp_route.status_code == 200 and route_json.get("working") is True,
                   f"status={resp_route.status_code}, json={route_json}")

        # ── 6. POST Route with Form Payload ───────────────────────────────────
        section("Step 6: Proxy POST /submit/ (Form Payload)")
        submit_url = f"/api/v1/preview/proxy/{token}/submit/"
        resp_post = client.post(submit_url, data={"user_input": "Stage 4 Verified"})
        post_json = resp_post.json() if resp_post.status_code == 200 else {}
        checkpoint(6, "Proxy forwards POST request with body to container",
                   resp_post.status_code == 200 and post_json.get("user_input") == "Stage 4 Verified",
                   f"status={resp_post.status_code}, response={post_json}")

        # ── 7. Redirect Rewriting ─────────────────────────────────────────────
        section("Step 7: Redirect Rewriting (Location Header)")
        redir_url = f"/api/v1/preview/proxy/{token}/redirect/test/"
        resp_redir = client.get(redir_url)
        loc = resp_redir.headers.get("Location", "")
        expected_loc = f"/api/v1/preview/proxy/{token}/route/test/"
        checkpoint(7, "Redirect Location header rewritten to proxy route",
                   resp_redir.status_code == 302 and loc == expected_loc,
                   f"status={resp_redir.status_code}, Location={loc}")

        # ── 8. No Direct IP Exposure ──────────────────────────────────────────
        section("Step 8: Network Address Secrecy")
        ip_leaked = (
            preview.container_ip in loc or
            preview.container_ip in str(resp.content) or
            preview.container_ip in resp.headers.get("Host", "")
        )
        checkpoint(8, "Direct container IP is NOT exposed in response or headers",
                   not ip_leaked,
                   f"container_ip={preview.container_ip}")

        # ── 9. Static Asset Loading ───────────────────────────────────────────
        section("Step 9: Static Asset Loading")
        static_url = f"/api/v1/preview/proxy/{token}/static/css/test.css"
        resp_static = client.get(static_url)
        checkpoint(9, "Proxy forwards static file request",
                   resp_static.status_code == 200 and b"body { color: blue; }" in resp_static.content,
                   f"status={resp_static.status_code}, Content-Type={resp_static.get('Content-Type')}")

        # ── 10. Stop Preview Container ────────────────────────────────────────
        section("Step 10: Stop Container & Verify Post-Stop Proxy Behavior")
        stop_preview_container(preview)
        preview.refresh_from_db()

        # Call proxy again after container stopped
        resp_after_stop = client.get(base_proxy_url)
        checkpoint(10.1, "Proxy returns 410 Gone after container is stopped",
                   resp_after_stop.status_code == 410,
                   f"status={resp_after_stop.status_code}")

        # Verify container actually stopped in Docker
        running_after = _container_is_running(docker_bin, preview.container_name)
        checkpoint(10.2, "Docker container was removed after stop",
                   not running_after,
                   f"container={preview.container_name}")

        workspace_cleaned = not os.path.exists(preview.workspace_path)
        checkpoint(10.3, "Workspace directory was removed from host",
                   workspace_cleaned,
                   f"workspace={preview.workspace_path}")

    except Exception as exc:
        print(f"\n{C.FAIL} Exception during smoke test: {exc}")
        import traceback
        traceback.print_exc()
        all_ok = False
    finally:
        section("Cleanup: Removing Test DB Objects")
        try:
            if preview:
                stop_preview_container(preview)
            _cleanup_objects(*objs)
            print(f"  {C.PASS} Test DB objects cleaned up.")
        except Exception as e:
            print(f"  {C.INFO} Cleanup note: {e}")

    # ── Summary ───────────────────────────────────────────────────────────────
    section("Smoke Test Summary")
    total = len(results)
    passed = sum(1 for _, _, p, _ in results if p)
    failed = total - passed

    print(f"\n  Total Checkpoints: {total}")
    print(f"  Passed:           {C.BOLD}{passed}{C.END}")
    if failed > 0:
        print(f"  Failed:           \033[91m{failed}\033[0m")
        return False
    else:
        print(f"\n  {C.BOLD}\033[92mALL {total} CHECKPOINTS PASSED WITH REAL DOCKER CONTAINER!\033[0m\n")
        return True


if __name__ == "__main__":
    success = run_real_docker_proxy_smoke_test()
    sys.exit(0 if success else 1)
