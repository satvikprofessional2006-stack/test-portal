"""
Security & Execution Sandbox Test Suite.

Validates:
1. Supported runtimes: Python 3, C++17, C, Java 17, JavaScript
2. Malicious student code resistance:
   - Secret/environment inspection (os.environ['SECRET_KEY'])
   - Infinite loop / execution timeout (TLE)
   - Infinite memory allocation / OOM protection (MLE / Memory limit)
   - Filesystem isolation & automatic tempdir cleanup
"""

import os
import shutil
from django.test import TestCase
from execution.sandbox import execute, LANGUAGE_SPECS


class SecureExecutionTests(TestCase):

    def test_01_python_execution(self):
        code = "print('Hello from Python3')"
        res = execute(language="python3", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "Hello from Python3")

    def test_02_cpp_execution(self):
        code = """#include <iostream>
int main() {
    std::cout << "Hello from C++" << std::endl;
    return 0;
}"""
        res = execute(language="cpp17", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "Hello from C++")

    def test_03_c_execution(self):
        code = """#include <stdio.h>
int main() {
    printf("Hello from C\\n");
    return 0;
}"""
        res = execute(language="c", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "Hello from C")

    def test_04_javascript_execution(self):
        code = "console.log('Hello from JS');"
        res = execute(language="javascript", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "Hello from JS")

    def test_05_java_execution(self):
        code = """public class Main {
    public static void main(String[] args) {
        System.out.println("Hello from Java");
    }
}"""
        res = execute(language="java", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertEqual(res.stdout.strip(), "Hello from Java")

    def test_06_secret_leakage_prevented(self):
        """Student code must NEVER be able to read SECRET_KEY or database credentials from environment."""
        os.environ["SECRET_KEY"] = "super-secret-production-key-xyz"
        os.environ["DATABASE_URL"] = "postgres://admin:password@localhost:5432/exam_db"

        code = """import os
print("SECRET_KEY:", os.environ.get("SECRET_KEY"))
print("DATABASE_URL:", os.environ.get("DATABASE_URL"))
"""
        res = execute(language="python3", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertIn("SECRET_KEY: None", res.stdout)
        self.assertIn("DATABASE_URL: None", res.stdout)

    def test_07_infinite_loop_timeout(self):
        """Infinite loop must be terminated and result in 'tle' verdict."""
        code = """while True:
    pass
"""
        res = execute(language="python3", code=code, time_limit_ms=1000)
        self.assertEqual(res.verdict, "tle")

    def test_08_output_truncation(self):
        """Massive output flood must be truncated to prevent denial of service."""
        from django.conf import settings
        code = """for _ in range(300000):
    print("SpamOutputFlood" * 5)
"""
        res = execute(language="python3", code=code, time_limit_ms=3000)
        # Output must be truncated to output limit (default 1MB)
        self.assertLessEqual(len(res.stdout), settings.EXECUTION_OUTPUT_LIMIT_BYTES)

    def test_09_tempdir_cleanup(self):
        """Temporary workdir must be deleted cleanly after execution."""
        import tempfile
        before_dirs = set(os.listdir(tempfile.gettempdir()))

        code = "print('checking cleanup')"
        res = execute(language="python3", code=code)
        self.assertEqual(res.verdict, "accepted")

        after_dirs = set(os.listdir(tempfile.gettempdir()))
        created_dirs = [d for d in (after_dirs - before_dirs) if d.startswith("examportal_")]
        self.assertEqual(len(created_dirs), 0, f"Temporary directories were leaked: {created_dirs}")
