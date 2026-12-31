"""
Production Docker Execution Sandbox.

Runs student code in ephemeral, isolated Docker containers with:
- Strict CPU limits (--cpus=1.0)
- Strict memory limits (--memory=256m --memory-swap=256m)
- Zero network access (--network none)
- Process limits (--pids-limit 64)
- Read-only root filesystem with isolated ephemeral mount
- Dropped Linux capabilities (--cap-drop ALL)
- Unprivileged user execution (--user 1000:1000)
- Zero host environment or secret leakage
"""

import logging
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from typing import Optional
from dataclasses import dataclass
from django.conf import settings

logger = logging.getLogger(__name__)

DOCKER_IMAGES = {
    "python": "python:3.11-alpine",
    "python3": "python:3.11-alpine",
    "cpp": "gcc:13-bookworm",
    "cpp17": "gcc:13-bookworm",
    "c": "gcc:13-bookworm",
    "javascript": "node:20-alpine",
    "js": "node:20-alpine",
    "java": "eclipse-temurin:17-alpine",
    "go": "golang:1.22-alpine",
    "golang": "golang:1.22-alpine",
    "rust": "rust:1.78-alpine",
    "rs": "rust:1.78-alpine",
    "csharp": "examportal-csharp:8.0",
    "cs": "examportal-csharp:8.0",
    "kotlin": "examportal-kotlin:1.9",
    "kt": "examportal-kotlin:1.9",
    "typescript": "examportal-typescript:5.4",
    "ts": "examportal-typescript:5.4",
    "r": "r-base:4.3.3",
    "php": "php:8.3-cli-alpine",
}

DOCKER_COMMANDS = {
    "python": ["python3", "/sandbox/solution.py"],
    "python3": ["python3", "/sandbox/solution.py"],
    "cpp": ["sh", "-c", "g++ -std=c++17 -O2 -o /sandbox/bin /sandbox/solution.cpp && /sandbox/bin"],
    "cpp17": ["sh", "-c", "g++ -std=c++17 -O2 -o /sandbox/bin /sandbox/solution.cpp && /sandbox/bin"],
    "c": ["sh", "-c", "gcc -O2 -o /sandbox/bin /sandbox/solution.c && /sandbox/bin"],
    "javascript": ["node", "/sandbox/solution.js"],
    "js": ["node", "/sandbox/solution.js"],
    "java": ["sh", "-c", "javac /sandbox/Main.java && java -cp /sandbox Main"],
    "go": ["sh", "-c", "export GOCACHE=/tmp/go-cache HOME=/tmp GOMAXPROCS=2 && go build -p 2 -o /sandbox/bin /sandbox/solution.go && /sandbox/bin"],
    "golang": ["sh", "-c", "export GOCACHE=/tmp/go-cache HOME=/tmp GOMAXPROCS=2 && go build -p 2 -o /sandbox/bin /sandbox/solution.go && /sandbox/bin"],
    "rust": ["sh", "-c", "rustc -O -o /sandbox/bin /sandbox/solution.rs && /sandbox/bin"],
    "rs": ["sh", "-c", "rustc -O -o /sandbox/bin /sandbox/solution.rs && /sandbox/bin"],
    "csharp": ["sh", "-c", "export HOME=/tmp DOTNET_CLI_HOME=/opt/dotnet && cp -r /app_template /sandbox/app && cp /sandbox/solution.cs /sandbox/app/Program.cs && (dotnet build --no-restore -o /sandbox/bin /sandbox/app > /tmp/build.log 2>&1 || { cat /tmp/build.log 1>&2; exit 1; }) && dotnet /sandbox/bin/app_template.dll"],
    "cs": ["sh", "-c", "export HOME=/tmp DOTNET_CLI_HOME=/opt/dotnet && cp -r /app_template /sandbox/app && cp /sandbox/solution.cs /sandbox/app/Program.cs && (dotnet build --no-restore -o /sandbox/bin /sandbox/app > /tmp/build.log 2>&1 || { cat /tmp/build.log 1>&2; exit 1; }) && dotnet /sandbox/bin/app_template.dll"],
    "kotlin": ["sh", "-c", "kotlinc -J-Xmx256m /sandbox/solution.kt -include-runtime -d /sandbox/solution.jar && java -Xmx128m -jar /sandbox/solution.jar"],
    "kt": ["sh", "-c", "kotlinc -J-Xmx256m /sandbox/solution.kt -include-runtime -d /sandbox/solution.jar && java -Xmx128m -jar /sandbox/solution.jar"],
    "typescript": ["sh", "-c", "(tsc --noEmitOnError --typeRoots /usr/local/lib/node_modules/@types --skipLibCheck /sandbox/solution.ts > /tmp/tsc.log 2>&1 || { cat /tmp/tsc.log 1>&2; exit 1; }) && node /sandbox/solution.js"],
    "ts": ["sh", "-c", "(tsc --noEmitOnError --typeRoots /usr/local/lib/node_modules/@types --skipLibCheck /sandbox/solution.ts > /tmp/tsc.log 2>&1 || { cat /tmp/tsc.log 1>&2; exit 1; }) && node /sandbox/solution.js"],
    "r": ["Rscript", "--vanilla", "/sandbox/solution.r"],
    "php": ["php", "-f", "/sandbox/solution.php"],
}

SOURCE_EXTENSIONS = {
    "python": ".py",
    "python3": ".py",
    "cpp": ".cpp",
    "cpp17": ".cpp",
    "c": ".c",
    "javascript": ".js",
    "js": ".js",
    "java": ".java",
    "go": ".go",
    "golang": ".go",
    "rust": ".rs",
    "rs": ".rs",
    "csharp": ".cs",
    "cs": ".cs",
    "kotlin": ".kt",
    "kt": ".kt",
    "typescript": ".ts",
    "ts": ".ts",
    "r": ".r",
    "php": ".php",
}


@dataclass
class DockerExecutionResult:
    verdict: str = "internal_error"
    stdout: str = ""
    stderr: str = ""
    compiler_output: str = ""
    exit_code: Optional[int] = None
    time_ms: Optional[int] = None
    memory_mb: Optional[float] = None


class DockerUnavailableError(Exception):
    """Raised when Docker CLI is not installed or daemon is unreachable."""
    pass


def get_docker_bin() -> Optional[str]:
    """Find docker executable across PATH and known candidate directories."""
    docker_bin = shutil.which("docker")
    if docker_bin:
        return docker_bin
    candidate_paths = [
        os.path.expanduser("~/.docker/bin"),
        "/usr/local/bin",
        "/usr/bin",
        r"C:\Program Files\Docker\Docker\resources\bin",
    ]
    for candidate in candidate_paths:
        if os.path.isdir(candidate):
            test_bin = os.path.join(candidate, "docker.exe" if os.name == "nt" else "docker")
            if os.path.exists(test_bin):
                os.environ["PATH"] = f"{candidate}{os.pathsep}{os.environ.get('PATH', '')}"
                return test_bin
    return None


def is_docker_available() -> bool:
    """Check if Docker CLI is installed and responsive."""
    docker_bin = get_docker_bin()
    if not docker_bin:
        return False
    try:
        res = subprocess.run(
            [docker_bin, "info"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        return res.returncode == 0
    except Exception:
        return False


def execute_in_docker(
    language: str,
    code: str,
    stdin: str = "",
    time_limit_ms: int = None,
    memory_limit_mb: int = None,
) -> DockerExecutionResult:
    """
    Executes student code inside an isolated, non-networked Docker container.
    Guarantees container cleanup even on TLE or process abort.
    """
    docker_bin = get_docker_bin()
    if not docker_bin or not is_docker_available():
        raise DockerUnavailableError("Docker daemon is not running or CLI is not installed on this host.")

    image = DOCKER_IMAGES.get(language)
    cmd_template = DOCKER_COMMANDS.get(language)
    ext = SOURCE_EXTENSIONS.get(language, ".txt")

    if not image or not cmd_template:
        return DockerExecutionResult(verdict="internal_error", stderr=f"Unsupported language in Docker: {language}")

    timeout_s = (time_limit_ms or settings.EXECUTION_TIMEOUT_SECONDS * 1000) / 1000
    mem_mb = memory_limit_mb or settings.EXECUTION_MEMORY_LIMIT_MB
    if language in ("kotlin", "kt"):
        mem_mb = max(mem_mb, 768)
    pids_limit = 128 if language in ("go", "golang") else 64
    out_limit = settings.EXECUTION_OUTPUT_LIMIT_BYTES
    host_uid = os.getuid()
    host_gid = os.getgid()
    sandbox_uid = 1000 if host_uid == 0 else host_uid
    sandbox_gid = 1000 if host_uid == 0 else host_gid
    workdir = tempfile.mkdtemp(prefix="docker_sandbox_")
    if host_uid == 0:
        os.chown(workdir, sandbox_uid, sandbox_gid)
    os.chmod(workdir, 0o700)
    container_name = f"examportal_sandbox_{uuid.uuid4().hex[:12]}"
    try:
        # Write source code
        filename = "Main" if language == "java" else "solution"
        source_path = os.path.join(workdir, filename + ext)
        with open(source_path, "w", encoding="utf-8") as f:
            f.write(code)
        if host_uid == 0:
            os.chown(source_path, sandbox_uid, sandbox_gid)
        os.chmod(source_path, 0o600)

        # Build Docker command
        docker_cmd = [
            docker_bin, "run", "--rm", "-i",
            "--name", container_name,
            "--network", "none",
            "--user", f"{sandbox_uid}:{sandbox_gid}",
            "--security-opt", "no-new-privileges",
            "--cpus", "1.0",
            f"--memory={mem_mb}m",
            f"--memory-swap={mem_mb}m",
            f"--pids-limit={pids_limit}",
            "--cap-drop", "ALL",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
            "-v", f"{workdir}:/sandbox:rw",
            "-w", "/sandbox",
            image,
        ] + cmd_template

        start = time.perf_counter()
        try:
            proc = subprocess.Popen(
                docker_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            is_compiled = language in ("c", "cpp", "cpp17", "java", "go", "golang", "rust", "rs", "csharp", "cs", "kotlin", "kt", "typescript", "ts")
            comm_timeout = timeout_s + (20 if is_compiled else 5)
            stdout, stderr = proc.communicate(input=stdin, timeout=comm_timeout)
            elapsed = int((time.perf_counter() - start) * 1000)

            # Output Limit Exceeded
            if len(stdout) > out_limit:
                return DockerExecutionResult(
                    verdict="ole",
                    stdout=stdout[:out_limit],
                    stderr="Output limit exceeded",
                    time_ms=elapsed,
                )

            # Memory limit exceeded (SIGKILL 137 or JVM/V8 OOM errors)
            lower_err = stderr.lower()
            if proc.returncode == 137 or "outofmemoryerror" in lower_err or "memoryerror" in lower_err or "javascript heap out of memory" in lower_err:
                return DockerExecutionResult(verdict="mle", stderr="Memory limit exceeded", time_ms=elapsed)

            # Non-zero exit code: check if compilation error or runtime error
            if proc.returncode != 0:
                is_compiled = language in ("c", "cpp", "cpp17", "java", "go", "golang", "rust", "rs", "csharp", "cs", "kotlin", "kt", "typescript", "ts")
                if is_compiled:
                    if language in ("c", "cpp", "cpp17", "go", "golang", "rust", "rs"):
                        artifact_exists = os.path.exists(os.path.join(workdir, "bin"))
                    elif language == "java":
                        artifact_exists = os.path.exists(os.path.join(workdir, "Main.class"))
                    elif language in ("csharp", "cs"):
                        artifact_exists = os.path.exists(os.path.join(workdir, "bin", "app_template.dll"))
                    elif language in ("kotlin", "kt"):
                        artifact_exists = os.path.exists(os.path.join(workdir, "solution.jar"))
                    elif language in ("typescript", "ts"):
                        artifact_exists = os.path.exists(os.path.join(workdir, "solution.js")) and "error ts" not in lower_err
                    else:
                        artifact_exists = False

                    if not artifact_exists:
                        comp_out = (stderr or stdout).strip()[:4096]
                        return DockerExecutionResult(verdict="compilation_error", compiler_output=comp_out, stderr=comp_out)
                    return DockerExecutionResult(
                        verdict="runtime_error",
                        stderr=stderr[:4096],
                        stdout=stdout[:out_limit],
                        exit_code=proc.returncode,
                        time_ms=elapsed,
                    )
                else:
                    syntax_indicators = (
                        "syntaxerror", "indentationerror", "taberror",
                        "parse error", "syntax error", "unexpected token",
                        "unexpected symbol", "unexpected end of file"
                    )
                    if any(ind in lower_err for ind in syntax_indicators):
                        return DockerExecutionResult(verdict="compilation_error", compiler_output=stderr[:4096])
                    return DockerExecutionResult(
                        verdict="runtime_error",
                        stderr=stderr[:4096],
                        stdout=stdout[:out_limit],
                        exit_code=proc.returncode,
                        time_ms=elapsed,
                    )

            return DockerExecutionResult(
                verdict="accepted",
                stdout=stdout[:out_limit],
                stderr=stderr[:4096],
                exit_code=0,
                time_ms=elapsed,
            )
        except subprocess.TimeoutExpired:
            subprocess.run([docker_bin, "rm", "-f", container_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            proc.kill()
            proc.communicate()
            return DockerExecutionResult(verdict="tle", time_ms=int(timeout_s * 1000))

    finally:
        docker_bin = get_docker_bin()
        if docker_bin:
            subprocess.run([docker_bin, "rm", "-f", container_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        shutil.rmtree(workdir, ignore_errors=True)

