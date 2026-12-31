"""
Comprehensive Test Suite for 10-Digit Positional University Enrollment-ID Mapping & Automatic Reconciliation.

Verifies the verified institutional 10-digit structure:
XXX (3 digits) | YYY (3 digits) | ZZZZ (4 digits)
YEAR_CODE      | PROGRAM_CODE   | STUDENT_SERIAL

Required minimal verification cases:
1. 250 + 214 + 0110
2. 260 + 214 + 0110
3. 260 + 305 + 0042
4. 270 + 101 + 0042

Verifies:
- Positional parsing without hardcoded values
- Dynamic Program lookup (no hardcoded 214)
- Dynamic Year resolution (no hardcoded 250)
- Preservation of leading zeroes in student serial as STRING
- Missing Program -> PENDING mapping
- Later Program creation -> Automatic reconciliation to RESOLVED
- Idempotent reconciliation (no duplicate enrollments)
- CSV Program mismatch -> Row rejected
- Existing manual assignment protection -> CONFLICT
- Security: non-admin access blocked
"""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User, UserRole, AuthAuditLog, AuthAuditEventType
from academic.models import (
    Department,
    Program,
    StudentAcademicEnrollment,
    EnrollmentProgramMapping,
    StudentAcademicMapping,
    MappingStatus,
)
from academic.enrollment_parser import (
    parse_university_enrollment_id,
    resolve_enrollment_year,
    are_programs_compatible,
)
from academic.mapping_service import (
    resolve_enrollment_academic_mapping,
    reconcile_pending_academic_mappings,
    resolve_program_from_university_enrollment_code,
    find_matching_program,
)


class PositionalEnrollmentParserUnitTests(TestCase):
    """Unit tests verifying the 3+3+4 positional enrollment ID parser."""

    def test_01_case_250_214_0110(self):
        res = parse_university_enrollment_id("2502140110")
        self.assertTrue(res["is_parsed"])
        self.assertEqual(res["status"], "parsed")
        self.assertEqual(res["year_code"], "250")
        self.assertEqual(res["program_code"], "214")
        self.assertEqual(res["student_serial"], "0110")
        self.assertIsInstance(res["student_serial"], str)
        self.assertEqual(res["enrollment_year"], 2025)
        self.assertEqual(res["raw_enrollment_id"], "2502140110")

    def test_02_case_260_214_0110(self):
        res = parse_university_enrollment_id("2602140110")
        self.assertTrue(res["is_parsed"])
        self.assertEqual(res["year_code"], "260")
        self.assertEqual(res["program_code"], "214")
        self.assertEqual(res["student_serial"], "0110")
        self.assertEqual(res["enrollment_year"], 2026)

    def test_03_case_260_305_0042(self):
        res = parse_university_enrollment_id("2603050042")
        self.assertTrue(res["is_parsed"])
        self.assertEqual(res["year_code"], "260")
        self.assertEqual(res["program_code"], "305")
        self.assertEqual(res["student_serial"], "0042")
        self.assertIsInstance(res["student_serial"], str)
        self.assertTrue(res["student_serial"].startswith("00"))
        self.assertEqual(res["enrollment_year"], 2026)

    def test_04_case_270_101_0042(self):
        res = parse_university_enrollment_id("2701010042")
        self.assertTrue(res["is_parsed"])
        self.assertEqual(res["year_code"], "270")
        self.assertEqual(res["program_code"], "101")
        self.assertEqual(res["student_serial"], "0042")
        self.assertEqual(res["enrollment_year"], 2027)

    def test_05_dynamic_year_resolution(self):
        # Must resolve years dynamically without hardcoding a single year
        self.assertEqual(resolve_enrollment_year("250"), 2025)
        self.assertEqual(resolve_enrollment_year("260"), 2026)
        self.assertEqual(resolve_enrollment_year("270"), 2027)
        self.assertEqual(resolve_enrollment_year("280"), 2028)
        self.assertEqual(resolve_enrollment_year("290"), 2029)
        self.assertIsNone(resolve_enrollment_year("invalid"))
        self.assertIsNone(resolve_enrollment_year(""))

    def test_06_validation_rejections(self):
        # Empty or null
        self.assertFalse(parse_university_enrollment_id("").get("is_parsed"))
        self.assertFalse(parse_university_enrollment_id(None).get("is_parsed"))
        # Non-string
        self.assertFalse(parse_university_enrollment_id(1234567890).get("is_parsed"))
        # Fewer than 10 digits
        self.assertFalse(parse_university_enrollment_id("250214011").get("is_parsed"))
        # More than 10 digits
        self.assertFalse(parse_university_enrollment_id("25021401109").get("is_parsed"))
        # Contains non-digits
        self.assertFalse(parse_university_enrollment_id("250214011A").get("is_parsed"))
        self.assertFalse(parse_university_enrollment_id("ABCDEFGHIJ").get("is_parsed"))


class PositionalAcademicMappingIntegrationTests(TestCase):
    """Integration test suite for dynamic academic mapping & automatic reconciliation."""

    def setUp(self):
        self.client = APIClient()

        # Academic Master Data
        self.dept_cse = Department.objects.create(code="CSE", name="Computer Science and Engineering")
        self.dept_ece = Department.objects.create(code="ECE", name="Electronics and Communication")

        # Dynamic Programs with explicit university_enrollment_program_code
        self.prog_214 = Program.objects.create(
            department=self.dept_cse,
            code="214",
            university_enrollment_program_code="214",
            name="Computer Science 214",
            total_semesters=8,
        )
        self.prog_305 = Program.objects.create(
            department=self.dept_ece,
            code="305",
            university_enrollment_program_code="305",
            name="Electronics 305",
            total_semesters=8,
        )
        self.prog_201 = Program.objects.create(
            department=self.dept_ece,
            code="201",
            university_enrollment_program_code="201",
            name="Telecommunication 201",
            total_semesters=8,
        )

        # Admin User
        self.admin = User.objects.create_user(
            email="chief.admin@university.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Chief Administrator",
            internal_id="ADM-2026-000001",
        )

        self.client.force_authenticate(user=self.admin)

    def _csv_file(self, content_str: str, filename: str = "students.csv"):
        return SimpleUploadedFile(
            name=filename,
            content=content_str.encode("utf-8"),
            content_type="text/csv",
        )

    # ─────────────────────────────────────────────────────────────────────────
    # CASE A: IMMEDIATE RESOLUTION (Dynamic Program 214 and Program 305)
    # ─────────────────────────────────────────────────────────────────────────
    def test_case_a_immediate_resolution_program_214(self):
        # 2502140110: year=250, prog=214, serial=0110
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Student TwoFourteen,stu214@university.edu,2502140110,CSE,214,1,A,2025-26\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        student = User.objects.get(email="stu214@university.edu")

        # Enrollment ID is string
        self.assertEqual(student.enrollment_id, "2502140110")
        self.assertIsInstance(student.enrollment_id, str)

        # StudentAcademicEnrollment created and linked
        enrollment = StudentAcademicEnrollment.objects.get(student=student)
        self.assertEqual(enrollment.program, self.prog_214)
        self.assertEqual(enrollment.department, self.dept_cse)

        # StudentAcademicMapping is RESOLVED with year_code and student_serial preserved
        mapping = StudentAcademicMapping.objects.get(student=student)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertEqual(mapping.year_code, "250")
        self.assertEqual(mapping.program_code, "214")
        self.assertEqual(mapping.student_serial, "0110")
        self.assertIsInstance(mapping.student_serial, str)
        self.assertEqual(mapping.academic_enrollment, enrollment)

    def test_case_a_immediate_resolution_program_305(self):
        # 2603050042: year=260, prog=305, serial=0042
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Student ThreeOFive,stu305@university.edu,2603050042,ECE,305,2,B,2026-27\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        student = User.objects.get(email="stu305@university.edu")

        enrollment = StudentAcademicEnrollment.objects.get(student=student)
        self.assertEqual(enrollment.program, self.prog_305)
        self.assertEqual(enrollment.department, self.dept_ece)

        mapping = StudentAcademicMapping.objects.get(student=student)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertEqual(mapping.year_code, "260")
        self.assertEqual(mapping.program_code, "305")
        self.assertEqual(mapping.student_serial, "0042")

    # ─────────────────────────────────────────────────────────────────────────
    # CASE B: MISSING PROGRAM -> PENDING MAPPING
    # ─────────────────────────────────────────────────────────────────────────
    def test_case_b_missing_program_enters_pending(self):
        # 2609990110: Program 999 does not exist yet
        self.assertFalse(Program.objects.filter(code="999").exists())

        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Pending Student,pending@university.edu,2609990110,CSE,999,1,A,2026-27\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        student = User.objects.get(email="pending@university.edu")

        # Student user is created and valid
        self.assertEqual(student.role, UserRole.STUDENT)
        self.assertEqual(student.enrollment_id, "2609990110")

        # StudentAcademicEnrollment is NOT prematurely created
        self.assertFalse(StudentAcademicEnrollment.objects.filter(student=student).exists())

        # Academic mapping is stored as PENDING with exact extracted parts
        mapping = StudentAcademicMapping.objects.get(student=student)
        self.assertEqual(mapping.status, MappingStatus.PENDING)
        self.assertEqual(mapping.year_code, "260")
        self.assertEqual(mapping.program_code, "999")
        self.assertEqual(mapping.student_serial, "0110")
        self.assertEqual(mapping.unresolved_entity_type, "Program")
        self.assertIsNone(mapping.resolved_at)

    # ─────────────────────────────────────────────────────────────────────────
    # CASE C: LATER CREATION & AUTOMATIC RECONCILIATION
    # ─────────────────────────────────────────────────────────────────────────
    def test_case_c_later_creation_triggers_automatic_reconciliation(self):
        # 1. Provision student with missing Program 999
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Reconcile Student,reconcile@university.edu,2609990110,CSE,999,3,C,2026-27\n"
        )
        file = self._csv_file(csv_data)
        self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        student = User.objects.get(email="reconcile@university.edu")
        mapping = StudentAcademicMapping.objects.get(student=student)
        self.assertEqual(mapping.status, MappingStatus.PENDING)
        self.assertFalse(StudentAcademicEnrollment.objects.filter(student=student).exists())

        # 2. Administrator creates Program 999 later
        prog_999 = Program.objects.create(
            department=self.dept_cse,
            code="999",
            university_enrollment_program_code="999",
            name="Robotics 999",
            total_semesters=8,
        )

        # 3. Post-save signal automatically reconciles student!
        mapping.refresh_from_db()
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertIsNotNone(mapping.resolved_at)

        # Enrollment is created with preserved semester and section
        enrollment = StudentAcademicEnrollment.objects.get(student=student)
        self.assertEqual(enrollment.program, prog_999)
        self.assertEqual(enrollment.current_semester, 3)
        self.assertEqual(enrollment.section, "C")

        # 4. Reconciliation is idempotent
        res = reconcile_pending_academic_mappings(program=prog_999)
        self.assertEqual(res["reconciled_count"], 0)
        self.assertEqual(StudentAcademicEnrollment.objects.filter(student=student).count(), 1)

    # ─────────────────────────────────────────────────────────────────────────
    # CASE D: CSV MISMATCH REJECTED
    # ─────────────────────────────────────────────────────────────────────────
    def test_case_d_csv_mismatch_rejected(self):
        # Enrollment ID implies 214, but CSV specifies 305
        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Mismatch Student,mismatch@university.edu,2502140110,ECE,305,1,A,2025-26\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        res_json = response.json()
        row_errors = res_json.get("errors", {}).get("row_errors", [])
        self.assertTrue(len(row_errors) > 0)
        self.assertEqual(row_errors[0]["field"], "program")
        self.assertIn("conflicts with csv program", row_errors[0]["message"].lower())
        self.assertIn("214", row_errors[0]["message"])
        self.assertIn("305", row_errors[0]["message"])

        # No student was created
        self.assertFalse(User.objects.filter(email="mismatch@university.edu").exists())

    # ─────────────────────────────────────────────────────────────────────────
    # CASE E: MANUAL ASSIGNMENT PROTECTION
    # ─────────────────────────────────────────────────────────────────────────
    def test_case_e_manual_assignment_protection(self):
        # Existing manual assignment to Program 201
        student = User.objects.create_user(
            email="manual@university.edu",
            password="ManualPassword123!",
            role=UserRole.STUDENT,
            full_name="Manual Assignment Student",
            internal_id="STU-2026-666666",
            enrollment_id="2602020110",  # Implies Program 202
        )
        manual_enrollment = StudentAcademicEnrollment.objects.create(
            student=student,
            department=self.dept_ece,
            program=self.prog_201,  # Manually assigned to Program 201
            current_semester=4,
            section="A",
            academic_year="2026-27",
            roll_number="2602020110",
        )

        # Resolve mapping
        mapping = resolve_enrollment_academic_mapping(student=student)

        # Status is CONFLICT, manual assignment preserved
        self.assertEqual(mapping.status, MappingStatus.CONFLICT)
        self.assertIn("Automatic overwrite blocked", mapping.conflict_reason)
        self.assertIn("201", mapping.conflict_reason)
        self.assertIn("202", mapping.conflict_reason)

        manual_enrollment.refresh_from_db()
        self.assertEqual(manual_enrollment.program, self.prog_201)

    # ─────────────────────────────────────────────────────────────────────────
    # CASE F: DISTINCT PROGRAM CODE VS UNIVERSITY ENROLLMENT PROGRAM CODE
    # ─────────────────────────────────────────────────────────────────────────
    def test_case_f_distinct_program_code_and_university_enrollment_code(self):
        # Create Program with code="BTECH-CSE" and university_enrollment_program_code="101"
        prog_cse = Program.objects.create(
            department=self.dept_cse,
            code="BTECH-CSE",
            university_enrollment_program_code="101",
            name="Bachelor of Technology in Computer Science",
            total_semesters=8,
        )

        csv_data = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Alice BTech,alice.btech@university.edu,2701010042,CSE,BTECH-CSE,1,A,2027-28\n"
        )
        file = self._csv_file(csv_data)
        response = self.client.post("/api/v1/auth/students/bulk-import/", {"file": file}, format="multipart")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        student = User.objects.get(email="alice.btech@university.edu")

        # Resolves to prog_cse via university_enrollment_program_code
        enrollment = StudentAcademicEnrollment.objects.get(student=student)
        self.assertEqual(enrollment.program, prog_cse)
        self.assertEqual(enrollment.program.code, "BTECH-CSE")
        self.assertEqual(enrollment.program.university_enrollment_program_code, "101")

        mapping = StudentAcademicMapping.objects.get(student=student)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertEqual(mapping.program_code, "101")
        self.assertEqual(mapping.student_serial, "0042")

    def test_case_g_program_api_validation(self):
        # Invalid length (2 digits)
        res = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept_cse.id,
                "code": "TEST-PROG-1",
                "university_enrollment_program_code": "21",
                "name": "Test Program 1",
            },
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("exactly 3 numeric digits", str(res.json()))

        # Invalid chars (non-numeric)
        res2 = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept_cse.id,
                "code": "TEST-PROG-2",
                "university_enrollment_program_code": "21A",
                "name": "Test Program 2",
            },
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid exactly 3 digits
        res3 = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept_cse.id,
                "code": "TEST-PROG-3",
                "university_enrollment_program_code": "789",
                "name": "Test Program 3",
            },
        )
        self.assertEqual(res3.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res3.json()["university_enrollment_program_code"], "789")

        # Duplicate university_enrollment_program_code rejected
        res4 = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept_cse.id,
                "code": "TEST-PROG-4",
                "university_enrollment_program_code": "789",
                "name": "Test Program 4",
            },
        )
        self.assertEqual(res4.status_code, status.HTTP_400_BAD_REQUEST)

    # ─────────────────────────────────────────────────────────────────────────
    # SECURITY & ADMIN VISIBILITY
    # ─────────────────────────────────────────────────────────────────────────
    def test_security_non_admin_blocked(self):
        student = User.objects.create_user(
            email="regular.student@university.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Regular Student",
            internal_id="STU-2026-555555",
            enrollment_id="2502140110",
        )
        self.client.force_authenticate(user=student)

        res = self.client.get("/api/v1/academic/student-mappings/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

        res_reconcile = self.client.post("/api/v1/academic/student-mappings/reconcile/")
        self.assertEqual(res_reconcile.status_code, status.HTTP_403_FORBIDDEN)


class ExclusiveUniversityEnrollmentProgramCodeRegressionTests(TestCase):
    """
    REGRESSION TEST:
    Proves that an enrollment ID's middle 3 digits resolve EXCLUSIVELY against
    Program.university_enrollment_program_code, NEVER against Program.code.

    Program A:
        program.code = "214"
        university_enrollment_program_code = "305"

    Program B:
        program.code = "BTECH-ECE"
        university_enrollment_program_code = "214"

    Enrollment ID:
        2502140110 (middle 3 digits = "214")

    MUST resolve to Program B, not Program A.
    """

    def setUp(self):
        self.dept_cse = Department.objects.create(code="CSE", name="Computer Science and Engineering")
        self.dept_ece = Department.objects.create(code="ECE", name="Electronics and Communication")

    def test_enrollment_id_resolves_exclusively_to_program_b_not_program_a(self):
        # Program A has code="214", but university_enrollment_program_code="305"
        prog_a = Program.objects.create(
            department=self.dept_cse,
            code="214",
            university_enrollment_program_code="305",
            name="Program A",
            total_semesters=8,
        )

        # Program B has code="BTECH-ECE", but university_enrollment_program_code="214"
        prog_b = Program.objects.create(
            department=self.dept_ece,
            code="BTECH-ECE",
            university_enrollment_program_code="214",
            name="Program B",
            total_semesters=8,
        )

        # Student with enrollment_id="2502140110" (middle 3 digits = "214")
        student = User.objects.create_user(
            email="stu.regression@university.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Regression Student",
            internal_id="STU-2026-888888",
            enrollment_id="2502140110",
        )

        # 1. Direct resolver function test
        resolved = resolve_program_from_university_enrollment_code("214")
        self.assertEqual(resolved, prog_b)
        self.assertNotEqual(resolved, prog_a)

        # 2. Service resolution test
        mapping = resolve_enrollment_academic_mapping(student=student)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertIsNotNone(mapping.academic_enrollment)

        # MUST resolve to Program B, NOT Program A!
        self.assertEqual(mapping.academic_enrollment.program, prog_b)
        self.assertNotEqual(mapping.academic_enrollment.program, prog_a)
        self.assertEqual(mapping.academic_enrollment.program.code, "BTECH-ECE")
        self.assertEqual(mapping.academic_enrollment.program.university_enrollment_program_code, "214")

    def test_missing_program_never_falls_back_to_program_code(self):
        # Only Program A exists with code="214" and university_enrollment_program_code="305"
        prog_a = Program.objects.create(
            department=self.dept_cse,
            code="214",
            university_enrollment_program_code="305",
            name="Program A",
            total_semesters=8,
        )

        student = User.objects.create_user(
            email="pending.stu@university.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Pending Student",
            internal_id="STU-2026-888889",
            enrollment_id="2502140110",
        )

        # Since no program has university_enrollment_program_code="214",
        # it MUST NOT fall back to Program A (which has code="214")!
        mapping = resolve_enrollment_academic_mapping(student=student)
        self.assertEqual(mapping.status, MappingStatus.PENDING)
        self.assertIsNone(mapping.academic_enrollment)
        self.assertFalse(StudentAcademicEnrollment.objects.filter(student=student).exists())


class AdminDefinedProgramCodeTests(TestCase):
    """
    Tests proving that the university enrollment program code is NOT a predefined list,
    not hardcoded, accepts any valid 3-digit numeric string, and resolves dynamically
    from the database value entered by the administrator.
    """

    def setUp(self):
        self.client = APIClient()
        self.dept = Department.objects.create(code="ENG", name="Engineering")
        self.admin = User.objects.create_user(
            email="super.admin@university.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Super Admin",
            internal_id="ADM-2026-999999",
        )
        self.client.force_authenticate(user=self.admin)

    def test_api_accepts_and_rejects_program_codes(self):
        # 1. Reject empty / missing
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_EMPTY",
            "name": "Program Empty",
            "university_enrollment_program_code": "",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Reject 2 digits ("21")
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_21",
            "name": "Program 21",
            "university_enrollment_program_code": "21",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 3. Reject 4 digits ("1234")
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_1234",
            "name": "Program 1234",
            "university_enrollment_program_code": "1234",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 4. Reject alphabetic ("ABC")
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_ABC",
            "name": "Program ABC",
            "university_enrollment_program_code": "ABC",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 5. Reject alphanumeric ("21A")
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_21A",
            "name": "Program 21A",
            "university_enrollment_program_code": "21A",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 6. Reject whitespace ("2 14")
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_SPACE",
            "name": "Program Space",
            "university_enrollment_program_code": "2 14",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 7. Reject negative ("-214")
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_NEG",
            "name": "Program Neg",
            "university_enrollment_program_code": "-214",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 8. Reject float format ("214.0")
        res = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_FLOAT",
            "name": "Program Float",
            "university_enrollment_program_code": "214.0",
        })
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # 9. Accept arbitrary valid 3-digit codes (stored as string)
        for code in ["214", "215", "305", "101", "999", "123", "402", "517", "888"]:
            res = self.client.post("/api/v1/academic/programs/", {
                "department": self.dept.id,
                "code": f"PROG_{code}",
                "name": f"Program {code}",
                "university_enrollment_program_code": code,
            })
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, f"Failed to create program with code {code}")
            data = res.json()
            self.assertEqual(data["university_enrollment_program_code"], code)
            self.assertIsInstance(data["university_enrollment_program_code"], str)

        # 10. Duplicate codes rejected
        res_dup = self.client.post("/api/v1/academic/programs/", {
            "department": self.dept.id,
            "code": "PROG_DUP_214",
            "name": "Program Duplicate 214",
            "university_enrollment_program_code": "214",
        })
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)

    def test_dynamic_arbitrary_codes_resolution(self):
        """
        Verify that programs created with arbitrary 3-digit codes (214, 215, 305, 101, 517)
        all resolve dynamically from enrollment IDs without hardcoding.
        """
        codes = ["214", "215", "305", "101", "517"]
        programs = {}
        for c in codes:
            programs[c] = Program.objects.create(
                department=self.dept,
                code=f"BRANCH_{c}",
                university_enrollment_program_code=c,
                name=f"Branch {c}",
                total_semesters=8,
            )

        for c in codes:
            # Create student with enrollment_id: "260" + c + "0001"
            enrollment_id = f"260{c}0001"
            student = User.objects.create_user(
                email=f"student_{c}@university.edu",
                password="Password123!",
                role=UserRole.STUDENT,
                full_name=f"Student {c}",
                internal_id=f"STU-2026-{c}001",
                enrollment_id=enrollment_id,
            )
            # Direct resolver
            resolved = resolve_program_from_university_enrollment_code(c)
            self.assertEqual(resolved, programs[c])

            # Service resolver
            mapping = resolve_enrollment_academic_mapping(student=student)
            self.assertEqual(mapping.status, MappingStatus.RESOLVED)
            self.assertEqual(mapping.academic_enrollment.program, programs[c])
            self.assertEqual(mapping.academic_enrollment.program.university_enrollment_program_code, c)

    def test_specified_regression_prog_a_prog_b_then_305(self):
        """
        Important regression test from specification:
        Create:
            Program A: admin-entered enrollment code = 214
            Program B: admin-entered enrollment code = 517
        Then verify:
            2502140110 -> Program A
            2605170042 -> Program B
        Then create another Program with code 305 and verify:
            2603050042 -> that Program
        """
        # 1. Create Program A with code 214
        prog_a = Program.objects.create(
            department=self.dept,
            code="DEPT_PROG_A",
            university_enrollment_program_code="214",
            name="Program A",
            total_semesters=8,
        )

        # 2. Create Program B with code 517
        prog_b = Program.objects.create(
            department=self.dept,
            code="DEPT_PROG_B",
            university_enrollment_program_code="517",
            name="Program B",
            total_semesters=8,
        )

        stu_1 = User.objects.create_user(
            email="stu1@university.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Student 1",
            internal_id="STU-2026-000001",
            enrollment_id="2502140110",
        )
        stu_2 = User.objects.create_user(
            email="stu2@university.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Student 2",
            internal_id="STU-2026-000002",
            enrollment_id="2605170042",
        )

        # Verify 2502140110 -> Program A
        map_1 = resolve_enrollment_academic_mapping(student=stu_1)
        self.assertEqual(map_1.status, MappingStatus.RESOLVED)
        self.assertEqual(map_1.academic_enrollment.program, prog_a)
        self.assertEqual(map_1.academic_enrollment.program.university_enrollment_program_code, "214")

        # Verify 2605170042 -> Program B
        map_2 = resolve_enrollment_academic_mapping(student=stu_2)
        self.assertEqual(map_2.status, MappingStatus.RESOLVED)
        self.assertEqual(map_2.academic_enrollment.program, prog_b)
        self.assertEqual(map_2.academic_enrollment.program.university_enrollment_program_code, "517")

        # 3. Create another Program with code 305
        prog_c = Program.objects.create(
            department=self.dept,
            code="DEPT_PROG_C",
            university_enrollment_program_code="305",
            name="Program C",
            total_semesters=8,
        )

        stu_3 = User.objects.create_user(
            email="stu3@university.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Student 3",
            internal_id="STU-2026-000003",
            enrollment_id="2603050042",
        )

        # Verify 2603050042 -> Program C
        map_3 = resolve_enrollment_academic_mapping(student=stu_3)
        self.assertEqual(map_3.status, MappingStatus.RESOLVED)
        self.assertEqual(map_3.academic_enrollment.program, prog_c)
        self.assertEqual(map_3.academic_enrollment.program.university_enrollment_program_code, "305")


class ProgramActiveDefaultRegressionTests(TestCase):
    """Regression tests verifying Program.is_active defaults to True in all input formats."""

    def setUp(self):
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.admin = User.objects.create_superuser(
            email="admin_active_test@univ.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Admin Active",
            internal_id="ADM-2026-ACT01",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_omitted_is_active_json_defaults_to_true(self):
        payload = {
            "department": self.dept.id,
            "code": "PROG_JSON_DEF",
            "university_enrollment_program_code": "811",
            "name": "Program JSON Default",
            "total_semesters": 8,
        }
        res = self.client.post("/api/v1/academic/programs/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        prog = Program.objects.get(code="PROG_JSON_DEF")
        self.assertTrue(prog.is_active)

    def test_omitted_is_active_form_data_defaults_to_true(self):
        payload = {
            "department": str(self.dept.id),
            "code": "PROG_FORM_DEF",
            "university_enrollment_program_code": "812",
            "name": "Program Form Default",
            "total_semesters": "8",
        }
        res = self.client.post("/api/v1/academic/programs/", payload, format="multipart")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        prog = Program.objects.get(code="PROG_FORM_DEF")
        self.assertTrue(prog.is_active)

    def test_omitted_is_active_querydict_defaults_to_true(self):
        from django.http import QueryDict
        from academic.serializers import ProgramSerializer

        qd = QueryDict("", mutable=True)
        qd.update({
            "department": self.dept.id,
            "code": "PROG_QD_DEF",
            "university_enrollment_program_code": "813",
            "name": "Program QD Default",
            "total_semesters": 8,
        })
        ser = ProgramSerializer(data=qd)
        self.assertTrue(ser.is_valid(), ser.errors)
        prog = ser.save()
        self.assertTrue(prog.is_active)

    def test_explicit_is_active_true(self):
        payload = {
            "department": self.dept.id,
            "code": "PROG_EXP_TRUE",
            "university_enrollment_program_code": "814",
            "name": "Program Exp True",
            "total_semesters": 8,
            "is_active": True,
        }
        res = self.client.post("/api/v1/academic/programs/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        prog = Program.objects.get(code="PROG_EXP_TRUE")
        self.assertTrue(prog.is_active)

    def test_explicit_is_active_false(self):
        payload = {
            "department": self.dept.id,
            "code": "PROG_EXP_FALSE",
            "university_enrollment_program_code": "815",
            "name": "Program Exp False",
            "total_semesters": 8,
            "is_active": False,
        }
        res = self.client.post("/api/v1/academic/programs/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        prog = Program.objects.get(code="PROG_EXP_FALSE")
        self.assertFalse(prog.is_active)


class EndToEndReconciliationLifecycleApiTests(TestCase):
    """
    Production API-level lifecycle tests verifying both directions:
    1. STUDENT FIRST -> PROGRAM SECOND
    2. PROGRAM FIRST -> STUDENT SECOND
    """

    def setUp(self):
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.admin = User.objects.create_superuser(
            email="admin_lifecycle@univ.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Admin Lifecycle",
            internal_id="ADM-2026-LIFE01",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_direction_student_first_then_program_later_production_api(self):
        # 1. Ensure Program enrollment code 333 does not exist
        self.assertFalse(Program.objects.filter(university_enrollment_program_code="333").exists())

        # 2. Bulk import student with enrollment_id = 2603330110, sem = 1, sec = A
        csv_text = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Pooja Singh,pooja333@univ.edu,2603330110,CSE,333,1,A,2026-27\n"
        )
        csv_file = SimpleUploadedFile("students.csv", csv_text.encode("utf-8"), content_type="text/csv")
        import_res = self.client.post(
            "/api/v1/auth/students/bulk-import/",
            {"file": csv_file},
            format="multipart",
        )
        self.assertEqual(import_res.status_code, status.HTTP_201_CREATED)

        # 3. Confirm student exists, mapping = PENDING, NO StudentAcademicEnrollment yet
        stu = User.objects.get(email="pooja333@univ.edu")
        mapping = StudentAcademicMapping.objects.get(student=stu)
        self.assertEqual(mapping.status, MappingStatus.PENDING)
        self.assertEqual(mapping.program_code, "333")
        self.assertEqual(mapping.year_code, "260")
        self.assertEqual(mapping.student_serial, "0110")
        self.assertIsNone(StudentAcademicEnrollment.objects.filter(student=stu).first())

        # 4. Create Program through real admin API with university_enrollment_program_code = 333
        prog_res = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept.id,
                "code": "BTECH-AI",
                "university_enrollment_program_code": "333",
                "name": "B.Tech Artificial Intelligence",
                "total_semesters": 8,
            },
            format="json",
        )
        self.assertEqual(prog_res.status_code, status.HTTP_201_CREATED)

        # 5. Confirm automatically: mapping = RESOLVED, enrollment exists with preserved sem & sec
        mapping.refresh_from_db()
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        enr = StudentAcademicEnrollment.objects.filter(student=stu).first()
        self.assertIsNotNone(enr)
        self.assertEqual(enr.program.university_enrollment_program_code, "333")
        self.assertEqual(enr.program.code, "BTECH-AI")
        self.assertEqual(enr.current_semester, 1)
        self.assertEqual(enr.section, "A")
        self.assertEqual(enr.academic_year, "2026-27")

    def test_direction_program_first_then_student_later_production_api(self):
        # 1. Create Program through real admin API with university_enrollment_program_code = 444
        prog_res = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept.id,
                "code": "BTECH-CSBS",
                "university_enrollment_program_code": "444",
                "name": "B.Tech CS & Business Systems",
                "total_semesters": 8,
            },
            format="json",
        )
        self.assertEqual(prog_res.status_code, status.HTTP_201_CREATED)

        # 2. Bulk import student with enrollment_id = 2604440110, sem = 3, sec = B
        csv_text = (
            "full_name,email,enrollment_id,department,program,semester,section,academic_year\n"
            "Anil Kumar,anil444@univ.edu,2604440110,CSE,444,3,B,2026-27\n"
        )
        csv_file = SimpleUploadedFile("students.csv", csv_text.encode("utf-8"), content_type="text/csv")
        import_res = self.client.post(
            "/api/v1/auth/students/bulk-import/",
            {"file": csv_file},
            format="multipart",
        )
        self.assertEqual(import_res.status_code, status.HTTP_201_CREATED)

        # 3. Confirm immediate: mapping = RESOLVED, enrollment exists, sem = 3, sec = B
        stu = User.objects.get(email="anil444@univ.edu")
        mapping = StudentAcademicMapping.objects.get(student=stu)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertEqual(mapping.program_code, "444")
        enr = StudentAcademicEnrollment.objects.filter(student=stu).first()
        self.assertIsNotNone(enr)
        self.assertEqual(enr.program.university_enrollment_program_code, "444")
        self.assertEqual(enr.program.code, "BTECH-CSBS")
        self.assertEqual(enr.current_semester, 3)
        self.assertEqual(enr.section, "B")


class LegacyUnmappedStudentRecoveryTests(TestCase):
    """
    Tests ensuring pre-existing or legacy students who possess NO StudentAcademicMapping
    are safely recovered when their Program is created, without overriding existing enrollments.
    """

    def setUp(self):
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.admin = User.objects.create_superuser(
            email="admin_recovery@univ.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Admin Recovery",
            internal_id="ADM-2026-REC01",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_unmapped_student_without_enrollment_reconciled(self):
        # Pre-existing student without StudentAcademicMapping and without StudentAcademicEnrollment
        stu = User.objects.create_user(
            email="unmapped_no_enr@univ.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Unmapped No Enr",
            internal_id="STU-2026-UNM001",
            enrollment_id="2605550110",
        )
        self.assertIsNone(getattr(stu, "academic_mapping", None))
        self.assertIsNone(getattr(stu, "academic_profile", None))

        # Admin creates Program 555
        prog_res = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept.id,
                "code": "PROG-555",
                "university_enrollment_program_code": "555",
                "name": "Program 555",
                "total_semesters": 8,
            },
            format="json",
        )
        self.assertEqual(prog_res.status_code, status.HTTP_201_CREATED)

        # Mapping must be created, resolved, and StudentAcademicEnrollment created
        mapping = StudentAcademicMapping.objects.get(student=stu)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertEqual(mapping.program_code, "555")
        enr = StudentAcademicEnrollment.objects.filter(student=stu).first()
        self.assertIsNotNone(enr)
        self.assertEqual(enr.program.code, "PROG-555")

    def test_unmapped_student_with_matching_enrollment_not_replaced(self):
        # Pre-existing program 666
        prog = Program.objects.create(
            department=self.dept,
            code="BTECH-666",
            university_enrollment_program_code="666",
            name="Program 666",
            total_semesters=8,
        )
        # Pre-existing student with matching enrollment but NO mapping
        stu = User.objects.create_user(
            email="unmapped_match@univ.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Unmapped Match",
            internal_id="STU-2026-UNM002",
            enrollment_id="2606660110",
        )
        existing_enr = StudentAcademicEnrollment.objects.create(
            student=stu,
            department=self.dept,
            program=prog,
            current_semester=4,
            section="C",
            academic_year="2026-27",
            roll_number="2606660110",
            is_active=True,
        )
        self.assertIsNone(getattr(stu, "academic_mapping", None))

        # Trigger reconciliation
        reconcile_pending_academic_mappings(program=prog)

        # Mapping is created and marked RESOLVED
        mapping = StudentAcademicMapping.objects.get(student=stu)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        # Existing enrollment must NOT be replaced or duplicated
        all_enrs = list(StudentAcademicEnrollment.objects.filter(student=stu))
        self.assertEqual(len(all_enrs), 1)
        self.assertEqual(all_enrs[0].id, existing_enr.id)
        self.assertEqual(all_enrs[0].current_semester, 4)
        self.assertEqual(all_enrs[0].section, "C")

    def test_unmapped_student_with_conflicting_enrollment_flagged_conflict(self):
        # Pre-existing student assigned manually to CSE program
        prog_cse = Program.objects.create(
            department=self.dept,
            code="BTECH-CSE-MANUAL",
            university_enrollment_program_code="100",
            name="B.Tech CSE Manual",
            total_semesters=8,
        )
        stu = User.objects.create_user(
            email="unmapped_conflict@univ.edu",
            password="Password123!",
            role=UserRole.STUDENT,
            full_name="Unmapped Conflict",
            internal_id="STU-2026-UNM003",
            enrollment_id="2607770110",  # Implies program 777
        )
        manual_enr = StudentAcademicEnrollment.objects.create(
            student=stu,
            department=self.dept,
            program=prog_cse,
            current_semester=2,
            section="B",
            academic_year="2026-27",
            roll_number="2607770110",
            is_active=True,
        )
        self.assertIsNone(getattr(stu, "academic_mapping", None))

        # Admin creates Program 777
        prog_res = self.client.post(
            "/api/v1/academic/programs/",
            {
                "department": self.dept.id,
                "code": "PROG-777",
                "university_enrollment_program_code": "777",
                "name": "Program 777",
                "total_semesters": 8,
            },
            format="json",
        )
        self.assertEqual(prog_res.status_code, status.HTTP_201_CREATED)

        # Mapping is created and marked CONFLICT; manual enrollment is preserved
        mapping = StudentAcademicMapping.objects.get(student=stu)
        self.assertEqual(mapping.status, MappingStatus.CONFLICT)
        self.assertIn("Automatic overwrite blocked", mapping.conflict_reason)
        # Authoritative enrollment is unchanged
        manual_enr.refresh_from_db()
        self.assertEqual(manual_enr.program, prog_cse)


class GeneralStudentCreationMappingTests(TestCase):
    """Verifies Fix 3: general student creation via AdminUserCreateSerializer creates & resolves mapping."""

    def setUp(self):
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.prog = Program.objects.create(
            department=self.dept,
            code="BTECH-888",
            university_enrollment_program_code="888",
            name="Program 888",
            total_semesters=8,
        )
        self.admin = User.objects.create_superuser(
            email="admin_gen_user@univ.edu",
            password="AdminPassword123!",
            role=UserRole.ADMIN,
            full_name="Admin Gen User",
            internal_id="ADM-2026-GEN01",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin)

    def test_admin_user_create_serializer_creates_and_resolves_mapping(self):
        payload = {
            "email": "individual_student@univ.edu",
            "full_name": "Individual Student",
            "role": "student",
            "enrollment_id": "2608880110",
        }
        res = self.client.post("/api/v1/auth/users/", payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        stu = User.objects.get(email="individual_student@univ.edu")
        mapping = StudentAcademicMapping.objects.filter(student=stu).first()
        self.assertIsNotNone(mapping)
        self.assertEqual(mapping.status, MappingStatus.RESOLVED)
        self.assertEqual(mapping.program_code, "888")
        self.assertEqual(mapping.academic_enrollment.program, self.prog)




