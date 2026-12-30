#!/usr/bin/env python3
"""
MariaDB / MySQL Judge Runner.
Runs inside the ephemeral Docker container to execute student SQL in an isolated database.
"""

import json
import os
import subprocess
import sys
import time
import csv
import io
import pymysql


def start_mariadb():
    # Start MariaDB daemon on Unix socket with no network
    cmd = [
        "mariadbd",
        "--user=root",
        "--datadir=/var/lib/mysql",
        "--socket=/tmp/mysql.sock",
        "--skip-networking",
        "--innodb-buffer-pool-size=16M",
        "--innodb-log-file-size=5M",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    
    # Wait for daemon to be ready
    for _ in range(60):
        try:
            res = subprocess.run(
                ["mariadb", "--socket=/tmp/mysql.sock", "-u", "root", "-e", "SELECT 1"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1,
            )
            if res.returncode == 0:
                return proc
        except Exception:
            pass
        time.sleep(0.05)
    raise RuntimeError("Failed to start MariaDB server within 3 seconds.")


def stop_mariadb(proc):
    try:
        subprocess.run(
            ["mariadb-admin", "--socket=/tmp/mysql.sock", "-u", "root", "shutdown"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
    except Exception:
        pass
    if proc:
        try:
            proc.terminate()
            proc.wait(timeout=1)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def format_table(headers, rows):
    if not rows and not headers:
        return ""
    out = io.StringIO()
    writer = csv.writer(out, delimiter="|", lineterminator="\n")
    if headers:
        writer.writerow(headers)
    for r in rows:
        writer.writerow([str(c) if c is not None else "NULL" for c in r])
    return out.getvalue().strip()


def main():
    sandbox_dir = sys.argv[1] if len(sys.argv) > 1 else "/sandbox"
    config_path = os.path.join(sandbox_dir, "config.json")
    schema_path = os.path.join(sandbox_dir, "schema.sql")
    seed_path = os.path.join(sandbox_dir, "seed.sql")
    query_path = os.path.join(sandbox_dir, "query.sql")
    result_path = os.path.join(sandbox_dir, "result.json")

    config = {}
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)

    time_limit_ms = int(config.get("time_limit_ms", 2000))
    max_rows = int(config.get("max_rows", 1000))

    if not os.path.exists(query_path):
        with open(result_path, "w") as f:
            json.dump({"verdict": "runtime_error", "stderr": "query.sql not found"}, f)
        return

    with open(query_path, "r", encoding="utf-8") as f:
        student_query = f.read().strip()

    db_proc = None
    start_total = time.perf_counter()
    try:
        db_proc = start_mariadb()

        # Create temporary database and student user
        init_sql = """
        CREATE DATABASE judge_temp CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
        CREATE USER IF NOT EXISTS 'judge_student'@'localhost' IDENTIFIED BY 'judge_pass';
        GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP ON judge_temp.* TO 'judge_student'@'localhost';
        FLUSH PRIVILEGES;
        """
        subprocess.run(
            ["mariadb", "--socket=/tmp/mysql.sock", "-u", "root", "-e", init_sql],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )

        # Run schema if provided
        if os.path.exists(schema_path):
            with open(schema_path, "r", encoding="utf-8") as f:
                schema_content = f.read().strip()
            if schema_content:
                res = subprocess.run(
                    ["mariadb", "--socket=/tmp/mysql.sock", "-u", "root", "judge_temp"],
                    input=schema_content,
                    capture_output=True,
                    text=True,
                )
                if res.returncode != 0:
                    with open(result_path, "w") as f:
                        json.dump({
                            "verdict": "runtime_error",
                            "stderr": f"Schema initialization error: {res.stderr}",
                        }, f)
                    return

        # Run seed data if provided
        if os.path.exists(seed_path):
            with open(seed_path, "r", encoding="utf-8") as f:
                seed_content = f.read().strip()
            if seed_content:
                res = subprocess.run(
                    ["mariadb", "--socket=/tmp/mysql.sock", "-u", "root", "judge_temp"],
                    input=seed_content,
                    capture_output=True,
                    text=True,
                )
                if res.returncode != 0:
                    with open(result_path, "w") as f:
                        json.dump({
                            "verdict": "runtime_error",
                            "stderr": f"Seed data initialization error: {res.stderr}",
                        }, f)
                    return

        # Connect as student user
        conn = pymysql.connect(
            unix_socket="/tmp/mysql.sock",
            user="judge_student",
            password="judge_pass",
            database="judge_temp",
            charset="utf8mb4",
            autocommit=True,
        )

        timeout_sec = max(0.5, time_limit_ms / 1000.0)
        q_start = time.perf_counter()

        with conn.cursor() as cursor:
            # Set statement timeout for the session
            cursor.execute(f"SET max_statement_time = {timeout_sec};")
            cursor.execute(student_query)
            col_names = [d[0] for d in cursor.description] if cursor.description else []
            rows = cursor.fetchmany(max_rows + 1)

        q_elapsed = int((time.perf_counter() - q_start) * 1000)

        if len(rows) > max_rows:
            result = {
                "verdict": "ole",
                "stderr": f"Result exceeded row limit of {max_rows} rows.",
                "stdout": "",
                "time_ms": q_elapsed,
                "col_names": col_names,
            }
        else:
            table_str = format_table(col_names, rows)
            result = {
                "verdict": "success",
                "stdout": table_str,
                "stderr": "",
                "time_ms": q_elapsed,
                "col_names": col_names,
                "row_count": len(rows),
            }

        with open(result_path, "w", encoding="utf-8") as f:
            json.dump(result, f)

    except pymysql.err.OperationalError as e:
        q_elapsed = int((time.perf_counter() - start_total) * 1000)
        err_msg = str(e)
        # Error 1969: Query execution was interrupted (max_statement_time exceeded)
        if e.args and (e.args[0] in (1969, 1317) or "max_statement_time" in err_msg.lower()):
            verdict = "tle"
            stderr_out = f"Query time limit exceeded ({time_limit_ms}ms)"
        else:
            verdict = "runtime_error"
            stderr_out = f"MySQL Operational Error: {err_msg}"

        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({
                "verdict": verdict,
                "stderr": stderr_out,
                "time_ms": q_elapsed,
            }, f)

    except Exception as e:
        q_elapsed = int((time.perf_counter() - start_total) * 1000)
        with open(result_path, "w", encoding="utf-8") as f:
            json.dump({
                "verdict": "runtime_error",
                "stderr": f"MySQL Execution Error: {str(e)}",
                "time_ms": q_elapsed,
            }, f)

    finally:
        if db_proc:
            stop_mariadb(db_proc)


if __name__ == "__main__":
    main()
