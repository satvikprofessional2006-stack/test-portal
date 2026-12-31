"""
Canonical University Enrollment-ID Positional Parser.

Enforces the verified institutional 10-digit positional structure:
XXX (3 digits) | YYY (3 digits) | ZZZZ (4 digits)
YEAR_CODE      | PROGRAM_CODE   | STUDENT_SERIAL

Examples:
2502140110 -> year_code="250", program_code="214", student_serial="0110"
2602140110 -> year_code="260", program_code="214", student_serial="0110"
2603050042 -> year_code="260", program_code="305", student_serial="0042"
2701010042 -> year_code="270", program_code="101", student_serial="0042"

Leading zeroes are strictly preserved as strings, never converted to integers.
Program codes and year codes are parsed positionally and evaluated dynamically without hardcoding.
"""

import logging
from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = {
    "TOTAL_LENGTH": 10,
    "YEAR_CODE_SLICE": (0, 3),
    "PROGRAM_CODE_SLICE": (3, 6),
    "STUDENT_SERIAL_SLICE": (6, 10),
    "YEAR_CODE_MAP": {
        "250": 2025,
        "260": 2026,
        "270": 2027,
    },
}


def get_parser_config() -> dict:
    return getattr(settings, "ENROLLMENT_ID_CONFIG", DEFAULT_CONFIG)


def resolve_enrollment_year(year_code: str | None) -> int | None:
    """
    Dynamically resolve calendar year from a 3-digit enrollment year code.
    Checks configurable year-code map, then falls back to dynamic 2000 + int(year_code[:2]).
    Never requires hardcoding of specific year codes.
    """
    if not year_code or not str(year_code).isdigit() or len(str(year_code)) != 3:
        return None

    code_str = str(year_code)
    config = get_parser_config()
    year_map = config.get("YEAR_CODE_MAP", {})
    if code_str in year_map:
        return year_map[code_str]

    try:
        # Dynamic institutional convention: first 2 digits represent the 2-digit academic year (e.g. 25 -> 2025, 26 -> 2026)
        prefix_yy = int(code_str[:2])
        return 2000 + prefix_yy
    except (ValueError, TypeError):
        return None


def parse_university_enrollment_id(enrollment_id: str | None) -> dict:
    """
    Parse a university enrollment ID using strict positional extraction:
    - First 3 digits: enrollment year code (XXX)
    - Next 3 digits: Program.code (YYY)
    - Final 4 digits: student serial (ZZZZ)

    Returns:
    {
        "status": "parsed" | "invalid" | "unrecognized",
        "is_parsed": bool,
        "raw_enrollment_id": str,
        "year_code": str | None,
        "program_code": str | None,
        "student_serial": str | None,
        "enrollment_year": int | None,
        "error": str | None,
    }
    """
    # 1. Reject null, empty, non-string
    if enrollment_id is None or not isinstance(enrollment_id, str):
        return {
            "status": "invalid",
            "is_parsed": False,
            "raw_enrollment_id": str(enrollment_id or ""),
            "year_code": None,
            "program_code": None,
            "student_serial": None,
            "enrollment_year": None,
            "error": "Enrollment ID must be a non-empty string.",
        }

    raw = enrollment_id.strip()
    if not raw:
        return {
            "status": "invalid",
            "is_parsed": False,
            "raw_enrollment_id": "",
            "year_code": None,
            "program_code": None,
            "student_serial": None,
            "enrollment_year": None,
            "error": "Enrollment ID cannot be empty or blank.",
        }

    config = get_parser_config()
    expected_length = config.get("TOTAL_LENGTH", 10)

    # 2. Check for exact 10-digit numeric structure
    if len(raw) != expected_length or not raw.isdigit():
        return {
            "status": "unrecognized",
            "is_parsed": False,
            "raw_enrollment_id": raw,
            "year_code": None,
            "program_code": None,
            "student_serial": None,
            "enrollment_year": None,
            "error": f"Enrollment ID must be exactly {expected_length} numeric digits. Received '{raw}'.",
        }

    # 3. Fixed positional slicing
    y_start, y_end = config.get("YEAR_CODE_SLICE", (0, 3))
    p_start, p_end = config.get("PROGRAM_CODE_SLICE", (3, 6))
    s_start, s_end = config.get("STUDENT_SERIAL_SLICE", (6, 10))

    year_code = raw[y_start:y_end]
    program_code = raw[p_start:p_end]
    student_serial = raw[s_start:s_end]  # STRING preserving leading zeroes

    enrollment_year = resolve_enrollment_year(year_code)

    return {
        "status": "parsed",
        "is_parsed": True,
        "raw_enrollment_id": raw,
        "year_code": year_code,
        "program_code": program_code,
        "student_serial": student_serial,
        "enrollment_year": enrollment_year,
        "error": None,
    }


def are_programs_compatible(code_a: str | None, code_b: str | None) -> bool:
    """
    Check if two program code representations refer to the same academic program.
    Dynamically compares values with case, hyphen, and underscore normalization.
    Also queries active EnrollmentProgramMapping records.
    """
    if not code_a or not code_b:
        return False

    norm_a = str(code_a).strip().upper()
    norm_b = str(code_b).strip().upper()

    if norm_a == norm_b:
        return True

    # Hyphen vs underscore normalization (e.g. BTECH-CSE vs BTECH_CSE)
    if norm_a.replace("-", "_") == norm_b.replace("-", "_"):
        return True

    # Check Program.university_enrollment_program_code dynamically
    try:
        from academic.models import Program
        if Program.objects.filter(
            university_enrollment_program_code=norm_a,
            is_active=True,
        ).filter(
            models.Q(code__iexact=norm_b) |
            models.Q(code__iexact=norm_b.replace("-", "_")) |
            models.Q(code__iexact=norm_b.replace("_", "-"))
        ).exists():
            return True

        if Program.objects.filter(
            university_enrollment_program_code=norm_b,
            is_active=True,
        ).filter(
            models.Q(code__iexact=norm_a) |
            models.Q(code__iexact=norm_a.replace("-", "_")) |
            models.Q(code__iexact=norm_a.replace("_", "-"))
        ).exists():
            return True
    except Exception:
        pass

    # Check database-configured EnrollmentProgramMapping table dynamically
    try:
        from academic.models import EnrollmentProgramMapping
        mapped_prog_a = EnrollmentProgramMapping.objects.filter(
            enrollment_code__iexact=norm_a, is_active=True
        ).values_list("program__code", flat=True).first()
        if mapped_prog_a and (
            mapped_prog_a.upper() == norm_b or mapped_prog_a.upper().replace("-", "_") == norm_b.replace("-", "_")
        ):
            return True

        mapped_prog_b = EnrollmentProgramMapping.objects.filter(
            enrollment_code__iexact=norm_b, is_active=True
        ).values_list("program__code", flat=True).first()
        if mapped_prog_b and (
            mapped_prog_b.upper() == norm_a or mapped_prog_b.upper().replace("-", "_") == norm_a.replace("-", "_")
        ):
            return True
    except Exception:
        pass

    return False
