"""Services for Identity & User Provisioning lifecycle, password security, and academic linking."""

import csv
import hashlib
import io
import re
import secrets
import string
import json
import logging
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.signing import TimestampSigner, BadSignature, SignatureExpired
from django.db import transaction, IntegrityError
from django.db.models import Q
from django.utils import timezone

from .models import User, UserRole, AuthAuditEventType, AuthAuditLog, PasswordResetOTP, OTPPurpose

logger = logging.getLogger(__name__)
from academic.models import (
    Department,
    Program,
    Subject,
    FacultySubjectAssignment,
    StudentAcademicEnrollment,
    StudentAcademicMapping,
    MappingStatus,
)
from academic.enrollment_parser import (
    parse_university_enrollment_id,
    are_programs_compatible,
)
from academic.mapping_service import (
    resolve_enrollment_academic_mapping,
    resolve_program_from_university_enrollment_code,
    find_matching_program,
)


def get_client_ip(request) -> str | None:
    """Extract client IP address safely from request headers."""
    if not request:
        return None
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def generate_internal_id(role: str) -> str:
    """
    Generate unique, collision-safe internal institutional ID.
    Format:
    - Faculty: FAC-YYYY-XXXXX
    - Student: STU-YYYY-XXXXXX
    - Proctor: PRC-YYYY-XXXXX
    - Admin:   ADM-YYYY-XXXXX
    """
    prefix_map = {
        UserRole.FACULTY: "FAC",
        UserRole.STUDENT: "STU",
        UserRole.PROCTOR: "PRC",
        UserRole.ADMIN: "ADM",
    }
    prefix = prefix_map.get(role, "USR")
    year = timezone.now().year
    alphabet = string.ascii_uppercase + string.digits

    length = 6 if role == UserRole.STUDENT else 5
    for _ in range(20):
        suffix = "".join(secrets.choice(alphabet) for _ in range(length))
        candidate = f"{prefix}-{year}-{suffix}"
        if not User.objects.filter(internal_id=candidate).exists():
            return candidate

    # High entropy fallback if collision loop is exhausted
    return f"{prefix}-{year}-{secrets.token_hex(4).upper()}"


def generate_temporary_password(length: int = 12) -> str:
    """
    Generate a cryptographically secure random temporary password meeting
    institutional password policies (uppercase, lowercase, digit, symbol).
    """
    specials = "!@#$%&*"
    chars = string.ascii_letters + string.digits + specials
    while True:
        pwd = "".join(secrets.choice(chars) for _ in range(length))
        if (
            any(c.islower() for c in pwd)
            and any(c.isupper() for c in pwd)
            and any(c.isdigit() for c in pwd)
            and any(c in specials for c in pwd)
        ):
            return pwd


def create_faculty_account(
    admin_user: User,
    full_name: str,
    email: str,
    department_id: int,
    program_id: int | None = None,
    subject_ids: list[int] | None = None,
    semester: int | None = None,
    academic_year: str = "2026-27",
    ip_address: str | None = None,
    user_agent: str = "",
) -> tuple[User, str, list[FacultySubjectAssignment]]:
    """
    Chief Admin creates a Faculty account with authoritative academic scoping.
    Returns (faculty_user, temporary_password, assignments).
    """
    email_clean = email.lower().strip()
    if User.objects.filter(email=email_clean).exists():
        raise ValidationError({"email": "An account with this email address already exists."})

    try:
        department = Department.objects.get(pk=department_id, is_active=True)
    except Department.DoesNotExist:
        raise ValidationError({"department_id": "Specified academic department does not exist or is inactive."})

    program = None
    if program_id:
        try:
            program = Program.objects.get(pk=program_id, department=department, is_active=True)
        except Program.DoesNotExist:
            raise ValidationError({"program_id": f"Program does not belong to department '{department.code}'."})

    subjects = []
    if subject_ids:
        found_subjects = Subject.objects.filter(pk__in=subject_ids, department=department, is_active=True)
        if found_subjects.count() != len(set(subject_ids)):
            raise ValidationError({"subject_ids": "One or more subjects do not belong to the selected department."})
        if program:
            for s in found_subjects:
                if s.program and s.program_id != program.id:
                    raise ValidationError({
                        "subject_ids": f"Subject '{s.code}' is tied to program '{s.program.code}', not '{program.code}'."
                    })
        subjects = list(found_subjects)

    internal_id = generate_internal_id(UserRole.FACULTY)
    temp_password = generate_temporary_password(12)

    with transaction.atomic():
        user = User(
            email=email_clean,
            full_name=full_name.strip(),
            role=UserRole.FACULTY,
            internal_id=internal_id,
            department=department.name,
            institution=department.name,
            is_active=True,
            must_change_password=True,
        )
        user.set_password(temp_password)
        user.save()

        assignments = []
        for subj in subjects:
            assignment, _ = FacultySubjectAssignment.objects.get_or_create(
                faculty=user,
                department=department,
                program=program,
                subject=subj,
                semester=semester or subj.semester,
                academic_year=academic_year,
                defaults={"is_active": True},
            )
            assignments.append(assignment)

        AuthAuditLog.log(
            event_type=AuthAuditEventType.FACULTY_CREATED,
            email=user.email,
            user=user,
            success=True,
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "created_by": admin_user.email,
                "internal_id": user.internal_id,
                "department": department.code,
                "assignments_count": len(assignments),
            },
        )

        AuthAuditLog.log(
            event_type=AuthAuditEventType.TEMP_CREDENTIAL_ISSUED,
            email=user.email,
            user=user,
            success=True,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"recipient_role": "faculty", "issued_by": admin_user.email},
        )

    return user, temp_password, assignments


def create_student_account(
    admin_user: User,
    full_name: str,
    email: str,
    enrollment_id: str,
    department_id: int | None = None,
    program_id: int | None = None,
    semester: int = 1,
    section: str = "A",
    batch_year: int | None = None,
    academic_year: str = "2026-27",
    ip_address: str | None = None,
    user_agent: str = "",
    pending_program_code: str | None = None,
    pending_department_code: str | None = None,
) -> tuple[User, str, StudentAcademicEnrollment | None]:
    """
    Chief Admin or provisioning pipeline creates a Student account with academic enrollment.
    If academic master data is available, creates StudentAcademicEnrollment and sets mapping to RESOLVED.
    If academic master data is missing (e.g. Program does not exist yet), creates the Student user account,
    stores enrollment ID and parsed codes, and records academic mapping as PENDING without failing provisioning.
    Returns (student_user, temporary_password, enrollment_or_none).
    """
    email_clean = email.lower().strip()
    enrollment_clean = enrollment_id.strip()

    if User.objects.filter(email=email_clean).exists():
        raise ValidationError({"email": "An account with this email address already exists."})

    if User.objects.filter(enrollment_id=enrollment_clean).exists():
        raise ValidationError({"enrollment_id": f"Enrollment ID '{enrollment_clean}' is already registered."})

    department = None
    if department_id:
        try:
            department = Department.objects.get(pk=department_id, is_active=True)
        except Department.DoesNotExist:
            if not pending_department_code:
                raise ValidationError({"department_id": "Specified academic department does not exist."})

    program = None
    if program_id and department:
        try:
            program = Program.objects.get(pk=program_id, department=department, is_active=True)
        except Program.DoesNotExist:
            if not pending_program_code:
                raise ValidationError({"program_id": f"Program does not belong to department '{department.code}'."})
    elif program_id and not department:
        try:
            program = Program.objects.get(pk=program_id, is_active=True)
            department = program.department
        except Program.DoesNotExist:
            pass

    dept_name = department.name if department else (pending_department_code or "Pending Department")
    internal_id = generate_internal_id(UserRole.STUDENT)
    temp_password = generate_temporary_password(12)

    with transaction.atomic():
        user = User(
            email=email_clean,
            full_name=full_name.strip(),
            role=UserRole.STUDENT,
            internal_id=internal_id,
            enrollment_id=enrollment_clean,
            roll_number=enrollment_clean,
            department=dept_name,
            institution=dept_name,
            batch_year=batch_year,
            is_active=True,
            must_change_password=True,
        )
        user.set_password(temp_password)
        user.save()

        academic_profile = None
        if department and program:
            academic_profile = StudentAcademicEnrollment.objects.create(
                student=user,
                department=department,
                program=program,
                current_semester=semester,
                section=section.strip().upper() if section else "A",
                batch_year=batch_year,
                roll_number=enrollment_clean,
                academic_year=academic_year,
                is_active=True,
            )

        # Server-authoritative mapping & audit
        mapping_result = resolve_enrollment_academic_mapping(
            student=user,
            csv_context={
                "program_code": program.code if program else pending_program_code,
                "department_code": department.code if department else (pending_department_code or ""),
                "semester": semester,
                "section": section,
                "academic_year": academic_year,
                "batch_year": batch_year,
            },
            resolution_source="admin_provisioning" if admin_user else "auto",
            actor_email=admin_user.email if admin_user else "system",
        )

        if not academic_profile and mapping_result.status == MappingStatus.RESOLVED:
            academic_profile = mapping_result.academic_enrollment

        AuthAuditLog.log(
            event_type=AuthAuditEventType.STUDENT_CREATED,
            email=user.email,
            user=user,
            success=True,
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "created_by": admin_user.email if admin_user else "system",
                "internal_id": user.internal_id,
                "enrollment_id": user.enrollment_id,
                "department": department.code if department else (pending_department_code or ""),
                "program": program.code if program else (pending_program_code or ""),
                "semester": semester,
                "mapping_status": mapping_result.status,
            },
        )

        AuthAuditLog.log(
            event_type=AuthAuditEventType.TEMP_CREDENTIAL_ISSUED,
            email=user.email,
            user=user,
            success=True,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"recipient_role": "student", "issued_by": admin_user.email if admin_user else "system"},
        )

    return user, temp_password, academic_profile


def update_student_account(
    admin_user: User,
    student_user: User,
    validated_data: dict,
    ip_address: str | None = None,
    user_agent: str = "",
) -> User:
    """
    Chief Admin updates an existing Student account and academic enrollment.
    Atomically updates User and StudentAcademicEnrollment fields while preserving
    academic invariants and account integrity.
    """
    if student_user.role != UserRole.STUDENT:
        raise ValidationError({"detail": "Target user is not a student account."})

    with transaction.atomic():
        # Lock target user and enrollment rows against concurrent edits
        target_user = User.objects.select_for_update().get(pk=student_user.pk)
        enrollment = StudentAcademicEnrollment.objects.select_for_update().filter(student=target_user).first()

        current_dept = enrollment.department if enrollment else None
        current_prog = enrollment.program if enrollment else None

        # Resolve target department
        target_dept = current_dept
        if "department_id" in validated_data:
            dept_id = validated_data["department_id"]
            try:
                target_dept = Department.objects.get(pk=dept_id, is_active=True)
            except Department.DoesNotExist:
                raise ValidationError({"department_id": "Specified academic department does not exist or is inactive."})

        # Resolve target program
        target_prog = current_prog
        if "program_id" in validated_data:
            prog_id = validated_data["program_id"]
            try:
                target_prog = Program.objects.get(pk=prog_id, is_active=True)
            except Program.DoesNotExist:
                raise ValidationError({"program_id": "Specified academic program does not exist or is inactive."})

        # Invariant: Program must belong to selected Department
        if target_prog and target_dept:
            if target_prog.department_id != target_dept.id:
                raise ValidationError({
                    "program_id": f"Program '{target_prog.code}' does not belong to department '{target_dept.code}'."
                })

        # Validate semester
        if "semester" in validated_data:
            new_sem = validated_data["semester"]
            if new_sem < 1:
                raise ValidationError({"semester": "Semester must be at least 1."})
            if target_prog and new_sem > target_prog.total_semesters:
                raise ValidationError({
                    "semester": f"Semester {new_sem} exceeds program maximum of {target_prog.total_semesters}."
                })

        changed_fields = {}

        # 1. Update Full Name
        if "full_name" in validated_data:
            new_name = validated_data["full_name"].strip()
            if not new_name:
                raise ValidationError({"full_name": "Full name cannot be blank."})
            if target_user.full_name != new_name:
                target_user.full_name = new_name
                changed_fields["full_name"] = True

        # 2. Update Email (Normalized, Unique, Safe)
        if "email" in validated_data:
            new_email = validated_data["email"].lower().strip()
            if not new_email:
                raise ValidationError({"email": "Email cannot be blank."})
            if target_user.email != new_email:
                if User.objects.exclude(pk=target_user.pk).filter(email=new_email).exists():
                    raise ValidationError({"email": "An account with this email address already exists."})
                target_user.email = new_email
                changed_fields["email"] = True

        # 3. Synchronize Department on User
        if target_dept and (not current_dept or target_dept.id != current_dept.id):
            target_user.department = target_dept.name
            target_user.institution = target_dept.name
            changed_fields["department"] = True

        # 4. Synchronize Batch Year on User
        if "batch_year" in validated_data:
            new_batch = validated_data["batch_year"]
            if target_user.batch_year != new_batch:
                target_user.batch_year = new_batch
                changed_fields["batch_year"] = True

        # 5. Handle is_active status (with token invalidation on deactivation)
        if "is_active" in validated_data:
            new_active = validated_data["is_active"]
            if target_user.is_active != new_active:
                if not new_active:
                    deactivate_user_account(
                        admin_user=admin_user,
                        target_user=target_user,
                        ip_address=ip_address,
                        user_agent=user_agent,
                    )
                else:
                    activate_user_account(
                        admin_user=admin_user,
                        target_user=target_user,
                        ip_address=ip_address,
                        user_agent=user_agent,
                    )
                changed_fields["is_active"] = True

        # Save User model updates
        target_user.save()

        # 6. Update StudentAcademicEnrollment
        if enrollment:
            if target_dept:
                enrollment.department = target_dept
            if target_prog:
                if current_prog and current_prog.id != target_prog.id:
                    changed_fields["program"] = True
                enrollment.program = target_prog
            if "semester" in validated_data:
                enrollment.current_semester = validated_data["semester"]
                changed_fields["semester"] = True
            if "section" in validated_data:
                new_sec = validated_data["section"].strip().upper()
                if not new_sec:
                    raise ValidationError({"section": "Section cannot be blank."})
                enrollment.section = new_sec
                changed_fields["section"] = True
            if "batch_year" in validated_data:
                enrollment.batch_year = validated_data["batch_year"]
            if "is_active" in validated_data:
                enrollment.is_active = validated_data["is_active"]
            enrollment.save()
        elif target_dept and target_prog:
            enrollment = StudentAcademicEnrollment.objects.create(
                student=target_user,
                department=target_dept,
                program=target_prog,
                current_semester=validated_data.get("semester", 1),
                section=validated_data.get("section", "A").strip().upper(),
                batch_year=validated_data.get("batch_year"),
                roll_number=target_user.enrollment_id or "",
                is_active=target_user.is_active,
            )
            changed_fields["academic_profile"] = True

        # 7. Re-reconcile academic mapping if department/program changed
        if "department" in changed_fields or "program" in changed_fields:
            try:
                from academic.mapping_service import resolve_enrollment_academic_mapping
                resolve_enrollment_academic_mapping(
                    student=target_user,
                    resolution_source="admin_edit",
                    actor_email=admin_user.email,
                )
            except Exception as exc:
                logger.warning(f"Failed to reconcile mapping for student {target_user.pk}: {exc}")

        # 8. Audit Logging: STUDENT_UPDATED
        if changed_fields:
            AuthAuditLog.log(
                event_type=AuthAuditEventType.STUDENT_UPDATED,
                email=target_user.email,
                user=admin_user,
                success=True,
                ip_address=ip_address,
                user_agent=user_agent,
                details={
                    "student_id": target_user.id,
                    "student_email": target_user.email,
                    "changed_fields": list(changed_fields.keys()),
                    "email_changed": "email" in changed_fields,
                    "updated_by": admin_user.email,
                },
            )

    return target_user


def validate_student_bulk_csv(file_or_content) -> dict:
    """
    Validate a student bulk CSV stream/file prior to any database ingestion.
    Performs:
    1. File-level validation (empty file, decoding, CSV structure, required headers)
    2. In-memory cross-row duplicate detection (duplicate email or enrollment_id within CSV)
    3. Database existence checks (email or enrollment_id already registered)
    4. Academic placement validation (active department, active program belonging to department, valid semester range)

    Returns:
    {
        "is_valid": bool,
        "file_error": str | None,
        "total_rows": int,
        "valid_count": int,
        "error_count": int,
        "errors": list[{"row": int, "field": str, "message": str}],
        "preview_rows": list[dict],
        "valid_rows": list[dict],
    }
    """
    if hasattr(file_or_content, "read"):
        raw_data = file_or_content.read()
    elif isinstance(file_or_content, bytes):
        raw_data = file_or_content
    elif isinstance(file_or_content, str):
        raw_data = file_or_content.encode("utf-8")
    else:
        return {
            "is_valid": False,
            "file_error": "Invalid file input format. Please upload a CSV file.",
            "total_rows": 0,
            "valid_count": 0,
            "error_count": 1,
            "errors": [{"row": 0, "field": "file", "message": "Invalid file format."}],
            "preview_rows": [],
            "valid_rows": [],
        }

    if not raw_data or not raw_data.strip():
        return {
            "is_valid": False,
            "file_error": "Uploaded CSV file is completely empty.",
            "total_rows": 0,
            "valid_count": 0,
            "error_count": 1,
            "errors": [{"row": 0, "field": "file", "message": "Uploaded CSV file is empty."}],
            "preview_rows": [],
            "valid_rows": [],
        }

    # Handle UTF-8 with BOM or fall back to latin-1
    try:
        text = raw_data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw_data.decode("latin-1")
        except Exception as exc:
            return {
                "is_valid": False,
                "file_error": f"Could not decode CSV text: {exc}",
                "total_rows": 0,
                "valid_count": 0,
                "error_count": 1,
                "errors": [{"row": 0, "field": "file", "message": f"Decode error: {exc}"}],
                "preview_rows": [],
                "valid_rows": [],
            }

    try:
        reader = csv.DictReader(io.StringIO(text))
        raw_fieldnames = reader.fieldnames or []
    except Exception as exc:
        return {
            "is_valid": False,
            "file_error": f"Malformed CSV structure: {exc}",
            "total_rows": 0,
            "valid_count": 0,
            "error_count": 1,
            "errors": [{"row": 0, "field": "file", "message": f"Malformed CSV: {exc}"}],
            "preview_rows": [],
            "valid_rows": [],
        }

    if not raw_fieldnames:
        return {
            "is_valid": False,
            "file_error": "CSV file does not contain a header row.",
            "total_rows": 0,
            "valid_count": 0,
            "error_count": 1,
            "errors": [{"row": 0, "field": "file", "message": "No header row found."}],
            "preview_rows": [],
            "valid_rows": [],
        }

    header_aliases = {
        "full_name": ["full_name", "fullname", "name", "student_name", "student name", "full name"],
        "email": ["email", "student_email", "university_email", "email_address", "email address"],
        "enrollment_id": ["enrollment_id", "enrollment", "roll_number", "roll_no", "rollno", "enrollment_number", "enrollment id", "roll number"],
        "department": ["department", "dept", "department_code", "department_id", "dept_code"],
        "program": ["program", "prog", "branch", "program_code", "program_id", "prog_code"],
        "semester": ["semester", "sem", "current_semester"],
        "section": ["section", "sec"],
        "academic_year": ["academic_year", "acad_year", "year"],
        "batch_year": ["batch_year", "batch"],
    }

    col_map = {}
    for raw_col in raw_fieldnames:
        if not raw_col:
            continue
        cleaned = raw_col.strip().lower().replace("-", "_")
        for canonical, aliases in header_aliases.items():
            if cleaned in aliases and canonical not in col_map:
                col_map[canonical] = raw_col
                break

    required_canonical = ["full_name", "email", "enrollment_id", "department", "program"]
    missing_cols = [c for c in required_canonical if c not in col_map]
    if missing_cols:
        err_msg = f"Missing required column(s): {', '.join(sorted(missing_cols))}."
        return {
            "is_valid": False,
            "file_error": err_msg,
            "total_rows": 0,
            "valid_count": 0,
            "error_count": 1,
            "errors": [{"row": 1, "field": "header", "message": err_msg}],
            "preview_rows": [],
            "valid_rows": [],
        }

    # Pre-cache active academic hierarchy for O(1) in-memory checks
    active_depts = list(Department.objects.filter(is_active=True))
    depts_by_code = {d.code.upper(): d for d in active_depts}
    depts_by_id = {str(d.id): d for d in active_depts}
    depts_by_name = {d.name.lower().strip(): d for d in active_depts}

    active_progs = list(Program.objects.filter(is_active=True).select_related("department"))
    progs_by_code = {}
    for p in active_progs:
        progs_by_code[p.code.upper()] = p
        progs_by_code[p.code.upper().replace("-", "_")] = p
        progs_by_code[p.code.upper().replace("_", "-")] = p
    progs_by_id = {str(p.id): p for p in active_progs}
    progs_by_name = {p.name.lower().strip(): p for p in active_progs}

    email_regex = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

    errors = []
    valid_rows = []
    seen_emails_csv = {}
    seen_enrollments_csv = {}
    total_data_rows = 0

    for idx, row in enumerate(reader, start=2):
        # Skip completely empty lines
        if not any(v and str(v).strip() for v in row.values()):
            continue

        total_data_rows += 1
        row_has_error = False

        full_name = str(row.get(col_map["full_name"], "") or "").strip()
        email = str(row.get(col_map["email"], "") or "").strip().lower()
        enrollment_id = str(row.get(col_map["enrollment_id"], "") or "").strip()
        dept_str = str(row.get(col_map["department"], "") or "").strip()
        prog_str = str(row.get(col_map["program"], "") or "").strip()
        sem_str = str(row.get(col_map.get("semester"), "") or "").strip() if "semester" in col_map else ""
        sec_str = str(row.get(col_map.get("section"), "") or "").strip().upper() if "section" in col_map else ""
        acad_str = str(row.get(col_map.get("academic_year"), "") or "").strip() if "academic_year" in col_map else ""
        batch_str = str(row.get(col_map.get("batch_year"), "") or "").strip() if "batch_year" in col_map else ""

        # Validate full_name
        if not full_name:
            errors.append({"row": idx, "field": "full_name", "message": "Full name is required."})
            row_has_error = True

        # Validate email
        if not email:
            errors.append({"row": idx, "field": "email", "message": "Email address is required."})
            row_has_error = True
        elif not email_regex.match(email):
            errors.append({"row": idx, "field": "email", "message": f"Invalid email address format: '{email}'."})
            row_has_error = True
        else:
            if email in seen_emails_csv:
                errors.append({
                    "row": idx,
                    "field": "email",
                    "message": f"Duplicate email '{email}' in CSV (first defined on row {seen_emails_csv[email]})."
                })
                row_has_error = True
            else:
                seen_emails_csv[email] = idx
                if User.objects.filter(email=email).exists():
                    errors.append({
                        "row": idx,
                        "field": "email",
                        "message": f"Email '{email}' already exists and is registered in the system."
                    })
                    row_has_error = True

        # Validate enrollment_id
        parsed_enr = None
        if not enrollment_id:
            errors.append({"row": idx, "field": "enrollment_id", "message": "Enrollment ID is required."})
            row_has_error = True
        else:
            if enrollment_id in seen_enrollments_csv:
                errors.append({
                    "row": idx,
                    "field": "enrollment_id",
                    "message": f"Duplicate enrollment ID '{enrollment_id}' in CSV (first defined on row {seen_enrollments_csv[enrollment_id]})."
                })
                row_has_error = True
            else:
                seen_enrollments_csv[enrollment_id] = idx
                if User.objects.filter(enrollment_id=enrollment_id).exists():
                    errors.append({
                        "row": idx,
                        "field": "enrollment_id",
                        "message": f"Enrollment ID '{enrollment_id}' already exists and is registered in the system."
                    })
                    row_has_error = True
                else:
                    parsed_enr = parse_university_enrollment_id(enrollment_id)

        # Validate department
        dept_obj = None
        if not dept_str:
            errors.append({"row": idx, "field": "department", "message": "Department is required."})
            row_has_error = True
        else:
            dept_obj = depts_by_code.get(dept_str.upper()) or depts_by_id.get(dept_str) or depts_by_name.get(dept_str.lower())
            if not dept_obj:
                errors.append({
                    "row": idx,
                    "field": "department",
                    "message": f"Academic department '{dept_str}' does not exist or is inactive."
                })
                row_has_error = True

        # Validate program
        prog_obj = None
        parsed_prog_code = parsed_enr.get("program_code") if parsed_enr else None
        if not prog_str:
            errors.append({"row": idx, "field": "program", "message": "Program / Branch is required."})
            row_has_error = True
        else:
            # Check CSV conflict with parsed enrollment ID (Requirement 15 & CASE D)
            if parsed_prog_code and not are_programs_compatible(parsed_prog_code, prog_str):
                errors.append({
                    "row": idx,
                    "field": "program",
                    "message": f"Enrollment ID academic mapping conflicts with CSV program: enrollment implies '{parsed_prog_code}' but CSV specifies '{prog_str}'."
                })
                row_has_error = True
            else:
                if parsed_prog_code:
                    prog_obj = resolve_program_from_university_enrollment_code(parsed_prog_code)
                if not prog_obj:
                    prog_obj = progs_by_code.get(prog_str.upper()) or progs_by_id.get(prog_str) or progs_by_name.get(prog_str.lower()) or find_matching_program(prog_str)

                if prog_obj:
                    if dept_obj and prog_obj.department_id != dept_obj.id:
                        errors.append({
                            "row": idx,
                            "field": "program",
                            "message": f"Program '{prog_obj.code}' does not belong to Department '{dept_obj.code}'."
                        })
                        row_has_error = True
                else:
                    # Missing master data handling:
                    # If parsed_prog_code is present and compatible/matches prog_str (Requirement 8 & 9):
                    # Do NOT fail row! It enters PENDING!
                    if parsed_prog_code and are_programs_compatible(parsed_prog_code, prog_str):
                        pass
                    else:
                        errors.append({
                            "row": idx,
                            "field": "program",
                            "message": f"Program '{prog_str}' does not exist or is inactive."
                        })
                        row_has_error = True

        # Validate semester
        semester = 1
        if sem_str:
            try:
                semester = int(sem_str)
                max_sem = prog_obj.total_semesters if prog_obj else 8
                if semester < 1 or semester > max_sem:
                    errors.append({
                        "row": idx,
                        "field": "semester",
                        "message": f"Semester {semester} is invalid for program '{prog_obj.code if prog_obj else prog_str}' (valid range: 1-{max_sem})."
                    })
                    row_has_error = True
            except ValueError:
                errors.append({
                    "row": idx,
                    "field": "semester",
                    "message": f"Semester must be a valid integer, received '{sem_str}'."
                })
                row_has_error = True

        # Validate section
        section = sec_str if sec_str else "A"
        if len(section) > 10:
            errors.append({"row": idx, "field": "section", "message": "Section cannot exceed 10 characters."})
            row_has_error = True

        # Validate academic_year
        academic_year = acad_str if acad_str else "2026-27"

        # Validate batch_year
        batch_year = None
        if batch_str:
            try:
                batch_year = int(batch_str)
                if batch_year < 1900 or batch_year > 2100:
                    errors.append({"row": idx, "field": "batch_year", "message": f"Batch year {batch_year} is out of realistic range."})
                    row_has_error = True
            except ValueError:
                errors.append({"row": idx, "field": "batch_year", "message": f"Batch year must be an integer, received '{batch_str}'."})
                row_has_error = True

        if not row_has_error and dept_obj:
            valid_rows.append({
                "row_number": idx,
                "full_name": full_name,
                "email": email,
                "enrollment_id": enrollment_id,
                "department_id": dept_obj.id,
                "department_code": dept_obj.code,
                "department_name": dept_obj.name,
                "program_id": prog_obj.id if prog_obj else None,
                "program_code": prog_obj.code if prog_obj else (parsed_prog_code or prog_str),
                "program_name": prog_obj.name if prog_obj else (parsed_prog_code or prog_str),
                "semester": semester,
                "section": section,
                "batch_year": batch_year,
                "academic_year": academic_year,
                "is_pending_master": (prog_obj is None),
                "pending_program_code": (prog_obj is None) and (parsed_prog_code or prog_str),
            })

    if total_data_rows == 0:
        err_msg = "CSV file contains headers but no student data rows."
        return {
            "is_valid": False,
            "file_error": err_msg,
            "total_rows": 0,
            "valid_count": 0,
            "error_count": 1,
            "errors": [{"row": 1, "field": "data", "message": err_msg}],
            "preview_rows": [],
            "valid_rows": [],
        }

    is_valid = len(errors) == 0 and len(valid_rows) == total_data_rows

    return {
        "is_valid": is_valid,
        "file_error": None if is_valid else (f"CSV validation failed with {len(errors)} error(s)." if errors else None),
        "total_rows": total_data_rows,
        "valid_count": len(valid_rows),
        "error_count": len(errors),
        "errors": errors,
        "preview_rows": valid_rows[:50],
        "valid_rows": valid_rows if is_valid else [],
    }


class StudentBulkImportError(Exception):
    """Exception raised when bulk student import fails validation or execution."""
    def __init__(self, message: str, val_result: dict | None = None, row_errors: list | None = None):
        super().__init__(message)
        self.message = message
        self.val_result = val_result or {}
        self.row_errors = row_errors or (val_result.get("errors", []) if val_result else [])


def execute_student_bulk_import(
    admin_user: User,
    file_or_content,
    ip_address: str | None = None,
    user_agent: str = "",
) -> dict:
    """
    Execute atomic bulk student account provisioning from validated CSV.
    All-or-nothing transaction strategy: if any validation error or creation failure occurs,
    zero accounts are created, leaving no orphan users or partial records.
    """
    val_result = validate_student_bulk_csv(file_or_content)
    if not val_result["is_valid"]:
        raise StudentBulkImportError(
            val_result.get("file_error") or "CSV validation failed. Please fix row errors before importing.",
            val_result=val_result,
        )

    valid_rows = val_result["valid_rows"]
    if not valid_rows:
        raise StudentBulkImportError("No valid student records found to import.", val_result=val_result)

    created_students = []

    try:
        with transaction.atomic():
            for row in valid_rows:
                user, temp_pwd, profile = create_student_account(
                    admin_user=admin_user,
                    full_name=row["full_name"],
                    email=row["email"],
                    enrollment_id=row["enrollment_id"],
                    department_id=row["department_id"],
                    program_id=row.get("program_id"),
                    semester=row["semester"],
                    section=row["section"],
                    batch_year=row["batch_year"],
                    academic_year=row["academic_year"],
                    ip_address=ip_address,
                    user_agent=user_agent,
                    pending_program_code=row.get("pending_program_code"),
                )
                mapping = getattr(user, "academic_mapping", None)
                mapping_status = mapping.status if mapping else ("RESOLVED" if profile else "PENDING")
                created_students.append({
                    "id": user.id,
                    "full_name": user.full_name,
                    "email": user.email,
                    "internal_id": user.internal_id,
                    "enrollment_id": user.enrollment_id,
                    "department": row["department_code"],
                    "program": row["program_code"],
                    "semester": row["semester"],
                    "section": row["section"],
                    "temporary_password": temp_pwd,
                    "mapping_status": mapping_status,
                })

            AuthAuditLog.log(
                event_type=AuthAuditEventType.STUDENT_BULK_IMPORTED,
                email=admin_user.email,
                user=admin_user,
                success=True,
                ip_address=ip_address,
                user_agent=user_agent,
                details={
                    "total_rows": len(valid_rows),
                    "created_count": len(created_students),
                    "imported_count": len(created_students),
                    "performed_by": admin_user.email,
                },
            )
    except IntegrityError as exc:
        raise StudentBulkImportError(
            f"Database integrity collision during atomic batch import: {exc}. All records were rolled back.",
            val_result=val_result,
        )
    except ValidationError as exc:
        err_msg = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        raise StudentBulkImportError(
            f"Validation error during atomic batch import: {err_msg}. All records were rolled back.",
            val_result=val_result,
        )

    return {
        "success": True,
        "message": f"Successfully imported and provisioned {len(created_students)} student accounts.",
        "data": {
            "total_rows": len(valid_rows),
            "created_count": len(created_students),
            "failed_count": 0,
            "imported_at": timezone.now().isoformat(),
            "imported_by": admin_user.email,
            "students": created_students,
        },
    }


def activate_user_account(
    admin_user: User,
    target_user: User,
    ip_address: str | None = None,
    user_agent: str = "",
) -> None:
    """Chief Admin activates an inactive user account."""
    if target_user.is_active:
        return

    target_user.is_active = True
    target_user.save(update_fields=["is_active"])

    AuthAuditLog.log(
        event_type=AuthAuditEventType.ACCOUNT_ACTIVATED,
        email=target_user.email,
        user=target_user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"performed_by": admin_user.email},
    )


def deactivate_user_account(
    admin_user: User,
    target_user: User,
    ip_address: str | None = None,
    user_agent: str = "",
) -> None:
    """Chief Admin deactivates an active user account."""
    if target_user.id == admin_user.id:
        raise ValidationError({"detail": "Chief Administrator cannot deactivate their own account."})

    if not target_user.is_active:
        return

    target_user.is_active = False
    target_user.save(update_fields=["is_active"])

    # Revoke all outstanding JWT tokens for this user immediately
    try:
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
        from rest_framework_simplejwt.tokens import RefreshToken as RT
        for token in OutstandingToken.objects.filter(user=target_user):
            try:
                RT(token.token).blacklist()
            except Exception:
                pass
    except Exception:
        pass

    AuthAuditLog.log(
        event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED,
        email=target_user.email,
        user=target_user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"performed_by": admin_user.email},
    )


def force_user_password_reset(
    admin_user: User,
    target_user: User,
    ip_address: str | None = None,
    user_agent: str = "",
) -> str:
    """
    Chief Admin forces a password reset on target account.
    Generates a secure temporary password, hashes it, and marks must_change_password=True.
    Returns the one-time temporary password.
    """
    temp_password = generate_temporary_password(12)
    target_user.set_password(temp_password)
    target_user.must_change_password = True
    target_user.save(update_fields=["password", "must_change_password"])

    AuthAuditLog.log(
        event_type=AuthAuditEventType.FORCED_PASSWORD_RESET,
        email=target_user.email,
        user=target_user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"performed_by": admin_user.email},
    )

    AuthAuditLog.log(
        event_type=AuthAuditEventType.TEMP_CREDENTIAL_ISSUED,
        email=target_user.email,
        user=target_user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"issued_by": admin_user.email, "forced_reset": True},
    )

    return temp_password


def request_password_reset(
    email: str,
    ip_address: str | None = None,
    user_agent: str = "",
) -> tuple[bool, str | None]:
    """
    Initiate single-use password reset.
    Returns (success_status, raw_token_for_dev_or_none).
    Guarantees generic response to prevent account enumeration.
    """
    email_clean = email.lower().strip()
    user = User.objects.filter(email=email_clean, is_active=True).first()

    if not user:
        AuthAuditLog.log(
            event_type=AuthAuditEventType.PASSWORD_RESET_REQUESTED,
            email=email_clean,
            success=False,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reason": "Nonexistent or inactive email requested reset"},
        )
        return False, None

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    user.password_reset_token = token_hash
    user.password_reset_expires = timezone.now() + timedelta(minutes=30)
    user.save(update_fields=["password_reset_token", "password_reset_expires"])

    AuthAuditLog.log(
        event_type=AuthAuditEventType.PASSWORD_RESET_REQUESTED,
        email=user.email,
        user=user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"expires_in_minutes": 30},
    )

    try:
        from_email = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@university.edu")
        send_mail(
            subject="Examination Platform Password Reset Token",
            message=f"Hello {user.full_name},\n\nYour single-use password reset token is: {raw_token}\n\nThis token will expire in 30 minutes. If you did not request this, please contact your administrator.",
            from_email=from_email,
            recipient_list=[user.email],
            fail_silently=True,
        )
    except Exception:
        pass

    return True, raw_token


# ─── Secure OTP Engine (Phase P6 Stage 2) ─────────────────────────────────────

OTP_EXPIRY_MINUTES = getattr(settings, "OTP_EXPIRY_MINUTES", 10)
OTP_TTL_MINUTES = OTP_EXPIRY_MINUTES
OTP_RESEND_COOLDOWN_SECONDS = 60


class OTPCooldownError(ValidationError):
    """Raised when an OTP request violates the server-side 60-second cooldown."""
    def __init__(self, message: str, wait_seconds: int = 60):
        super().__init__(message)
        self.wait_seconds = wait_seconds


def generate_otp() -> str:
    """
    Cryptographically secure 6-digit numeric OTP generation.
    Uses Python's secrets module and preserves leading zeros (e.g. '004217').
    """
    val = secrets.randbelow(1_000_000)
    return f"{val:06d}"


def hash_otp(raw_otp: str, email: str = "") -> str:
    """
    Computes a cryptographic SHA-256 hash of the OTP,
    salted with normalized email and application SECRET_KEY.
    """
    salt = f"{email.lower().strip()}:{settings.SECRET_KEY}"
    return hashlib.sha256(f"{salt}:{raw_otp}".encode("utf-8")).hexdigest()


def create_password_reset_otp(
    user: User,
    purpose: str = OTPPurpose.RECOVERY,
    ip_address: str | None = None,
    user_agent: str = "",
) -> tuple[PasswordResetOTP, str]:
    """
    Creates and dispatches a single-use 6-digit OTP for a user.

    1. Enforces 60-second server-side resend cooldown per (user + purpose).
    2. Invalidates previous unused OTPs for the same user and purpose.
    3. Generates cryptographically secure 6-digit OTP.
    4. Hashes the OTP before database persistence (raw OTP is NEVER saved in DB).
    5. Sets expiration (default: 10 minutes, configurable via OTP_EXPIRY_MINUTES).
    6. Sends OTP via email service (Stage 1).
    7. Audits event without ever logging the raw OTP or OTP hash.
    8. Returns (otp_record, raw_otp) to caller.
    """
    cooldown_key = f"otp_cooldown:{user.email.lower()}:{purpose}"
    if cache.get(cooldown_key):
        raise OTPCooldownError(
            "Please wait 60 seconds before requesting another verification code.",
            wait_seconds=60,
        )

    with transaction.atomic():
        # Invalidate previous unused OTPs for this user and purpose
        PasswordResetOTP.objects.filter(
            user=user,
            purpose=purpose,
            is_used=False,
        ).update(is_used=True)

        raw_otp = generate_otp()
        otp_hash = hash_otp(raw_otp, email=user.email)

        validity_minutes = getattr(settings, "OTP_EXPIRY_MINUTES", 10)
        expires_at = timezone.now() + timedelta(minutes=validity_minutes)

        otp_record = PasswordResetOTP.objects.create(
            user=user,
            email=user.email,
            otp_hash=otp_hash,
            purpose=purpose,
            attempts=0,
            max_attempts=5,
            expires_at=expires_at,
            is_used=False,
        )

    # Set server-side cooldown in cache for 60 seconds
    cache.set(cooldown_key, True, timeout=60)

    # Send email notification with OTP
    institution_name = getattr(settings, "INSTITUTION_NAME", "DHRONA Exam Portal")
    try:
        from .email_service import send_password_reset_otp_email
        send_password_reset_otp_email(
            to_email=user.email,
            user_name=user.full_name,
            otp=raw_otp,
            expires_minutes=validity_minutes,
            institution_name=institution_name,
            fail_silently=True,
        )
    except Exception as exc:
        logger.warning("Could not dispatch OTP email to %s: %s", user.email, exc)

    # Audit logging (sanitized: raw OTP is never stored in audit logs)
    AuthAuditLog.log(
        event_type=AuthAuditEventType.OTP_REQUESTED,
        email=user.email,
        user=user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"purpose": purpose, "expires_in_minutes": validity_minutes},
    )

    return otp_record, raw_otp


def verify_password_reset_otp(
    email: str,
    code: str,
    purpose: str = OTPPurpose.RECOVERY,
    ip_address: str | None = None,
    user_agent: str = "",
) -> tuple[bool, str | None, str | None]:
    """
    Verifies a 6-digit OTP against database records in a race-safe manner.

    Returns:
        (success: bool, reset_auth_token_or_none: str | None, error_message: str | None)
    """
    clean_email = email.lower().strip() if email else ""
    clean_code = str(code).strip() if code else ""

    if not clean_email or not clean_code:
        return False, None, "Email address and verification code are required."

    if len(clean_code) != 6 or not clean_code.isdigit():
        return False, None, "Verification code must be exactly 6 digits."

    with transaction.atomic():
        # select_for_update prevents concurrent race conditions
        otp_record = (
            PasswordResetOTP.objects.select_for_update()
            .filter(email=clean_email, purpose=purpose)
            .order_by("-created_at")
            .first()
        )

        if not otp_record:
            AuthAuditLog.log(
                event_type=AuthAuditEventType.OTP_VERIFICATION_FAILED,
                email=clean_email,
                success=False,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "No active OTP found for email/purpose"},
            )
            return False, None, "Invalid or expired verification code."

        # Check if already used or invalidated
        if otp_record.is_used:
            if otp_record.used_at is not None:
                return False, None, "Verification code has already been used."
            if otp_record.attempts >= otp_record.max_attempts:
                return False, None, "Maximum verification attempts exceeded. Code has been invalidated."
            return False, None, "Invalid or expired verification code."

        # Check expiration
        if otp_record.expires_at <= timezone.now():
            otp_record.is_used = True
            otp_record.save(update_fields=["is_used"])
            AuthAuditLog.log(
                event_type=AuthAuditEventType.OTP_EXPIRED,
                email=clean_email,
                user=otp_record.user,
                success=False,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "OTP expired"},
            )
            return False, None, "Verification code has expired. Please request a new code."

        # Check max attempts limit
        if otp_record.attempts >= otp_record.max_attempts:
            otp_record.is_used = True
            otp_record.save(update_fields=["is_used"])
            AuthAuditLog.log(
                event_type=AuthAuditEventType.OTP_VERIFICATION_FAILED,
                email=clean_email,
                user=otp_record.user,
                success=False,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"reason": "Max attempts exceeded"},
            )
            return False, None, "Maximum verification attempts exceeded. Code has been invalidated."

        # Compare constant-time hash
        expected_hash = hash_otp(clean_code, email=clean_email)
        if secrets.compare_digest(expected_hash, otp_record.otp_hash):
            # Success: Mark used
            otp_record.is_used = True
            otp_record.used_at = timezone.now()
            otp_record.save(update_fields=["is_used", "used_at"])

            # Generate short-lived (15 min) opaque cryptographic reset authorization token
            reset_token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(reset_token.encode("utf-8")).hexdigest()
            cache.set(f"reset_auth_token:{token_hash}", {
                "user_id": otp_record.user_id,
                "email": clean_email,
                "purpose": purpose,
            }, timeout=900)

            AuthAuditLog.log(
                event_type=AuthAuditEventType.OTP_VERIFICATION_SUCCESS,
                email=clean_email,
                user=otp_record.user,
                success=True,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"purpose": purpose},
            )
            return True, reset_token, None
        else:
            # Mismatch: increment attempts atomically
            otp_record.attempts += 1
            if otp_record.attempts >= otp_record.max_attempts:
                otp_record.is_used = True
            otp_record.save(update_fields=["attempts", "is_used"])

            AuthAuditLog.log(
                event_type=AuthAuditEventType.OTP_VERIFICATION_FAILED,
                email=clean_email,
                user=otp_record.user,
                success=False,
                ip_address=ip_address,
                user_agent=user_agent,
                details={"attempts": otp_record.attempts, "max_attempts": otp_record.max_attempts},
            )

            if otp_record.is_used:
                return False, None, "Maximum verification attempts exceeded. Code has been invalidated."
            remaining = otp_record.max_attempts - otp_record.attempts
            return False, None, f"Invalid verification code. {remaining} attempt(s) remaining."


def confirm_password_reset(
    raw_token: str,
    new_password: str,
    ip_address: str | None = None,
    user_agent: str = "",
) -> None:
    """
    Confirm password reset using single-use cryptographically verified token.
    Supports both:
    1. Signed reset authorization token from OTP verification.
    2. Legacy single-use URL token.

    Clears token immediately upon use and invalidates all outstanding JWT refresh tokens.
    """
    if not raw_token or not raw_token.strip():
        raise ValidationError({"token": "Password reset token is required."})

    cleaned_token = raw_token.strip()
    user = None

    # 1. Check if token is an opaque reset authorization token from OTP verification or email reset link
    token_hash = hashlib.sha256(cleaned_token.encode("utf-8")).hexdigest()
    cache_key = f"reset_auth_token:{token_hash}"
    cached_entry = cache.get(cache_key)
    if cached_entry:
        purpose = cached_entry.get("purpose")
        if purpose and purpose != OTPPurpose.RECOVERY:
            user = None
        else:
            cache.delete(cache_key)  # Burn immediately on use (single-use & replay protection)
            user_id = cached_entry.get("user_id")
            user = User.objects.filter(pk=user_id, is_active=True).first()
    else:
        # Fallback for legacy signed reset tokens
        try:
            signer = TimestampSigner(salt="examportal.reset_authorization")
            payload_str = signer.unsign(cleaned_token, max_age=86400)
            payload = json.loads(payload_str)
            user_id = payload.get("user_id")
            legacy_entry = cache.get(cache_key)
            if legacy_entry and legacy_entry.get("purpose") == OTPPurpose.RECOVERY:
                cache.delete(cache_key)
                user = User.objects.filter(pk=user_id, is_active=True).first()
        except (BadSignature, SignatureExpired, Exception):
            pass

    # 2. If not an OTP/email reset token, fall back to legacy user.password_reset_token
    if not user:
        token_hash = hashlib.sha256(cleaned_token.encode("utf-8")).hexdigest()
        user = User.objects.filter(
            password_reset_token=token_hash,
            password_reset_expires__gt=timezone.now(),
            is_active=True,
        ).first()

    if not user:
        AuthAuditLog.log(
            event_type=AuthAuditEventType.PASSWORD_RESET_COMPLETED,
            email="unknown",
            success=False,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reason": "Invalid, expired, or previously used token"},
        )
        raise ValidationError({"token": "Invalid or expired password reset token."})

    # Validate new password against standard policies
    validate_password(new_password, user=user)

    user.set_password(new_password)
    user.password_reset_token = ""
    user.password_reset_expires = None
    user.must_change_password = False
    user.save(update_fields=["password", "password_reset_token", "password_reset_expires", "must_change_password"])

    # Invalidate all unused recovery OTPs for this user
    PasswordResetOTP.objects.filter(
        user=user,
        purpose=OTPPurpose.RECOVERY,
        is_used=False,
    ).update(is_used=True)

    # Invalidate all outstanding JWT refresh tokens for this user across devices
    try:
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
        from rest_framework_simplejwt.tokens import RefreshToken as RT
        for tok in OutstandingToken.objects.filter(user=user):
            try:
                RT(tok.token).blacklist()
            except Exception:
                pass
    except Exception:
        pass

    AuthAuditLog.log(
        event_type=AuthAuditEventType.PASSWORD_RESET_COMPLETED,
        email=user.email,
        user=user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"status": "Password successfully reset and outstanding sessions revoked"},
    )


def change_user_password(
    user: User,
    current_password: str,
    new_password: str,
    ip_address: str | None = None,
    user_agent: str = "",
) -> None:
    """
    User changes password (e.g. forced initial change or voluntary profile change).
    Verifies current password, applies validation, updates password, clears must_change_password.
    """
    if not user.check_password(current_password):
        AuthAuditLog.log(
            event_type=AuthAuditEventType.PASSWORD_CHANGED,
            email=user.email,
            user=user,
            success=False,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reason": "Current password verification failed"},
        )
        raise ValidationError({"current_password": "The current password provided is incorrect."})

    if current_password == new_password:
        raise ValidationError({"new_password": "New password cannot be identical to current password."})

    validate_password(new_password, user=user)

    user.set_password(new_password)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])

    AuthAuditLog.log(
        event_type=AuthAuditEventType.PASSWORD_CHANGED,
        email=user.email,
        user=user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"forced_reset_completed": True},
    )


# ─── Email-based Setup and Reset Services (Phase P6 Stage 4) ──────────────────

def create_setup_authorization_token(user: User, validity_seconds: int = 86400) -> str:
    """
    Creates a single-use opaque account setup authorization token.
    The visible token contains only cryptographically random characters (opaque).
    Does NOT expose user_id, email, purpose, nonce, or internal metadata in the token string.
    Stores SHA-256 hash in cache with TTL. Raw token is never stored in DB or cache.
    """
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    cache_key = f"setup_auth_token:{token_hash}"
    if validity_seconds > 0:
        cache.set(
            cache_key,
            {
                "user_id": user.id,
                "email": user.email.lower().strip(),
                "purpose": OTPPurpose.SETUP,
            },
            timeout=validity_seconds,
        )
    return raw_token


def create_reset_authorization_token(user: User, validity_seconds: int = 1800) -> str:
    """
    Creates a single-use opaque password reset authorization token.
    The visible token contains only cryptographically random characters (opaque).
    Does NOT expose user_id, email, purpose, nonce, or internal metadata in the token string.
    Stores SHA-256 hash in cache with TTL. Raw token is never stored in DB or cache.
    """
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    cache_key = f"reset_auth_token:{token_hash}"
    if validity_seconds > 0:
        cache.set(
            cache_key,
            {
                "user_id": user.id,
                "email": user.email.lower().strip(),
                "purpose": OTPPurpose.RECOVERY,
            },
            timeout=validity_seconds,
        )
    return raw_token


def send_student_setup_email(
    admin_user: User,
    student_user: User,
    ip_address: str | None = None,
    user_agent: str = "",
) -> None:
    """
    Dispatches a single-use, secure account setup email to an individual student.
    Does NOT alter student password or temporary credentials.
    """
    if student_user.role != UserRole.STUDENT:
        raise ValidationError({"detail": "Target user is not a student."})

    clean_email = (student_user.email or "").strip().lower()
    if not clean_email:
        raise ValidationError({"email": "Student does not have a registered email address."})

    try:
        from django.core.validators import validate_email
        validate_email(clean_email)
    except ValidationError:
        raise ValidationError({"email": "Student has an invalid email address format."})

    raw_token = create_setup_authorization_token(student_user, validity_seconds=86400)
    frontend_base = getattr(settings, "FRONTEND_URL", "http://localhost:3000").rstrip("/")
    setup_url = f"{frontend_base}/setup-password?token={raw_token}"
    institution_name = getattr(settings, "INSTITUTION_NAME", "DHRONA Exam Portal")

    from .email_service import send_account_invitation_email
    send_account_invitation_email(
        to_email=student_user.email,
        user_name=student_user.full_name,
        setup_url=setup_url,
        institution_name=institution_name,
        expires_hours=24,
        fail_silently=False,
    )

    AuthAuditLog.log(
        event_type=AuthAuditEventType.ACCOUNT_SETUP_EMAIL_SENT,
        email=student_user.email,
        user=student_user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={
            "target_user_id": student_user.id,
            "admin_user_id": admin_user.id,
            "purpose": OTPPurpose.SETUP,
        },
    )


def send_student_reset_email(
    admin_user: User,
    student_user: User,
    ip_address: str | None = None,
    user_agent: str = "",
) -> None:
    """
    Dispatches a single-use, secure password recovery email to an individual student.
    Does NOT alter student password or temporary credentials.
    """
    if student_user.role != UserRole.STUDENT:
        raise ValidationError({"detail": "Target user is not a student."})

    clean_email = (student_user.email or "").strip().lower()
    if not clean_email:
        raise ValidationError({"email": "Student does not have a registered email address."})

    try:
        from django.core.validators import validate_email
        validate_email(clean_email)
    except ValidationError:
        raise ValidationError({"email": "Student has an invalid email address format."})

    raw_token = create_reset_authorization_token(student_user, validity_seconds=1800)
    frontend_base = getattr(settings, "FRONTEND_URL", "http://localhost:3000").rstrip("/")
    reset_url = f"{frontend_base}/reset-password?token={raw_token}"
    institution_name = getattr(settings, "INSTITUTION_NAME", "DHRONA Exam Portal")

    from .email_service import send_password_reset_email
    send_password_reset_email(
        to_email=student_user.email,
        user_name=student_user.full_name,
        reset_url=reset_url,
        institution_name=institution_name,
        expires_minutes=30,
        fail_silently=False,
    )

    AuthAuditLog.log(
        event_type=AuthAuditEventType.PASSWORD_RESET_EMAIL_SENT,
        email=student_user.email,
        user=student_user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={
            "target_user_id": student_user.id,
            "admin_user_id": admin_user.id,
            "purpose": OTPPurpose.RECOVERY,
        },
    )


def validate_bulk_email_filters(filters: dict) -> dict:
    """
    Validates composable academic targeting filters for bulk email.
    Enforces AND logic and cross-entity relational constraints.
    """
    if not isinstance(filters, dict):
        raise ValidationError({"filters": "Filters must be a JSON object."})

    allowed_keys = {"department_id", "program_id", "semester", "section", "batch_year"}
    unknown_keys = set(filters.keys()) - allowed_keys
    if unknown_keys:
        raise ValidationError({"filters": f"Unsupported filter key(s): {', '.join(sorted(unknown_keys))}."})

    validated = {}
    target_dept = None
    target_program = None

    if "department_id" in filters:
        dept_val = filters["department_id"]
        if not isinstance(dept_val, int) or dept_val <= 0:
            raise ValidationError({"department_id": "Department ID must be a positive integer."})
        target_dept = Department.objects.filter(pk=dept_val, is_active=True).first()
        if not target_dept:
            raise ValidationError({"department_id": "Specified Department does not exist or is inactive."})
        validated["department_id"] = dept_val

    if "program_id" in filters:
        prog_val = filters["program_id"]
        if not isinstance(prog_val, int) or prog_val <= 0:
            raise ValidationError({"program_id": "Program ID must be a positive integer."})
        target_program = Program.objects.filter(pk=prog_val, is_active=True).first()
        if not target_program:
            raise ValidationError({"program_id": "Specified Program does not exist or is inactive."})
        if target_dept and target_program.department_id != target_dept.id:
            raise ValidationError({
                "program_id": f"Program '{target_program.name}' does not belong to Department '{target_dept.name}'."
            })
        validated["program_id"] = prog_val

    if "semester" in filters:
        sem_val = filters["semester"]
        if not isinstance(sem_val, int) or sem_val <= 0:
            raise ValidationError({"semester": "Semester must be a positive integer."})
        if target_program and sem_val > target_program.total_semesters:
            raise ValidationError({
                "semester": f"Semester {sem_val} exceeds total semesters ({target_program.total_semesters}) for Program '{target_program.name}'."
            })
        if not target_program and sem_val > 12:
            raise ValidationError({"semester": "Semester cannot exceed 12."})
        validated["semester"] = sem_val

    if "section" in filters:
        sec_val = filters["section"]
        if not isinstance(sec_val, str) or not sec_val.strip():
            raise ValidationError({"section": "Section cannot be empty."})
        sec_clean = sec_val.strip().upper()
        if len(sec_clean) > 10:
            raise ValidationError({"section": "Section cannot exceed 10 characters."})
        validated["section"] = sec_clean

    if "batch_year" in filters:
        batch_val = filters["batch_year"]
        if not isinstance(batch_val, int) or batch_val < 2000 or batch_val > 2100:
            raise ValidationError({"batch_year": "Batch year must be between 2000 and 2100."})
        validated["batch_year"] = batch_val

    return validated


def get_bulk_email_targets(filters: dict) -> tuple[int, list[User]]:
    """
    Queries active student recipients matching validated academic filters.
    Returns (requested_count, eligible_students).
    """
    from django.core.validators import validate_email

    qs = User.objects.filter(role=UserRole.STUDENT, is_active=True)

    if "department_id" in filters:
        qs = qs.filter(academic_profile__department_id=filters["department_id"])
    if "program_id" in filters:
        qs = qs.filter(academic_profile__program_id=filters["program_id"])
    if "semester" in filters:
        qs = qs.filter(academic_profile__current_semester=filters["semester"])
    if "section" in filters:
        qs = qs.filter(academic_profile__section=filters["section"])
    if "batch_year" in filters:
        by = filters["batch_year"]
        qs = qs.filter(Q(academic_profile__batch_year=by) | Q(batch_year=by))

    qs = qs.distinct()
    requested_count = qs.count()

    eligible_students = []
    for student in qs:
        clean_email = (student.email or "").strip().lower()
        if not clean_email:
            continue
        try:
            validate_email(clean_email)
            eligible_students.append(student)
        except ValidationError:
            continue

    return requested_count, eligible_students


def dispatch_bulk_student_emails(
    admin_user: User,
    email_type: str,
    filters: dict,
    ip_address: str | None = None,
    user_agent: str = "",
) -> dict:
    """
    Dispatches unique, individual setup or reset emails to students matching filters.
    Returns execution statistics: {"requested": int, "eligible": int, "emails_sent": int}.
    """
    if email_type not in ("setup", "reset"):
        raise ValidationError({"email_type": "email_type must be either 'setup' or 'reset'."})

    validated_filters = validate_bulk_email_filters(filters)
    requested_count, eligible_students = get_bulk_email_targets(validated_filters)

    frontend_base = getattr(settings, "FRONTEND_URL", "http://localhost:3000").rstrip("/")
    institution_name = getattr(settings, "INSTITUTION_NAME", "DHRONA Exam Portal")
    sent_count = 0

    from .email_service import send_account_invitation_email, send_password_reset_email

    for student in eligible_students:
        try:
            if email_type == "setup":
                raw_token = create_setup_authorization_token(student, validity_seconds=86400)
                setup_url = f"{frontend_base}/setup-password?token={raw_token}"
                success = send_account_invitation_email(
                    to_email=student.email,
                    user_name=student.full_name,
                    setup_url=setup_url,
                    institution_name=institution_name,
                    expires_hours=24,
                    fail_silently=True,
                )
            else:  # email_type == "reset"
                raw_token = create_reset_authorization_token(student, validity_seconds=1800)
                reset_url = f"{frontend_base}/reset-password?token={raw_token}"
                success = send_password_reset_email(
                    to_email=student.email,
                    user_name=student.full_name,
                    reset_url=reset_url,
                    institution_name=institution_name,
                    expires_minutes=30,
                    fail_silently=True,
                )
            if success:
                sent_count += 1
        except Exception as exc:
            logger.warning("Failed to send bulk %s email to student %s: %s", email_type, student.email, exc)

    audit_event = (
        AuthAuditEventType.BULK_SETUP_EMAIL_SENT
        if email_type == "setup"
        else AuthAuditEventType.BULK_PASSWORD_RESET_EMAIL_SENT
    )

    AuthAuditLog.log(
        event_type=audit_event,
        email=admin_user.email,
        user=admin_user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={
            "email_type": email_type,
            "filters": validated_filters,
            "requested": requested_count,
            "eligible": len(eligible_students),
            "emails_sent": sent_count,
        },
    )

    return {
        "requested": requested_count,
        "eligible": len(eligible_students),
        "emails_sent": sent_count,
    }


def confirm_account_setup(
    raw_token: str,
    new_password: str,
    ip_address: str | None = None,
    user_agent: str = "",
) -> None:
    """
    Completes initial account setup using a single-use setup authorization token.
    Clears must_change_password and burns authorization immediately.
    """
    if not raw_token or not raw_token.strip():
        raise ValidationError({"token": "Account setup token is required."})

    cleaned_token = raw_token.strip()
    user = None

    token_hash = hashlib.sha256(cleaned_token.encode("utf-8")).hexdigest()
    cache_key = f"setup_auth_token:{token_hash}"
    cached_entry = cache.get(cache_key)

    if cached_entry:
        if cached_entry.get("purpose") != OTPPurpose.SETUP:
            raise ValidationError({"token": "Invalid token purpose."})
        cache.delete(cache_key)  # Burn immediately (single-use & replay protection)
        user_id = cached_entry.get("user_id")
        user = User.objects.filter(pk=user_id, is_active=True).first()
    else:
        # Fallback for legacy signed setup tokens
        try:
            signer = TimestampSigner(salt="examportal.setup_authorization")
            payload_str = signer.unsign(cleaned_token, max_age=86400)
            payload = json.loads(payload_str)
            user_id = payload.get("user_id")
            legacy_entry = cache.get(cache_key)
            if legacy_entry and legacy_entry.get("purpose") == OTPPurpose.SETUP:
                cache.delete(cache_key)
                user = User.objects.filter(pk=user_id, is_active=True).first()
        except (BadSignature, SignatureExpired, Exception):
            pass

    if not user:
        AuthAuditLog.log(
            event_type=AuthAuditEventType.ACCOUNT_SETUP_COMPLETED,
            email="unknown",
            success=False,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"reason": "Invalid, expired, or previously used setup token"},
        )
        raise ValidationError({"token": "Invalid or expired account setup token."})

    validate_password(new_password, user=user)

    user.set_password(new_password)
    user.must_change_password = False
    user.save(update_fields=["password", "must_change_password"])

    # Invalidate outstanding tokens if any
    try:
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
        from rest_framework_simplejwt.tokens import RefreshToken as RT
        for ot in OutstandingToken.objects.filter(user=user):
            try:
                RT(ot.token).blacklist()
            except Exception:
                pass
    except Exception:
        pass

    AuthAuditLog.log(
        event_type=AuthAuditEventType.ACCOUNT_SETUP_COMPLETED,
        email=user.email,
        user=user,
        success=True,
        ip_address=ip_address,
        user_agent=user_agent,
        details={"status": "Account setup completed successfully"},
    )
