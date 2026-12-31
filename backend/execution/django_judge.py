"""
Django Framework / Application Judge.

Evaluates student Django application code (models, views, serializers, urls, business logic)
inside an isolated, ephemeral project environment with an in-memory/ephemeral SQLite database.
Requirements:
- Strict sandbox isolation (zero network, ephemeral workspace).
- Zero host environment or secret leakage.
- Deterministic test execution via Django test framework.
- Automated cleanup after execution.
"""

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from typing import Dict, List, Optional
from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass
class DjangoExecutionResult:
    verdict: str = "internal_error"
    stdout: str = ""
    stderr: str = ""
    compiler_output: str = ""
    exit_code: Optional[int] = None
    time_ms: Optional[int] = None
    memory_mb: Optional[float] = None
    tests_passed: int = 0
    tests_total: int = 0
    output_matched: bool = False


DEFAULT_DJANGO_SETTINGS = """
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = 'ephemeral-in-memory-judge-key-not-for-production'
DEBUG = True
ALLOWED_HOSTS = ['*']

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'rest_framework',
    'app',
]

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

ROOT_URLCONF = 'project.urls'
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
USE_TZ = True
"""

DEFAULT_DJANGO_URLS = """
from django.urls import path, include

urlpatterns = [
    path('', include('app.urls')),
]
"""

DEFAULT_MANAGE_PY = """#!/usr/bin/env python
import os
import sys

def main():
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'project.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django."
        ) from exc
    execute_from_command_line(sys.argv)

if __name__ == '__main__':
    main()
"""


def setup_ephemeral_django_workspace(
    workdir: str,
    student_code: str,
    test_code: str = "",
    extra_files: Optional[Dict[str, str]] = None,
):
    """
    Assembles a minimal, self-contained Django project inside workdir.
    """
    proj_dir = os.path.join(workdir, "project")
    app_dir = os.path.join(workdir, "app")
    os.makedirs(proj_dir, exist_ok=True)
    os.makedirs(app_dir, exist_ok=True)

    # project files
    with open(os.path.join(proj_dir, "__init__.py"), "w") as f:
        pass
    with open(os.path.join(proj_dir, "settings.py"), "w") as f:
        f.write(DEFAULT_DJANGO_SETTINGS)
    with open(os.path.join(proj_dir, "urls.py"), "w") as f:
        f.write(DEFAULT_DJANGO_URLS)

    # manage.py
    with open(os.path.join(workdir, "manage.py"), "w") as f:
        f.write(DEFAULT_MANAGE_PY)
    os.chmod(os.path.join(workdir, "manage.py"), 0o755)

    # app files
    with open(os.path.join(app_dir, "__init__.py"), "w") as f:
        pass

    # Check if student_code is a multi-file project dictionary (e.g. {"manage.py": "...", "app/models.py": "..."})
    written_files = set()
    is_multi_file = False
    files_dict = None

    if isinstance(student_code, dict):
        files_dict = student_code
    elif isinstance(student_code, str) and student_code.strip().startswith("{") and student_code.strip().endswith("}"):
        try:
            parsed = json.loads(student_code)
            if isinstance(parsed, dict) and parsed:
                files_dict = parsed
        except Exception:
            files_dict = None

    if files_dict:
        is_multi_file = True
        workdir_abs = os.path.abspath(workdir)
        for rel_path, fcontent in files_dict.items():
            if not isinstance(fcontent, str):
                continue
            # Security: normalize and guard against path traversal / symlink escapes
            clean_rel = os.path.normpath(str(rel_path).replace("\\", "/")).lstrip("/")
            if ".." in clean_rel.split("/") or clean_rel.startswith("/"):
                continue
            target_path = os.path.abspath(os.path.join(workdir, clean_rel))
            # Verify containment strictly inside workdir
            if not target_path.startswith(workdir_abs):
                continue
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            with open(target_path, "w", encoding="utf-8") as f:
                f.write(fcontent)
            written_files.add(clean_rel)

        if "manage.py" in written_files:
            try:
                os.chmod(os.path.join(workdir, "manage.py"), 0o755)
            except Exception:
                pass

    # Ensure baseline project files exist if not provided in multi-file project
    if "manage.py" not in written_files:
        with open(os.path.join(workdir, "manage.py"), "w") as f:
            f.write(DEFAULT_MANAGE_PY)
        os.chmod(os.path.join(workdir, "manage.py"), 0o755)

    if "project/settings.py" not in written_files and "config/settings.py" not in written_files:
        with open(os.path.join(proj_dir, "settings.py"), "w") as f:
            f.write(DEFAULT_DJANGO_SETTINGS)

    if "project/urls.py" not in written_files and "config/urls.py" not in written_files:
        with open(os.path.join(proj_dir, "urls.py"), "w") as f:
            f.write(DEFAULT_DJANGO_URLS)

    # Legacy single-file mode fallback: treat student_code as app/views.py
    if not is_multi_file:
        with open(os.path.join(app_dir, "views.py"), "w") as f:
            f.write(student_code if isinstance(student_code, str) else "")
        written_files.add("app/views.py")

    # Ensure app/urls.py exists if not provided
    if "app/urls.py" not in written_files and "urls.py" not in written_files:
        with open(os.path.join(app_dir, "urls.py"), "w") as f:
            f.write("from django.urls import path\nfrom . import views\nurlpatterns = getattr(views, 'urlpatterns', [])\n")

    # Injected test suite
    if test_code:
        with open(os.path.join(app_dir, "tests.py"), "w") as f:
            f.write(test_code)

    # Extra fixtures / schema files if any
    if extra_files:
        workdir_abs = os.path.abspath(workdir)
        for fname, fcontent in extra_files.items():
            clean_rel = os.path.normpath(str(fname).replace("\\", "/")).lstrip("/")
            if ".." in clean_rel.split("/") or clean_rel.startswith("/"):
                continue
            fpath = os.path.abspath(os.path.join(workdir, clean_rel))
            if not fpath.startswith(workdir_abs):
                continue
            os.makedirs(os.path.dirname(fpath), exist_ok=True)
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(fcontent)



def execute_django(
    student_code: str,
    test_code: str = "",
    extra_files: Optional[Dict[str, str]] = None,
    time_limit_ms: int = 15000,
    memory_limit_mb: int = 512,
) -> DjangoExecutionResult:
    """
    Executes student Django application and runs test suite in an isolated sandbox.
    """
    timeout_s = max(5, time_limit_ms / 1000.0)
    workdir = tempfile.mkdtemp(prefix="examportal_django_")
    start = time.perf_counter()

    try:
        setup_ephemeral_django_workspace(workdir, student_code, test_code, extra_files)

        # Check if Docker backend is enabled or available
        is_docker = (
            getattr(settings, "EXECUTION_BACKEND", "subprocess") == "docker"
            or getattr(settings, "ENVIRONMENT", "development") == "production"
        )

        if is_docker:
            from .docker_sandbox import get_docker_bin, is_docker_available
            docker_bin = get_docker_bin()
            if not docker_bin or not is_docker_available():
                return DjangoExecutionResult(
                    verdict="internal_error",
                    stderr="Docker daemon is unavailable for Django judge.",
                )

            container_name = f"django_sandbox_{uuid.uuid4().hex[:12]}"
            host_uid = os.getuid()
            host_gid = os.getgid()
            sandbox_uid = 1000 if host_uid == 0 else host_uid
            sandbox_gid = 1000 if host_uid == 0 else host_gid
            docker_cmd = [
                docker_bin, "run", "--rm", "-i",
                "--name", container_name,
                "--network", "none",
                "--user", f"{sandbox_uid}:{sandbox_gid}",
                "--security-opt", "no-new-privileges",
                "--cpus", "1.5",
                f"--memory={memory_limit_mb}m",
                f"--memory-swap={memory_limit_mb}m",
                "--pids-limit", "64",
                "--cap-drop", "ALL",
                "-v", f"{workdir}:/sandbox:rw",
                "-w", "/sandbox",
                "examportal-django:5.0",
                "python3", "manage.py", "test", "app", "--noinput", "-v", "2",
            ]
            try:
                proc = subprocess.run(
                    docker_cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout_s + 5,
                )
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                stdout = proc.stdout
                stderr = proc.stderr
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                subprocess.run([docker_bin, "rm", "-f", container_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return DjangoExecutionResult(verdict="tle", time_ms=int(timeout_s * 1000))
        else:
            # Subprocess fallback in development
            safe_env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/local/bin"),
                "PYTHONPATH": workdir,
                "DJANGO_SETTINGS_MODULE": "project.settings",
                "LANG": "en_US.UTF-8",
                "LC_ALL": "en_US.UTF-8",
            }
            cmd = [sys.executable, "manage.py", "test", "app", "--noinput", "-v", "2"]
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=workdir,
                    env=safe_env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                )
                elapsed_ms = int((time.perf_counter() - start) * 1000)
                stdout = proc.stdout
                stderr = proc.stderr
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                return DjangoExecutionResult(verdict="tle", time_ms=int(timeout_s * 1000))

        # Parse test outcomes
        combined = stdout + "\n" + stderr
        if "SyntaxError" in combined or "IndentationError" in combined or "NameError" in combined:
            return DjangoExecutionResult(
                verdict="compilation_error",
                stdout=stdout[:4096],
                stderr=stderr[:4096],
                compiler_output=combined[:4096],
                exit_code=exit_code,
                time_ms=elapsed_ms,
                output_matched=False,
            )

        # OK or FAILED
        if "OK" in combined and exit_code == 0:
            return DjangoExecutionResult(
                verdict="accepted",
                stdout=stdout[:4096],
                stderr=stderr[:4096],
                exit_code=0,
                time_ms=elapsed_ms,
                output_matched=True,
            )
        elif "FAILED" in combined or exit_code != 0:
            return DjangoExecutionResult(
                verdict="wrong_answer",
                stdout=stdout[:4096],
                stderr=stderr[:4096],
                exit_code=exit_code,
                time_ms=elapsed_ms,
                output_matched=False,
            )

        return DjangoExecutionResult(
            verdict="accepted" if exit_code == 0 else "runtime_error",
            stdout=stdout[:4096],
            stderr=stderr[:4096],
            exit_code=exit_code,
            time_ms=elapsed_ms,
            output_matched=(exit_code == 0),
        )

    except Exception as exc:
        logger.exception("Error executing Django judge: %s", exc)
        return DjangoExecutionResult(verdict="internal_error", stderr=str(exc))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
