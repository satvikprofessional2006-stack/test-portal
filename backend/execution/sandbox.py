"""
Subprocess-based code execution sandbox.

Runs student code in a child process with:
- Execution timeout via SIGALRM / threading
- Memory limit via resource module (RLIMIT_AS)
- Output truncation
- Filesystem isolation (temp dir, cleaned up after run)
- No network access enforcement (Docker handles this in production)

This is the DEVELOPMENT backend. In production, swap for docker_sandbox.py
by setting EXECUTION_BACKEND=docker in environment.
"""

import json
import logging
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from django.conf import settings

logger = logging.getLogger(__name__)

# ─── Language specifications ──────────────────────────────────────────────────

LANGUAGE_SPECS = {
    "cpp": {
        "extension": ".cpp",
        "compile": ["g++", "-std=c++17", "-O2", "-o", "{binary}", "{source}"],
        "run": ["{binary}"],
        "compiled": True,
    },
    "cpp17": {
        "extension": ".cpp",
        "compile": ["g++", "-std=c++17", "-O2", "-o", "{binary}", "{source}"],
        "run": ["{binary}"],
        "compiled": True,
    },
    "c": {
        "extension": ".c",
        "compile": ["gcc", "-O2", "-o", "{binary}", "{source}"],
        "run": ["{binary}"],
        "compiled": True,
    },
    "python": {
        "extension": ".py",
        "compile": None,
        "run": [sys.executable, "{source}"],
        "compiled": False,
    },
    "python3": {
        "extension": ".py",
        "compile": None,
        "run": [sys.executable, "{source}"],
        "compiled": False,
    },
    "javascript": {
        "extension": ".js",
        "compile": None,
        "run": ["node", "{source}"],
        "compiled": False,
    },
    "js": {
        "extension": ".js",
        "compile": None,
        "run": ["node", "{source}"],
        "compiled": False,
    },
    "java": {
        "extension": ".java",
        "compile": ["javac", "{source}"],
        "run": ["java", "-cp", "{workdir}", "Main"],
        "compiled": True,
        "source_filename": "Main",  # must match public class name
    },
    "go": {
        "extension": ".go",
        "compile": ["go", "build", "-o", "{binary}", "{source}"],
        "run": ["{binary}"],
        "compiled": True,
    },
    "golang": {
        "extension": ".go",
        "compile": ["go", "build", "-o", "{binary}", "{source}"],
        "run": ["{binary}"],
        "compiled": True,
    },
    "rust": {
        "extension": ".rs",
        "compile": ["rustc", "-O", "-o", "{binary}", "{source}"],
        "run": ["{binary}"],
        "compiled": True,
    },
    "rs": {
        "extension": ".rs",
        "compile": ["rustc", "-O", "-o", "{binary}", "{source}"],
        "run": ["{binary}"],
        "compiled": True,
    },
    "csharp": {
        "extension": ".cs",
        "compile": ["csc", "/out:{binary}.exe", "{source}"],
        "run": ["mono", "{binary}.exe"],
        "compiled": True,
    },
    "cs": {
        "extension": ".cs",
        "compile": ["csc", "/out:{binary}.exe", "{source}"],
        "run": ["mono", "{binary}.exe"],
        "compiled": True,
    },
    "kotlin": {
        "extension": ".kt",
        "compile": ["kotlinc", "{source}", "-include-runtime", "-d", "{workdir}/solution.jar"],
        "run": ["java", "-jar", "{workdir}/solution.jar"],
        "compiled": True,
    },
    "kt": {
        "extension": ".kt",
        "compile": ["kotlinc", "{source}", "-include-runtime", "-d", "{workdir}/solution.jar"],
        "run": ["java", "-jar", "{workdir}/solution.jar"],
        "compiled": True,
    },
    "typescript": {
        "extension": ".ts",
        "compile": ["tsc", "--skipLibCheck", "{source}"],
        "run": ["node", "{workdir}/solution.js"],
        "compiled": True,
    },
    "ts": {
        "extension": ".ts",
        "compile": ["tsc", "--skipLibCheck", "{source}"],
        "run": ["node", "{workdir}/solution.js"],
        "compiled": True,
    },
    "r": {
        "extension": ".r",
        "compile": None,
        "run": ["Rscript", "--vanilla", "{source}"],
        "compiled": False,
    },
    "php": {
        "extension": ".php",
        "compile": None,
        "run": ["php", "{source}"],
        "compiled": False,
    },
}


@dataclass
class ExecutionResult:
    verdict: str = "internal_error"
    stdout: str = ""
    stderr: str = ""
    compiler_output: str = ""
    exit_code: Optional[int] = None
    time_ms: Optional[int] = None
    memory_mb: Optional[float] = None


def _run_subprocess(cmd, stdin_data, timeout_s, memory_limit_mb, output_limit_bytes, cwd=None):
    """
    Run a subprocess with timeout and memory limits in an isolated working directory.
    Returns (stdout, stderr, exit_code, elapsed_ms, memory_mb_used, forced_verdict).
    """

    def set_limits():
        try:
            # Memory limit (virtual address space) — supported on Linux; on macOS RLIMIT_AS cannot be lowered without error
            if sys.platform.startswith("linux"):
                limit_bytes = memory_limit_mb * 1024 * 1024
                resource.setrlimit(resource.RLIMIT_AS, (limit_bytes, limit_bytes))
        except Exception:
            pass

        try:
            # Prevent fork bombs
            resource.setrlimit(resource.RLIMIT_NPROC, (128, 128))
        except Exception:
            pass

        try:
            # Limit file size written (OLE protection)
            resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit_bytes, output_limit_bytes))
        except Exception:
            pass

        try:
            # Create a new process group so that timeout kills all children
            os.setpgrp()
        except Exception:
            pass

    start = time.perf_counter()
    safe_env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/local/bin"),
        "LANG": "en_US.UTF-8",
        "LC_ALL": "en_US.UTF-8",
        "HOME": cwd or "/tmp",
        "TMPDIR": cwd or "/tmp",
    }
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            preexec_fn=set_limits if sys.platform != "win32" else None,
            env=safe_env,
            cwd=cwd,
            text=True,
        )
        try:
            stdout, stderr = proc.communicate(
                input=stdin_data,
                timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            try:
                if sys.platform != "win32":
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                else:
                    proc.kill()
            except Exception:
                proc.kill()
            proc.communicate()
            elapsed = int((time.perf_counter() - start) * 1000)
            return "", "", None, elapsed, None, "tle"

        elapsed = int((time.perf_counter() - start) * 1000)

        # Truncate output
        stdout = stdout[:output_limit_bytes]
        stderr = stderr[:4096]

        # Detect memory errors
        if proc.returncode == -9:  # SIGKILL — usually OOM
            return stdout, stderr, proc.returncode, elapsed, None, "mle"

        return stdout, stderr, proc.returncode, elapsed, None, None

    except FileNotFoundError as exc:
        # Compiler/runtime binary not found
        return "", str(exc), -1, 0, None, "internal_error"
    except Exception as exc:
        logger.exception("Unexpected subprocess error: %s", exc)
        return "", str(exc), -1, 0, None, "internal_error"


def execute(
    language: str,
    code: str,
    stdin: str = "",
    time_limit_ms: int = None,
    memory_limit_mb: int = None,
) -> ExecutionResult:
    """
    Compile (if needed) and run student code.
    Returns an ExecutionResult with verdict, output, and metrics.
    """
    is_production = getattr(settings, "ENVIRONMENT", "development") == "production"

    # ── Database & Application Framework Judges ──────────────────────────────
    if language in ("sql", "mysql"):
        from .sql_judge import execute_sql
        s_res = execute_sql(
            query=code,
            seed_data_sql=stdin,
            time_limit_ms=time_limit_ms or 3000,
        )
        return ExecutionResult(
            verdict=s_res.verdict,
            stdout=s_res.stdout,
            stderr=s_res.stderr,
            time_ms=s_res.time_ms,
        )

    if language in ("django", "django_app"):
        from .django_judge import execute_django
        dj_res = execute_django(
            student_code=code,
            test_code=stdin,
            time_limit_ms=time_limit_ms or 15000,
            memory_limit_mb=memory_limit_mb or 512,
        )
        return ExecutionResult(
            verdict=dj_res.verdict,
            stdout=dj_res.stdout,
            stderr=dj_res.stderr,
            compiler_output=dj_res.compiler_output,
            exit_code=dj_res.exit_code,
            time_ms=dj_res.time_ms,
        )

    spec = LANGUAGE_SPECS.get(language)
    if not spec:
        return ExecutionResult(verdict="internal_error", stderr=f"Unknown language: {language}")

    # Check if Docker execution should be used
    use_docker = getattr(settings, "EXECUTION_BACKEND", "subprocess") == "docker"
    if not use_docker and not is_production:
        cmd_bin = spec["compile"][0] if (spec.get("compiled") and spec.get("compile")) else spec["run"][0]
        if not shutil.which(cmd_bin):
            from .docker_sandbox import is_docker_available
            if is_docker_available():
                use_docker = True

    if use_docker:
        try:
            from .docker_sandbox import execute_in_docker, DockerUnavailableError
            d_res = execute_in_docker(
                language=language,
                code=code,
                stdin=stdin,
                time_limit_ms=time_limit_ms,
                memory_limit_mb=memory_limit_mb,
            )
            return ExecutionResult(
                verdict=d_res.verdict,
                stdout=d_res.stdout,
                stderr=d_res.stderr,
                compiler_output=d_res.compiler_output,
                exit_code=d_res.exit_code,
                time_ms=d_res.time_ms,
                memory_mb=d_res.memory_mb,
            )
        except Exception as d_err:
            logger.error("[Execution] Docker execution failed or unavailable: %s", d_err)
            if is_production or getattr(settings, "EXECUTION_BACKEND", "subprocess") == "docker":
                # JUDGE-01 Security Invariant: Fail closed. Do not silently fall back to host subprocess.
                return ExecutionResult(
                    verdict="internal_error",
                    stderr=f"Judge execution error: Docker sandbox is unavailable ({d_err}). Subprocess execution fallback is prohibited.",
                )

    # JUDGE-01 Security Invariant: Subprocess execution is strictly disabled in production
    if is_production:
        return ExecutionResult(
            verdict="internal_error",
            stderr="Security violation: Host subprocess execution backend is disabled in production.",
        )

    timeout_s = (time_limit_ms or settings.EXECUTION_TIMEOUT_SECONDS * 1000) / 1000
    mem_mb = memory_limit_mb or settings.EXECUTION_MEMORY_LIMIT_MB
    out_limit = settings.EXECUTION_OUTPUT_LIMIT_BYTES

    workdir = tempfile.mkdtemp(prefix="examportal_")
    try:
        # ── Write source file ──────────────────────────────────────────────
        filename = spec.get("source_filename", "solution")
        source_path = os.path.join(workdir, filename + spec["extension"])
        with open(source_path, "w", encoding="utf-8") as f:
            f.write(code)

        # ── Compile (if compiled language) ─────────────────────────────────
        compiler_output = ""
        if spec["compiled"] and spec["compile"]:
            binary_path = os.path.join(workdir, "solution_bin")
            compile_cmd = [
                part.replace("{source}", source_path)
                         .replace("{binary}", binary_path)
                         .replace("{workdir}", workdir)
                for part in spec["compile"]
            ]
            compile_result = subprocess.run(
                compile_cmd,
                capture_output=True,
                text=True,
                timeout=30,  # Compilation has its own timeout
            )
            compiler_output = (compile_result.stdout + compile_result.stderr)[:4096]
            if compile_result.returncode != 0:
                return ExecutionResult(
                    verdict="compilation_error",
                    compiler_output=compiler_output,
                )

        # ── Build run command ──────────────────────────────────────────────
        binary_path = os.path.join(workdir, "solution_bin")
        run_cmd = [
            part.replace("{source}", source_path)
                .replace("{binary}", binary_path)
                .replace("{workdir}", workdir)
            for part in spec["run"]
        ]

        # ── Execute ────────────────────────────────────────────────────────
        stdout, stderr, exit_code, elapsed_ms, _, forced_verdict = _run_subprocess(
            run_cmd, stdin, timeout_s, mem_mb, out_limit, cwd=workdir,
        )

        if forced_verdict:
            return ExecutionResult(
                verdict=forced_verdict,
                stdout=stdout,
                stderr=stderr,
                compiler_output=compiler_output,
                exit_code=exit_code,
                time_ms=elapsed_ms,
            )

        if exit_code != 0:
            verdict = "runtime_error"
        else:
            verdict = "accepted"  # Caller compares stdout vs expected

        return ExecutionResult(
            verdict=verdict,
            stdout=stdout,
            stderr=stderr[:4096],
            compiler_output=compiler_output,
            exit_code=exit_code,
            time_ms=elapsed_ms,
        )

    except subprocess.TimeoutExpired:
        return ExecutionResult(verdict="tle", time_ms=int(timeout_s * 1000))
    except Exception as exc:
        logger.exception("Execution engine error: %s", exc)
        return ExecutionResult(verdict="internal_error", stderr=str(exc)[:1000])
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def judge(
    language: str,
    code: str,
    test_cases: list,
    time_limit_ms: int = None,
    memory_limit_mb: int = None,
    max_concurrency: int = None,
    on_result_callback = None,
) -> list[dict]:
    """
    Run code against a list of test cases concurrently (bounded) and return per-case results.
    - Compiles once for compiled languages (C, C++, Java) to avoid redundant compilation.
    - Executes test cases concurrently using bounded ThreadPoolExecutor.
    - Calls `on_result_callback(res_dict)` immediately as each individual test case finishes.
    - Returns list of dicts with verdict, stdout, stderr, time_ms sorted deterministically by test case order.
    """
    if not test_cases:
        return []

    # ── 0. Database & Application Framework Judges ───────────────────────────
    if language in ("sql", "mysql"):
        from .sql_judge import execute_sql
        completed_results = []
        for idx, tc in enumerate(test_cases):
            tc_time = tc.get("time_limit_ms") or time_limit_ms or 3000
            schema_sql = tc.get("schema_sql") or ""
            seed_sql = tc.get("seed_sql") or ""
            raw_input = tc.get("input_data") or ""

            # Structured SQL fixture: input_data is a JSON dict {"schema_sql": ..., "seed_sql": ...}
            # Plain-text fallback: treat input_data as seed SQL (backwards compat)
            if not schema_sql and not seed_sql and raw_input:
                try:
                    parsed = json.loads(raw_input)
                    if isinstance(parsed, dict):
                        schema_sql = parsed.get("schema_sql") or ""
                        seed_sql = parsed.get("seed_sql") or ""
                    else:
                        seed_sql = raw_input
                except (json.JSONDecodeError, ValueError):
                    seed_sql = raw_input

            expected = tc.get("expected_output", "")
            res = execute_sql(
                query=code,
                schema_sql=schema_sql,
                seed_data_sql=seed_sql,
                expected_output=expected,
                time_limit_ms=tc_time,
            )
            res_dict = {
                "test_case_id": tc["id"],
                "test_case_order": tc.get("order", idx + 1),
                "verdict": res.verdict,
                "stdout": res.stdout[:4096],
                "stderr": res.stderr[:2048],
                "time_ms": res.time_ms,
                "memory_mb": None,
                "output_matched": res.output_matched,
            }
            if on_result_callback:
                try:
                    on_result_callback(res_dict)
                except Exception as cb_err:
                    logger.exception("Error in on_result_callback for SQL: %s", cb_err)
            completed_results.append(res_dict)
        return completed_results

    if language in ("django", "django_app"):
        from .django_judge import execute_django
        completed_results = []
        for idx, tc in enumerate(test_cases):
            tc_time = tc.get("time_limit_ms") or time_limit_ms or 15000
            test_code = tc.get("input_data") or tc.get("test_code") or ""
            res = execute_django(
                student_code=code,
                test_code=test_code,
                time_limit_ms=tc_time,
            )
            res_dict = {
                "test_case_id": tc["id"],
                "test_case_order": tc.get("order", idx + 1),
                "verdict": res.verdict,
                "stdout": res.stdout[:4096],
                "stderr": res.stderr[:2048],
                "compiler_output": res.compiler_output[:4096],
                "time_ms": res.time_ms,
                "memory_mb": None,
                "output_matched": res.output_matched,
            }
            if on_result_callback:
                try:
                    on_result_callback(res_dict)
                except Exception as cb_err:
                    logger.exception("Error in on_result_callback for Django: %s", cb_err)
            completed_results.append(res_dict)
        return completed_results

    is_production = getattr(settings, "ENVIRONMENT", "development") == "production"
    if is_production and getattr(settings, "EXECUTION_BACKEND", "subprocess") != "docker":
        return [
            {
                "test_case_id": tc["id"],
                "test_case_order": tc.get("order", idx + 1),
                "verdict": "internal_error",
                "stdout": "",
                "stderr": "Security violation: Host subprocess execution backend is disabled in production.",
                "time_ms": 0,
                "memory_mb": None,
                "output_matched": False,
            }
            for idx, tc in enumerate(test_cases)
        ]

    spec = LANGUAGE_SPECS.get(language)
    if not spec:
        err_results = []
        for idx, tc in enumerate(test_cases):
            res = {
                "test_case_id": tc["id"],
                "test_case_order": tc.get("order", idx + 1),
                "verdict": "internal_error",
                "stdout": "",
                "stderr": f"Unknown language: {language}",
                "time_ms": 0,
                "memory_mb": 0,
                "output_matched": False,
            }
            if on_result_callback:
                on_result_callback(res)
            err_results.append(res)
        return err_results

    # Check if Docker execution should be used
    use_docker = getattr(settings, "EXECUTION_BACKEND", "subprocess") == "docker"
    if not use_docker and not is_production:
        cmd_bin = spec["compile"][0] if (spec.get("compiled") and spec.get("compile")) else spec["run"][0]
        if not shutil.which(cmd_bin):
            from .docker_sandbox import is_docker_available
            if is_docker_available():
                use_docker = True

    if max_concurrency is None:
        max_concurrency = getattr(settings, "JUDGE_MAX_CONCURRENCY", 4)
    concurrency_limit = max(1, min(len(test_cases), max_concurrency))

    workdir = tempfile.mkdtemp(prefix="examportal_judge_")
    try:
        # ── 1. Write source file ───────────────────────────────────────────
        filename = spec.get("source_filename", "solution")
        source_path = os.path.join(workdir, filename + spec["extension"])
        with open(source_path, "w", encoding="utf-8") as f:
            f.write(code)

        binary_path = os.path.join(workdir, "solution_bin")
        compiler_output = ""

        # ── 2. Compile once if compiled language (when using host subprocess) ──
        if not use_docker and spec.get("compiled") and spec.get("compile"):
            compile_cmd = [
                part.replace("{source}", source_path)
                    .replace("{binary}", binary_path)
                    .replace("{workdir}", workdir)
                for part in spec["compile"]
            ]
            try:
                compile_result = subprocess.run(
                    compile_cmd,
                    capture_output=True,
                    text=True,
                    timeout=30,  # Dedicated compilation timeout
                )
                compiler_output = (compile_result.stdout + compile_result.stderr)[:4096]
                if compile_result.returncode != 0:
                    ce_results = []
                    for idx, tc in enumerate(test_cases):
                        res = {
                            "test_case_id": tc["id"],
                            "test_case_order": tc.get("order", idx + 1),
                            "verdict": "compilation_error",
                            "stdout": "",
                            "stderr": compiler_output if idx == 0 else "",
                            "time_ms": 0,
                            "memory_mb": 0,
                            "output_matched": False,
                        }
                        if on_result_callback:
                            try:
                                on_result_callback(res)
                            except Exception as cb_err:
                                logger.exception("Error in on_result_callback for CE: %s", cb_err)
                        ce_results.append(res)
                    return ce_results
            except subprocess.TimeoutExpired:
                ce_results = []
                for idx, tc in enumerate(test_cases):
                    res = {
                        "test_case_id": tc["id"],
                        "test_case_order": tc.get("order", idx + 1),
                        "verdict": "compilation_error",
                        "stdout": "",
                        "stderr": "Compilation timed out after 30 seconds.",
                        "time_ms": 30000,
                        "memory_mb": 0,
                        "output_matched": False,
                    }
                    if on_result_callback:
                        try:
                            on_result_callback(res)
                        except Exception as cb_err:
                            logger.exception("Error in on_result_callback for CE: %s", cb_err)
                    ce_results.append(res)
                return ce_results

        # ── 3. Build run command template ──────────────────────────────────
        run_cmd_template = [
            part.replace("{source}", source_path)
                .replace("{binary}", binary_path)
                .replace("{workdir}", workdir)
            for part in spec["run"]
        ]

        out_limit = settings.EXECUTION_OUTPUT_LIMIT_BYTES
        default_mem_mb = memory_limit_mb or settings.EXECUTION_MEMORY_LIMIT_MB

        # Pre-create dedicated isolated workspaces for each test case inside workdir
        tc_workdirs = {}
        for idx in range(len(test_cases)):
            tc_dir = os.path.join(workdir, f"tc_ws_{idx}_{uuid.uuid4().hex[:10]}")
            os.makedirs(tc_dir, mode=0o700, exist_ok=True)
            tc_workdirs[idx] = tc_dir

        # ── Make compiled artifacts read-only and workdir execute-only (0o111) ──
        # Execute-only (0o111) on workdir prevents directory listing (readdir) or traversal attacks,
        # while permitting child processes to traverse into their dedicated workspaces and read solution_bin.
        try:
            if os.path.exists(source_path):
                os.chmod(source_path, 0o444)
            if os.path.exists(binary_path):
                os.chmod(binary_path, 0o555)
            main_class = os.path.join(workdir, "Main.class")
            if os.path.exists(main_class):
                os.chmod(main_class, 0o444)
            os.chmod(workdir, 0o111)
        except Exception as perm_err:
            logger.debug("Failed to set execute-only permissions on workdir: %s", perm_err)

        def _execute_single_tc(tc, idx):
            tc_time = tc.get("time_limit_ms") or time_limit_ms
            tc_mem = tc.get("memory_limit_mb") or default_mem_mb
            tc_timeout_s = (tc_time or settings.EXECUTION_TIMEOUT_SECONDS * 1000) / 1000

            # If Docker backend is enabled or host compiler missing
            if use_docker:
                try:
                    from .docker_sandbox import execute_in_docker
                    d_res = execute_in_docker(
                        language=language,
                        code=code,
                        stdin=tc["input_data"],
                        time_limit_ms=tc_time,
                        memory_limit_mb=tc_mem,
                    )
                    expected = tc["expected_output"].rstrip()
                    actual = d_res.stdout.rstrip()
                    matched = (actual == expected) if d_res.verdict == "accepted" else False
                    v = d_res.verdict
                    if v == "accepted" and not matched:
                        v = "wrong_answer"
                    return {
                        "test_case_id": tc["id"],
                        "test_case_order": tc.get("order", idx + 1),
                        "verdict": v,
                        "stdout": d_res.stdout[:4096],
                        "stderr": d_res.stderr[:2048],
                        "time_ms": d_res.time_ms,
                        "memory_mb": d_res.memory_mb,
                        "output_matched": matched,
                    }
                except Exception as d_err:
                    logger.error("[Execution] Docker failed for TC %s: %s", tc.get("id"), d_err)
                    # JUDGE-01 Security Invariant: Fail closed. Do not fall back to host sandbox.
                    return {
                        "test_case_id": tc["id"],
                        "test_case_order": tc.get("order", idx + 1),
                        "verdict": "internal_error",
                        "stdout": "",
                        "stderr": f"Docker execution failed: {d_err}",
                        "time_ms": 0,
                        "memory_mb": None,
                        "output_matched": False,
                    }

            if is_production:
                return {
                    "test_case_id": tc["id"],
                    "test_case_order": tc.get("order", idx + 1),
                    "verdict": "internal_error",
                    "stdout": "",
                    "stderr": "Security violation: Host subprocess execution backend is disabled in production.",
                    "time_ms": 0,
                    "memory_mb": None,
                    "output_matched": False,
                }

            # Use dedicated pre-created isolated workspace for this test case
            tc_workdir = tc_workdirs[idx]
            stdout, stderr, exit_code, elapsed_ms, _, forced_verdict = _run_subprocess(
                run_cmd_template, tc["input_data"], tc_timeout_s, tc_mem, out_limit, cwd=tc_workdir,
            )

            if forced_verdict:
                v = forced_verdict
                matched = False
            elif exit_code != 0:
                v = "runtime_error"
                matched = False
            else:
                expected = tc["expected_output"].rstrip()
                actual = stdout.rstrip()
                matched = (actual == expected)
                v = "accepted" if matched else "wrong_answer"

            return {
                "test_case_id": tc["id"],
                "test_case_order": tc.get("order", idx + 1),
                "verdict": v,
                "stdout": stdout[:4096],
                "stderr": stderr[:2048],
                "time_ms": elapsed_ms,
                "memory_mb": None,
                "output_matched": matched,
            }

        # ── 4. Execute concurrently with bounded ThreadPoolExecutor ────────
        import concurrent.futures

        completed_results = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency_limit) as executor:
            future_to_tc = {
                executor.submit(_execute_single_tc, tc, idx): tc
                for idx, tc in enumerate(test_cases)
            }

            for future in concurrent.futures.as_completed(future_to_tc):
                tc_orig = future_to_tc[future]
                try:
                    res_dict = future.result()
                except Exception as ex:
                    logger.exception("Error executing test case %s: %s", tc_orig.get("id"), ex)
                    res_dict = {
                        "test_case_id": tc_orig["id"],
                        "test_case_order": tc_orig.get("order", 1),
                        "verdict": "internal_error",
                        "stdout": "",
                        "stderr": str(ex)[:1000],
                        "time_ms": 0,
                        "memory_mb": 0,
                        "output_matched": False,
                    }

                # Immediate persistence callback as each individual test completes
                if on_result_callback:
                    try:
                        on_result_callback(res_dict)
                    except Exception as cb_err:
                        logger.exception("Error in on_result_callback for TC %s: %s", res_dict.get("test_case_id"), cb_err)

                completed_results.append(res_dict)

        # ── 5. Deterministic display ordering ──────────────────────────────
        completed_results.sort(key=lambda r: r.get("test_case_order", 0))
        return completed_results

    finally:
        try:
            os.chmod(workdir, 0o700)
        except Exception:
            pass
        shutil.rmtree(workdir, ignore_errors=True)

