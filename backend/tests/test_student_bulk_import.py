"""
Comprehensive Test Suite for Phase 9D: Student Bulk CSV Import.

Validates the 24 canonical scenarios:
1. Valid CSV import creates students, enrollments, credentials, and audit logs.
2. Empty CSV rejected (HTTP 400).
3. Malformed CSV rejected (HTTP 400).
4. Missing required column rejected (HTTP 400).
5. Duplicate email inside CSV detected with row number (HTTP 400).
6. Duplicate enrollment_id inside CSV detected with row number (HTTP 400).
7. Duplicate email against existing database record rejected (HTTP 400).
8. Duplicate enrollment_id against existing database record rejected (HTTP 400).
9. Invalid department rejected (HTTP 400).
10. Invalid program rejected (HTTP 400).
11. Department/program mismatch rejected (HTTP 400).
12. Invalid semester rejected (HTTP 400).
13. Invalid academic placement rejected (HTTP 400).
14. Transaction rollback on error ensures zero partial or orphan records.
15. Unauthorized import attempt (non-admin / unauthenticated) rejected (HTTP 401/403).
16. Generated internal IDs follow canonical STU-YYYY-XXXXXX format.
17. Generated temporary passwords meet length and complexity requirements.
18. must_change_password=True flag set for all imported students.
19. Password never stored in plaintext (hashed with Django password hasher).
20. Password never leaked in normal listings (/auth/students/, /auth/users/).
21. AuthAuditLog entries created (student_bulk_imported and student_created).
22. Successful validate endpoint (/validate/) returns HTTP 200 with preview.
23. Failed validate endpoint (/validate/) returns HTTP 400 with row error list.
24. Idempotency / repeated submission handling.
"""

import io
import re
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User, UserRole, AuthAuditLog, AuthAuditEventType
from academic.models import Department, Program, StudentAcademicEnrollment
from accounts.services import validate_student_bulk_csv, execute_student_bulk_import


class StudentBulkImportTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        # Academic structure
        self.dept_cse = Department.objects.create(code="CSE", name="Computer Science and Engineering")
        self.dept_ece = Department.objects.create(code="ECE", name="Electronics and Communication")

        self.prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BT_CSE",
            name="B.Tech Computer Science",
            total_semesters=8,
        )
        self.prog_ece = Program.objects.create(
            department=self.dept_ece,
            code="BT_ECE",
            name="B.Tech Electronics",
            total_semesters=8,
        )

        # Admin user
        self.admin = User.objects.create_user(
            email="admin@university.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Chief Administrator",
            internal_id="ADM-2026-000001",
        )

        # Regular student user
        self.student = User.objects.create_user(
            email="existing.student@university.edu",
            password="StudentPassword123!",
            role=UserRole.STUDENT,
            full_name="Existing Student",
            internal_id="STU-2026-999999",
            enrollment_id="ENR-EXISTING-01",
        )

        self.client.force_authenticate(user=self.admin)

    def _csv_file(self, content_str: str, filename: str = "students.csv"):
        return SimpleUploadedFile(
            name=filename,
            content=content_str.encode("utf-8"),
            content_type="text/csv",
        )

    # 1. Valid CSV import creates students, enrollments, credentials, and audit logs
    def test_01_valid_csv_import_success(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Alice Smith,alice.smith@university.edu,ENR-2026-001,CSE,BT_CSE,1,A,2026-27\n"
            "Bob Jones,bob.jones@university.edu,ENR-2026-002,ECE,BT_ECE,3,B,2026-27\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        res_data = response.json()
        self.assertTrue(res_data.get("success"))
        created_students = res_data.get("data", {}).get("created_students", [])
        self.assertEqual(len(created_students), 2)

        # Check DB users
        alice = User.objects.get(email="alice.smith@university.edu")
        self.assertEqual(alice.role, UserRole.STUDENT)
        self.assertEqual(alice.enrollment_id, "ENR-2026-001")
        self.assertTrue(alice.internal_id.startswith("STU-"))
        self.assertTrue(alice.must_change_password)

        # Check DB enrollment
        enr = StudentAcademicEnrollment.objects.get(student=alice)
        self.assertEqual(enr.department, self.dept_cse)
        self.assertEqual(enr.program, self.prog_cse)
        self.assertEqual(enr.current_semester, 1)
        self.assertEqual(enr.section, "A")

    # 2. Empty CSV rejected (400)
    def test_02_empty_csv_rejected(self):
        file = self._csv_file("")
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.json().get("success"))

    # 3. Malformed CSV rejected (400)
    def test_03_malformed_csv_rejected(self):
        file = SimpleUploadedFile("test.csv", b"\xff\xfe\x00\x00malformed_binary", content_type="text/csv")
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    # 4. Missing required column rejected (400)
    def test_04_missing_required_column_rejected(self):
        # Missing enrollment_id
        csv_data = (
            "full_name,email,department,program\n"
            "Alice Smith,alice@university.edu,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {})
        self.assertTrue("enrollment_id" in str(errors).lower() or "missing" in str(errors).lower())

    # 5. Duplicate email inside CSV detected with row number (400)
    def test_05_duplicate_email_inside_csv_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Alice Smith,duplicate@university.edu,ENR-001,CSE,BT_CSE\n"
            "Alice Two,duplicate@university.edu,ENR-002,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        res_json = response.json()
        errors = res_json.get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "email" and "duplicate" in e.get("message").lower() for e in errors))

    # 6. Duplicate enrollment_id inside CSV detected with row number (400)
    def test_06_duplicate_enrollment_id_inside_csv_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Alice One,alice1@university.edu,ENR-SAME-01,CSE,BT_CSE\n"
            "Alice Two,alice2@university.edu,ENR-SAME-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        res_json = response.json()
        errors = res_json.get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "enrollment_id" and "duplicate" in e.get("message").lower() for e in errors))

    # 7. Duplicate email against existing database record rejected (400)
    def test_07_existing_db_email_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "New Student,existing.student@university.edu,ENR-NEW-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "email" and "already exists" in e.get("message").lower() for e in errors))

    # 8. Duplicate enrollment_id against existing database record rejected (400)
    def test_08_existing_db_enrollment_id_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "New Student,new.student@university.edu,ENR-EXISTING-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "enrollment_id" and "already exists" in e.get("message").lower() for e in errors))

    # 9. Invalid department rejected (400)
    def test_09_invalid_department_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Carol Dane,carol@university.edu,ENR-CAROL-01,NONEXISTENT_DEPT,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "department" for e in errors))

    # 10. Invalid program rejected (400)
    def test_10_invalid_program_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Carol Dane,carol@university.edu,ENR-CAROL-01,CSE,NONEXISTENT_PROG\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "program" for e in errors))

    # 11. Department/program mismatch rejected (400)
    def test_11_department_program_mismatch_rejected(self):
        # prog_ece belongs to dept_ece, but department is specified as CSE
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Carol Dane,carol@university.edu,ENR-CAROL-01,CSE,BT_ECE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any("does not belong to department" in e.get("message").lower() for e in errors))

    # 12. Invalid semester rejected (400)
    def test_12_invalid_semester_rejected(self):
        # Total semesters is 8, so semester 9 is invalid
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester\n"
            "Carol Dane,carol@university.edu,ENR-CAROL-01,CSE,BT_CSE,9\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "semester" for e in errors))

    # 13. Invalid academic placement (e.g. invalid section/semester formats)
    def test_13_invalid_academic_placement_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester\n"
            "Carol Dane,carol@university.edu,ENR-CAROL-01,CSE,BT_CSE,-1\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        errors = response.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any(e.get("field") == "semester" for e in errors))

    # 14. Transaction rollback on error ensures 0 partial records
    def test_14_transaction_rollback_on_error(self):
        initial_user_count = User.objects.count()
        initial_enr_count = StudentAcademicEnrollment.objects.count()

        # Row 1 is valid, Row 2 has invalid department
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Valid One,valid.one@university.edu,ENR-VAL-01,CSE,BT_CSE\n"
            "Invalid Two,invalid.two@university.edu,ENR-INV-02,INVALID_DEPT,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Zero records created
        self.assertEqual(User.objects.count(), initial_user_count)
        self.assertEqual(StudentAcademicEnrollment.objects.count(), initial_enr_count)
        self.assertFalse(User.objects.filter(email="valid.one@university.edu").exists())

    # 15. Unauthorized import attempt (non-admin / unauthenticated)
    def test_15_unauthorized_import_rejected(self):
        # Unauthenticated
        self.client.force_authenticate(user=None)
        file = self._csv_file("header\nval")
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        # Student user attempt
        self.client.force_authenticate(user=self.student)
        file = self._csv_file("header\nval")
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    # 16. Generated internal IDs follow canonical STU-YYYY-XXXXXX format
    def test_16_internal_id_format(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Format Test,format.test@university.edu,ENR-FMT-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="format.test@university.edu")
        year = timezone.now().year
        pattern = rf"^STU-{year}-[A-Z0-9]{{6}}$"
        self.assertIsNotNone(re.match(pattern, user.internal_id), f"Internal ID {user.internal_id} does not match {pattern}")

    # 17. Generated temporary passwords meet length and complexity requirements
    def test_17_temporary_password_complexity(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Complexity Test,pwd.test@university.edu,ENR-PWD-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        created = response.json()["data"]["created_students"][0]
        temp_pwd = created.get("temporary_password")
        self.assertIsNotNone(temp_pwd)
        self.assertEqual(len(temp_pwd), 12)
        self.assertTrue(any(c.isupper() for c in temp_pwd), "Password must contain uppercase")
        self.assertTrue(any(c.islower() for c in temp_pwd), "Password must contain lowercase")
        self.assertTrue(any(c.isdigit() for c in temp_pwd), "Password must contain digit")
        self.assertTrue(any(c in "!@#$%&*?" for c in temp_pwd), "Password must contain special char")

    # 18. must_change_password=True flag set
    def test_18_must_change_password_flag_set(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Flag Test,flag.test@university.edu,ENR-FLG-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="flag.test@university.edu")
        self.assertTrue(user.must_change_password)

    # 19. Password never stored in plaintext (hashed with PBKDF2/Django hasher)
    def test_19_password_never_stored_plaintext(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Hash Test,hash.test@university.edu,ENR-HSH-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        created = response.json()["data"]["created_students"][0]
        temp_pwd = created["temporary_password"]

        user = User.objects.get(email="hash.test@university.edu")
        self.assertNotEqual(user.password, temp_pwd)
        self.assertTrue(user.password.startswith("pbkdf2_sha256$") or "$" in user.password)
        self.assertTrue(user.check_password(temp_pwd))

    # 20. Password never leaked in normal listings (/auth/students/, /auth/users/)
    def test_20_password_never_leaked_in_listings(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Leak Test,leak.test@university.edu,ENR-LEA-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        # Test listing endpoints
        res_students = self.client.get("/api/v1/auth/students/")
        self.assertEqual(res_students.status_code, status.HTTP_200_OK)
        text_content = res_students.content.decode("utf-8")
        self.assertNotIn("temporary_password", text_content)

        res_users = self.client.get("/api/v1/auth/users/")
        self.assertEqual(res_users.status_code, status.HTTP_200_OK)
        text_content_users = res_users.content.decode("utf-8")
        self.assertNotIn("temporary_password", text_content_users)

    # 21. AuthAuditLog entries created (student_bulk_imported and student_created)
    def test_21_audit_logs_created(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Audit One,audit1@university.edu,ENR-AUD-01,CSE,BT_CSE\n"
            "Audit Two,audit2@university.edu,ENR-AUD-02,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        res = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Check bulk imported audit log
        bulk_log = AuthAuditLog.objects.filter(
            event_type=AuthAuditEventType.STUDENT_BULK_IMPORTED,
            user=self.admin,
        ).first()
        self.assertIsNotNone(bulk_log)
        self.assertEqual(bulk_log.details.get("imported_count"), 2)

        # Check individual student creation audit logs
        user_logs = AuthAuditLog.objects.filter(
            event_type=AuthAuditEventType.STUDENT_CREATED,
        )
        self.assertTrue(user_logs.filter(email="audit1@university.edu").exists() or user_logs.filter(details__email="audit1@university.edu").exists())
        self.assertTrue(user_logs.filter(email="audit2@university.edu").exists() or user_logs.filter(details__email="audit2@university.edu").exists())

    # 22. Successful validate endpoint (/validate/) returns HTTP 200 with preview
    def test_22_validate_endpoint_success(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Val Preview,val.preview@university.edu,ENR-PRV-01,CSE,BT_CSE,2,C,2026-27\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/validate/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.json().get("data", {})
        self.assertTrue(data.get("is_valid"))
        self.assertEqual(data.get("valid_rows_count"), 1)
        self.assertEqual(data.get("error_rows_count"), 0)
        self.assertEqual(len(data.get("valid_rows", [])), 1)
        preview_row = data["valid_rows"][0]
        self.assertEqual(preview_row["email"], "val.preview@university.edu")
        self.assertEqual(preview_row["department_code"], "CSE")
        self.assertEqual(preview_row["program_code"], "BT_CSE")

    # 23. Failed validate endpoint (/validate/) returns HTTP 400 with row error list
    def test_23_validate_endpoint_failure(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Bad Dept,bad.dept@university.edu,ENR-BAD-01,UNKNOWN_DEPT,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/validate/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        res_json = response.json()
        self.assertFalse(res_json.get("success"))
        row_errors = res_json.get("errors", {}).get("row_errors", [])
        self.assertTrue(len(row_errors) > 0)
        self.assertEqual(row_errors[0]["field"], "department")

    # 24. Idempotency / repeated submission handling
    def test_24_repeated_submission_rejected(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Repeat User,repeat@university.edu,ENR-RPT-01,CSE,BT_CSE\n"
        )
        # First submission succeeds
        file1 = self._csv_file(csv_data)
        res1 = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file1}, format="multipart")
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        # Immediate repeated submission with the exact same file is rejected due to duplicate collisions
        file2 = self._csv_file(csv_data)
        res2 = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file2}, format="multipart")
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        errors = res2.json().get("errors", {}).get("row_errors", [])
        self.assertTrue(any("already exists" in e.get("message").lower() for e in errors))

    # 25. Header aliases, case-insensitivity, whitespace normalization, and arbitrary column order
    def test_25_header_aliases_and_normalization(self):
        # Column order shuffled, casing varied, whitespace added, aliases used
        csv_data = (
            "  Prog  , Roll_Number ,  FULL_NAME  ,  EMAIL ADDRESS  , Dept \n"
            " BT_CSE , ENR-NORM-01 , Charlie Brown , charlie.brown@university.edu , CSE \n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="charlie.brown@university.edu")
        self.assertEqual(user.full_name, "Charlie Brown")
        self.assertEqual(user.enrollment_id, "ENR-NORM-01")
        enr = StudentAcademicEnrollment.objects.get(student=user)
        self.assertEqual(enr.department, self.dept_cse)
        self.assertEqual(enr.program, self.prog_cse)

    # 26. Extra non-conflicting columns ignored gracefully
    def test_26_extra_non_conflicting_columns_ignored(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,phone_number,blood_group,notes\n"
            "Extra Cols,extra.cols@university.edu,ENR-EXT-01,CSE,BT_CSE,+1234567890,O+,Honor Student\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(User.objects.filter(email="extra.cols@university.edu").exists())

    # 27. Section normalization and batch_year handling
    def test_27_section_normalization_and_batch_year(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,section,batch_year,academic_year\n"
            "Section Test,sec.test@university.edu,ENR-SEC-01,CSE,BT_CSE, b ,2025,2025-26\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="sec.test@university.edu")
        self.assertEqual(user.batch_year, 2025)
        enr = StudentAcademicEnrollment.objects.get(student=user)
        self.assertEqual(enr.section, "B")
        self.assertEqual(enr.academic_year, "2025-26")

    # 28. Department and program lookup by numeric ID and exact name
    def test_28_lookup_by_id_and_exact_name(self):
        # department by numeric ID, program by exact name
        csv_data = (
            f"full_name,email,enrollment_id,department,program\n"
            f"Name Lookup,name.lookup@university.edu,ENR-LKP-01,{self.dept_cse.id},B.Tech Computer Science\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="name.lookup@university.edu")
        enr = StudentAcademicEnrollment.objects.get(student=user)
        self.assertEqual(enr.department, self.dept_cse)
        self.assertEqual(enr.program, self.prog_cse)

    # 29. CSV text input path (JSON payload with csv_text)
    def test_29_csv_text_input_path(self):
        csv_text = (
            "full_name,email,enrollment_id,department,program\n"
            "Text Path,text.path@university.edu,ENR-TXT-01,CSE,BT_CSE\n"
        )
        # Validate via csv_text
        res_val = self.client.post(
            "/api/v1/auth/students/bulk-import/validate/",
            {"csv_text": csv_text},
            format="json",
        )
        self.assertEqual(res_val.status_code, status.HTTP_200_OK)
        self.assertTrue(res_val.json().get("data", {}).get("is_valid"))

        # Import via csv_text
        res_imp = self.client.post(
            "/api/v1/auth/students/bulk-import/",
            {"csv_text": csv_text},
            format="json",
        )
        self.assertEqual(res_imp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(User.objects.filter(email="text.path@university.edu").exists())

    # 30. Security: No role injection
    def test_30_security_no_role_injection(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,role,is_staff,is_superuser\n"
            "Attacker,attacker@university.edu,ENR-ATK-01,CSE,BT_CSE,admin,true,true\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="attacker@university.edu")
        self.assertEqual(user.role, UserRole.STUDENT)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    # 31. Security: No internal_id injection
    def test_31_security_no_internal_id_injection(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,internal_id\n"
            "ID Attacker,id.attacker@university.edu,ENR-IDA-01,CSE,BT_CSE,ADM-1999-HACKED\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="id.attacker@university.edu")
        self.assertNotEqual(user.internal_id, "ADM-1999-HACKED")
        self.assertTrue(user.internal_id.startswith("STU-"))

    # 32. Security: No password injection
    def test_32_security_no_password_injection(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program,password\n"
            "Pwd Attacker,pwd.attacker@university.edu,ENR-PWD-02,CSE,BT_CSE,PlainPassword123!\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        user = User.objects.get(email="pwd.attacker@university.edu")
        # Injected password must NOT authenticate
        self.assertFalse(user.check_password("PlainPassword123!"))
        # Generated temporary password must authenticate
        temp_pwd = response.json()["data"]["created_students"][0]["temporary_password"]
        self.assertTrue(user.check_password(temp_pwd))

    # 33. Security: No password in audit logs or details
    def test_33_security_no_password_in_audit_logs(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Audit Check,audit.check@university.edu,ENR-AUD-99,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        temp_pwd = response.json()["data"]["created_students"][0]["temporary_password"]

        audit_logs = AuthAuditLog.objects.filter(email__in=["audit.check@university.edu", self.admin.email])
        for log in audit_logs:
            details_str = str(log.details)
            self.assertNotIn(temp_pwd, details_str, "Temporary password must never appear in audit log details")

    # 34. Legacy endpoint is thin compatibility wrapper with deprecation headers
    def test_34_legacy_endpoint_compatibility_wrapper(self):
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Legacy Route,legacy.route@university.edu,ENR-LEG-01,CSE,BT_CSE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/users/import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("Warning", response.headers)
        self.assertIn("POST /api/v1/auth/users/import/ is deprecated", response.headers["Warning"])
        self.assertIn("Link", response.headers)
        self.assertTrue(User.objects.filter(email="legacy.route@university.edu").exists())

    # 35. Complete atomic rollback when provisioning fails mid-batch
    def test_35_atomic_mid_batch_rollback(self):
        initial_users = User.objects.count()
        # Row 1 is valid, Row 2 causes a mid-batch error (e.g. program from different dept)
        csv_data = (
            "full_name,email,enrollment_id,department,program\n"
            "Mid Valid,mid.valid@university.edu,ENR-MID-01,CSE,BT_CSE\n"
            "Mid Invalid,mid.invalid@university.edu,ENR-MID-02,CSE,BT_ECE\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        # Even though row 1 was completely valid, it must NOT exist in DB
        self.assertEqual(User.objects.count(), initial_users)
        self.assertFalse(User.objects.filter(email="mid.valid@university.edu").exists())

