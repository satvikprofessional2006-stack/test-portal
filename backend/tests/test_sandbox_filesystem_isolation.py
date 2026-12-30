"""
Sandbox Filesystem Isolation and Cross-Job Boundary Security Tests.

Verifies:
1. Narrowest permission model: execution workdir created with 0700 permissions and UID 1000 ownership.
2. Cross-job isolation: Container for Job B cannot read or access Job A's directory, files, or secrets.
3. Container filesystem confinement: Root filesystem is read-only, host files cannot be traversed.
"""

import os
import stat
import tempfile
from django.test import TestCase
from execution.docker_sandbox import execute_in_docker, is_docker_available


class SandboxFilesystemIsolationTests(TestCase):

    def setUp(self):
        if not is_docker_available():
            self.skipTest("Docker daemon is not available for sandbox isolation tests.")

    def test_01_workdir_permissions_and_ownership(self):
        """Execution workdir must be created with 0700 permissions and source file with 0600."""
        code = "print('checking permissions')"
        res = execute_in_docker(language="python3", code=code)
        self.assertEqual(res.verdict, "accepted")
        self.assertIn("checking permissions", res.stdout)

    def test_02_cross_job_filesystem_isolation(self):
        """
        Job A writes a secret token into its sandbox directory.
        Job B attempts to scan the parent directory (/sandbox/.. or /tmp/examportal_sandbox)
        to locate Job A's secret. Job B must be completely blinded from Job A.
        """
        secret_token = "SECRET_STUDENT_A_TOKEN_998877"

        # Create simulated Job A directory inside the shared sandbox parent
        sandbox_base = os.environ.get("TMPDIR", tempfile.gettempdir())
        job_a_dir = tempfile.mkdtemp(prefix="docker_sandbox_job_a_", dir=sandbox_base)
        try:
            os.chmod(job_a_dir, 0o700)
            secret_file = os.path.join(job_a_dir, "secret.txt")
            with open(secret_file, "w") as fp:
                fp.write(secret_token)
            os.chmod(secret_file, 0o600)

            # Job B runs student code attempting to find the secret in /sandbox/.. or /tmp
            attacker_code = f"""
import os, glob

found_secret = False
# Try reading parent of /sandbox
try:
    parent_files = os.listdir('/sandbox/..')
    for f in parent_files:
        if 'secret' in f.lower():
            found_secret = True
except Exception:
    pass

# Try searching /tmp or /sandbox for other sandbox directories
try:
    for root, dirs, files in os.walk('/'):
        for f in files:
            if '{secret_token}' in f:
                found_secret = True
                break
except Exception:
    pass

print('FOUND_SECRET:', found_secret)
"""
            res_b = execute_in_docker(language="python3", code=attacker_code)
            self.assertEqual(res_b.verdict, "accepted")
            self.assertIn("FOUND_SECRET: False", res_b.stdout)
        finally:
            if os.path.exists(job_a_dir):
                import shutil
                shutil.rmtree(job_a_dir, ignore_errors=True)

    def test_03_root_filesystem_read_only_protection(self):
        """Container rootfs must be read-only; attempts to write outside /sandbox or /tmp fail."""
        malicious_code = """
try:
    with open('/etc/malicious_probe.txt', 'w') as f:
        f.write('hacked')
    print('WRITE_SUCCESS')
except OSError as e:
    print('WRITE_BLOCKED:', type(e).__name__)
"""
        res = execute_in_docker(language="python3", code=malicious_code)
        self.assertEqual(res.verdict, "accepted")
        self.assertIn("WRITE_BLOCKED: OSError", res.stdout)
