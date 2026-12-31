"""
SQL / MySQL Database Judge.

Executes student SQL queries in an ephemeral, completely isolated real MySQL/MariaDB database container.
Ensures:
- Isolation: Each submission/test runs in its own isolated container and temporary database instance.
- Production safety: Zero connection or credentials to the platform's production database.
- Statement restrictions: Prohibits destructive operations (DROP, ALTER production tables,
  CREATE USER, GRANT, REVOKE, ATTACH, LOAD_FILE, INTO OUTFILE, system tables).
- Read-only / privilege enforcement: Student query runs under restricted privileges.
- Resource limits: Query timeout (max_statement_time) and result row limits (max 1000 rows).
- Output comparison: Validates returned rows against expected tabular or CSV/JSON output.
"""

import csv
import io
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from execution.docker_sandbox import get_docker_bin, is_docker_available

logger = logging.getLogger(__name__)

FORBIDDEN_SQL_PATTERNS = [
    r"\bDROP\b",
    r"\bALTER\b",
    r"\bCREATE\s+USER\b",
    r"\bDROP\s+USER\b",
    r"\bGRANT\b",
    r"\bREVOKE\b",
    r"\bATTACH\b",
    r"\bDETACH\b",
    r"\bLOAD_FILE\b",
    r"\bINTO\s+OUTFILE\b",
    r"\bINTO\s+DUMPFILE\b",
    r"\bINFORMATION_SCHEMA\b",
    r"\bPRAGMA\b",
    r"\bEXEC\b",
    r"\bEXECUTE\b",
    r"\bXP_\w+",
    r"\bSHUTDOWN\b",
]

COMPILED_FORBIDDEN = [
    re.compile(pattern, re.IGNORECASE) for pattern in FORBIDDEN_SQL_PATTERNS
]


@dataclass
class SqlExecutionResult:
    verdict: str = "internal_error"
    stdout: str = ""
    stderr: str = ""
    compiler_output: str = ""
    exit_code: Optional[int] = None
    time_ms: Optional[int] = None
    memory_mb: Optional[float] = None
    output_matched: bool = False


def validate_sql_query(query: str) -> Optional[str]:
    """
    Check student SQL for forbidden statements.
    Returns error message if prohibited statement detected, None if allowed.
    """
    cleaned = re.sub(r"--.*$", "", query, flags=re.MULTILINE)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL).strip()

    if not cleaned:
        return "Query cannot be empty."

    for pattern, compiled in zip(FORBIDDEN_SQL_PATTERNS, COMPILED_FORBIDDEN):
        if compiled.search(cleaned):
            match = compiled.search(cleaned).group(0)
            return f"Security restriction: Operation '{match.upper()}' is not permitted."

    return None


def format_sql_result_table(headers: List[str], rows: List[Tuple[Any, ...]]) -> str:
    """
    Renders rows into a deterministic tabular text representation.
    """
    if not rows and not headers:
        return ""

    out = io.StringIO()
    writer = csv.writer(out, delimiter="|", lineterminator="\n")
    if headers:
        writer.writerow(headers)
    for r in rows:
        writer.writerow([str(c) if c is not None else "NULL" for c in r])
    return out.getvalue().strip()


def parse_expected_output(expected_str: str) -> List[List[str]]:
    """
    Parse expected output into normalized row list for order-insensitive or exact comparison.
    Supports pipe-delimited, comma-delimited, whitespace-delimited, or JSON.
    """
    text = expected_str.strip()
    if not text:
        return []

    # Try JSON
    if (text.startswith("[") and text.endswith("]")) or (text.startswith("{") and text.endswith("}")):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                if all(isinstance(row, list) for row in parsed):
                    return [[str(x).strip() for x in row] for row in parsed]
                if all(isinstance(row, dict) for row in parsed):
                    return [[str(v).strip() for v in row.values()] for row in parsed]
        except Exception:
            pass

    # Delimited lines
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []

    # Detect delimiter
    first = lines[0]
    delimiter = "|" if "|" in first else ("," if "," in first else None)

    rows = []
    for ln in lines:
        if delimiter:
            parts = [p.strip() for p in ln.split(delimiter)]
        else:
            parts = ln.split()
        rows.append(parts)
    return rows


def execute_sql(
    query: str,
    schema_sql: str = "",
    seed_data_sql: str = "",
    expected_output: str = "",
    time_limit_ms: int = 2000,
    max_rows: int = 1000,
) -> SqlExecutionResult:
    """
    Execute student SQL in an ephemeral isolated MySQL/MariaDB database container.
    """
    # 1. Security pre-validation
    security_err = validate_sql_query(query)
    if security_err:
        return SqlExecutionResult(
            verdict="wrong_answer",
            stderr=security_err,
            time_ms=0,
            output_matched=False,
        )

    start_time = time.perf_counter()

    docker_bin = get_docker_bin()
    if not docker_bin or not is_docker_available():
        return SqlExecutionResult(
            verdict="internal_error",
            stderr="MySQL Sandbox unavailable: Docker daemon is not running.",
            time_ms=0,
            output_matched=False,
        )

    workdir = tempfile.mkdtemp(prefix="mysql_judge_")
    try:
        os.chmod(workdir, 0o700)
    except Exception:
        pass
    container_name = f"examportal_mysql_{uuid.uuid4().hex[:12]}"
    try:
        # Write schema, seed, query, and config
        for fname, content in [
            ("schema.sql", schema_sql or ""),
            ("seed.sql", seed_data_sql or ""),
            ("query.sql", query),
        ]:
            fpath = os.path.join(workdir, fname)
            with open(fpath, "w", encoding="utf-8") as f:
                f.write(content)
            try:
                os.chmod(fpath, 0o600)
            except Exception:
                pass
        cpath = os.path.join(workdir, "config.json")
        with open(cpath, "w", encoding="utf-8") as f:
            json.dump({"time_limit_ms": time_limit_ms, "max_rows": max_rows}, f)
        try:
            os.chmod(cpath, 0o600)
        except Exception:
            pass

        timeout_sec = (time_limit_ms / 1000.0) + 8.0

        docker_cmd = [
            docker_bin, "run", "--rm",
            "--name", container_name,
            "--network", "none",
            "--security-opt", "no-new-privileges",
            "--cpus", "1.0",
            "--memory=512m",
            "--memory-swap=512m",
            "--pids-limit", "64",
            "-v", f"{workdir}:/sandbox:rw",
            "-w", "/sandbox",
            "examportal-mysql:11.8",
            "python3", "/usr/local/bin/mysql_runner.py", "/sandbox",
        ]

        proc = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )

        elapsed_ms = int((time.perf_counter() - start_time) * 1000)

        result_file = os.path.join(workdir, "result.json")
        if not os.path.exists(result_file):
            err_output = proc.stderr or proc.stdout or "Execution interrupted"
            if "out of memory" in err_output.lower() or proc.returncode == 137:
                return SqlExecutionResult(verdict="mle", stderr="Memory limit exceeded", time_ms=elapsed_ms)
            return SqlExecutionResult(verdict="runtime_error", stderr=err_output[:4096], time_ms=elapsed_ms)

        with open(result_file, "r", encoding="utf-8") as f:
            res_data = json.load(f)

        raw_verdict = res_data.get("verdict", "runtime_error")
        actual_output = res_data.get("stdout", "")
        stderr_msg = res_data.get("stderr", "")
        q_time_ms = res_data.get("time_ms", elapsed_ms)

        if raw_verdict == "tle":
            return SqlExecutionResult(
                verdict="tle",
                stderr=stderr_msg or f"Query time limit exceeded ({time_limit_ms}ms)",
                time_ms=q_time_ms,
                output_matched=False,
            )
        elif raw_verdict == "ole":
            return SqlExecutionResult(
                verdict="ole",
                stderr=stderr_msg or f"Result exceeded row limit of {max_rows} rows.",
                time_ms=q_time_ms,
                output_matched=False,
            )
        elif raw_verdict == "runtime_error":
            return SqlExecutionResult(
                verdict="runtime_error",
                stderr=stderr_msg,
                time_ms=q_time_ms,
                output_matched=False,
            )

        # Output comparison
        matched = False
        if expected_output:
            norm_actual = actual_output.strip().replace("\r\n", "\n")
            norm_expected = expected_output.strip().replace("\r\n", "\n")
            if norm_actual == norm_expected:
                matched = True
            else:
                act_rows = parse_expected_output(norm_actual)
                exp_rows = parse_expected_output(norm_expected)
                if len(act_rows) == len(exp_rows) + 1 and act_rows[1:] == exp_rows:
                    matched = True
                elif len(exp_rows) == len(act_rows) + 1 and exp_rows[1:] == act_rows:
                    matched = True
                elif act_rows == exp_rows:
                    matched = True

        verdict = "accepted" if matched or not expected_output else "wrong_answer"

        return SqlExecutionResult(
            verdict=verdict,
            stdout=actual_output,
            stderr=stderr_msg,
            exit_code=0,
            time_ms=q_time_ms,
            output_matched=matched,
        )

    except subprocess.TimeoutExpired:
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        try:
            subprocess.run([docker_bin, "rm", "-f", container_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
        return SqlExecutionResult(
            verdict="tle",
            stderr=f"Query time limit exceeded ({time_limit_ms}ms)",
            time_ms=elapsed_ms,
            output_matched=False,
        )
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - start_time) * 1000)
        return SqlExecutionResult(
            verdict="runtime_error",
            stderr=f"MySQL Sandbox Execution Error: {exc}",
            time_ms=elapsed_ms,
            output_matched=False,
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        try:
            subprocess.run([docker_bin, "rm", "-f", container_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
