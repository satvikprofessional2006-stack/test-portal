"""
Academic Mapping and Automatic Reconciliation Service.

Server-authoritative academic resolution layer operating between enrollment ID parsing
and StudentAcademicEnrollment provisioning.
Deterministic, idempotent, auditable, and transaction-safe.
"""

import logging
from django.db import transaction, models
from django.utils import timezone
from django.conf import settings

from accounts.models import User, AuthAuditEventType, AuthAuditLog
from .models import (
    Department,
    Program,
    StudentAcademicEnrollment,
    EnrollmentProgramMapping,
    StudentAcademicMapping,
    MappingStatus,
)
from .enrollment_parser import (
    parse_university_enrollment_id,
    are_programs_compatible,
    get_parser_config,
)

logger = logging.getLogger(__name__)


def resolve_program_from_university_enrollment_code(enrollment_prog_code: str | None) -> Program | None:
    """
    Resolve an enrollment ID's middle 3 digits EXCLUSIVELY against:
    Program.university_enrollment_program_code (and database EnrollmentProgramMapping if configured).

    CRITICAL INSTITUTIONAL INVARIANT:
    Do NOT use Program.code as a fallback for enrollment-ID resolution.
    Program.code and university_enrollment_program_code are intentionally separate concepts.

    Flow:
    Enrollment ID -> parse middle 3 digits -> Program.university_enrollment_program_code -> matching Program.
    """
    if not enrollment_prog_code:
        return None

    clean_code = str(enrollment_prog_code).strip()

    # 1. Exclusive primary lookup: Program.university_enrollment_program_code
    prog = Program.objects.filter(
        university_enrollment_program_code=clean_code,
        is_active=True,
    ).first()
    if prog:
        return prog

    # 2. Check database-configured EnrollmentProgramMapping table
    rule = EnrollmentProgramMapping.objects.filter(
        enrollment_code__iexact=clean_code,
        is_active=True,
    ).select_related("program", "department").first()
    if rule and rule.program and rule.program.is_active:
        return rule.program

    norm_code = clean_code.replace("-", "_")
    rule_norm = EnrollmentProgramMapping.objects.filter(
        enrollment_code__iexact=norm_code,
        is_active=True,
    ).select_related("program", "department").first()
    if rule_norm and rule_norm.program and rule_norm.program.is_active:
        return rule_norm.program

    # CRITICAL: Never fall back to Program.code
    return None


def find_matching_program(program_identifier: str | None) -> Program | None:
    """
    Look up an active Program dynamically by Program.code.
    Used for general program resolution (e.g. CSV program column or code lookups).
    For enrollment-ID resolution, use resolve_program_from_university_enrollment_code().
    """
    if not program_identifier:
        return None

    clean_code = str(program_identifier).strip()

    # 1. Match by Program.code
    prog = Program.objects.filter(code__iexact=clean_code, is_active=True).first()
    if prog:
        return prog

    # 1b. Check with hyphen/underscore normalization
    norm_code = clean_code.replace("-", "_")
    prog = Program.objects.filter(code__iexact=norm_code, is_active=True).first()
    if prog:
        return prog

    # 2. Check EnrollmentProgramMapping table
    rule = EnrollmentProgramMapping.objects.filter(
        enrollment_code__iexact=clean_code,
        is_active=True,
    ).select_related("program", "department").first()
    if rule and rule.program and rule.program.is_active:
        return rule.program

    return None


def resolve_enrollment_academic_mapping(
    student: User,
    csv_context: dict | None = None,
    resolution_source: str = "auto",
    actor_email: str | None = None,
) -> StudentAcademicMapping:
    """
    Resolve enrollment-ID academic mapping for a student.

    Possible states:
    - RESOLVED: Required academic entities exist, StudentAcademicEnrollment created/linked.
    - PENDING: Academic entity does not exist yet; student remains valid.
    - CONFLICT: Manual academic assignment or CSV mismatch prevents silent overwrite.
    - INVALID: Enrollment ID is malformed or unparseable.

    Idempotent: Running multiple times does not produce duplicate enrollments.
    """
    enrollment_id = (student.enrollment_id or "").strip()
    parsed = parse_university_enrollment_id(enrollment_id)

    with transaction.atomic():
        mapping, _ = StudentAcademicMapping.objects.get_or_create(
            student=student,
            defaults={
                "enrollment_id": enrollment_id,
                "raw_enrollment_id": enrollment_id,
                "parsed_data": parsed,
                "program_code": parsed.get("program_code") or "",
                "department_code": parsed.get("department_code") or "",
                "status": MappingStatus.PENDING,
                "resolution_source": resolution_source,
            },
        )

        if csv_context:
            parsed["context"] = csv_context
        elif mapping.parsed_data and "context" in mapping.parsed_data:
            parsed["context"] = mapping.parsed_data["context"]

        mapping.raw_enrollment_id = enrollment_id
        mapping.enrollment_id = enrollment_id
        mapping.parsed_data = parsed
        extracted_program = parsed.get("program_code") or ""
        mapping.year_code = parsed.get("year_code") or ""
        mapping.program_code = extracted_program
        mapping.student_serial = parsed.get("student_serial") or ""
        mapping.department_code = parsed.get("department_code") or ""
        mapping.last_attempted_at = timezone.now()

        saved_ctx = parsed.get("context") or {}

        # Handle invalid enrollment ID
        if not enrollment_id or parsed.get("status") == "invalid":
            mapping.status = MappingStatus.INVALID
            mapping.conflict_reason = "Enrollment ID is empty or malformed."
            mapping.save()
            AuthAuditLog.log(
                event_type=AuthAuditEventType.ACADEMIC_MAPPING_INVALID,
                email=student.email,
                user=student,
                success=False,
                details={
                    "enrollment_id": enrollment_id,
                    "reason": mapping.conflict_reason,
                    "actor": actor_email or "system",
                },
            )
            return mapping

        # Requirement 14: Manual Assignment Protection
        # If student already has an active academic enrollment (e.g. manually assigned),
        # NEVER silently overwrite it with a conflicting parsed program!
        existing_profile = getattr(student, "academic_profile", None)
        if existing_profile and existing_profile.program:
            existing_prog_code = existing_profile.program.code
            if extracted_program and not are_programs_compatible(extracted_program, existing_prog_code):
                mapping.status = MappingStatus.CONFLICT
                mapping.conflict_reason = (
                    f"Existing manual academic assignment ({existing_prog_code}) "
                    f"conflicts with enrollment-derived program ({extracted_program}). "
                    f"Automatic overwrite blocked."
                )
                mapping.save()
                AuthAuditLog.log(
                    event_type=AuthAuditEventType.ACADEMIC_MAPPING_CONFLICT,
                    email=student.email,
                    user=student,
                    success=False,
                    details={
                        "enrollment_id": enrollment_id,
                        "existing_program": existing_prog_code,
                        "enrollment_program": extracted_program,
                        "reason": mapping.conflict_reason,
                        "actor": actor_email or "system",
                    },
                )
                return mapping

        # Check CSV context conflict if provided
        if csv_context and csv_context.get("program_code"):
            csv_prog_code = csv_context["program_code"]
            if extracted_program and not are_programs_compatible(extracted_program, csv_prog_code):
                mapping.status = MappingStatus.CONFLICT
                mapping.conflict_reason = (
                    f"Enrollment ID academic mapping conflicts with CSV program: "
                    f"enrollment implies '{extracted_program}' but CSV specifies '{csv_prog_code}'."
                )
                mapping.save()
                AuthAuditLog.log(
                    event_type=AuthAuditEventType.ACADEMIC_MAPPING_CONFLICT,
                    email=student.email,
                    user=student,
                    success=False,
                    details={
                        "enrollment_id": enrollment_id,
                        "csv_program": csv_prog_code,
                        "enrollment_program": extracted_program,
                        "reason": mapping.conflict_reason,
                        "actor": actor_email or "system",
                    },
                )
                return mapping

        # Resolve academic program entity
        effective_ctx = csv_context or saved_ctx
        if extracted_program:
            # University enrollment ID's middle 3 digits MUST resolve EXCLUSIVELY against:
            # Program.university_enrollment_program_code
            # Do NOT use Program.code as a fallback for enrollment-ID resolution.
            lookup_code = extracted_program
            target_program = resolve_program_from_university_enrollment_code(extracted_program)
        else:
            lookup_code = effective_ctx.get("program_code") if effective_ctx else None
            target_program = find_matching_program(lookup_code)

        if target_program:
            dept = target_program.department

            # Validate department if provided in context
            if effective_ctx and effective_ctx.get("department_code"):
                csv_dept = effective_ctx["department_code"]
                if dept.code.upper() != csv_dept.upper():
                    mapping.status = MappingStatus.CONFLICT
                    mapping.conflict_reason = (
                        f"Resolved program '{target_program.code}' belongs to department '{dept.code}', "
                        f"which conflicts with CSV department '{csv_dept}'."
                    )
                    mapping.save()
                    return mapping

            existing_enrollment = getattr(student, "academic_profile", None)
            semester = (
                effective_ctx.get("semester")
                if effective_ctx and "semester" in effective_ctx and effective_ctx["semester"] is not None
                else (existing_enrollment.current_semester if existing_enrollment else 1)
            )
            section = (
                effective_ctx.get("section")
                if effective_ctx and "section" in effective_ctx and effective_ctx["section"] is not None
                else (existing_enrollment.section if existing_enrollment else "A")
            )
            academic_year = (
                effective_ctx.get("academic_year")
                if effective_ctx and "academic_year" in effective_ctx and effective_ctx["academic_year"] is not None
                else (existing_enrollment.academic_year if existing_enrollment else "2026-27")
            )
            batch_year = (
                effective_ctx.get("batch_year")
                if effective_ctx and "batch_year" in effective_ctx and effective_ctx["batch_year"] is not None
                else (existing_enrollment.batch_year if existing_enrollment else student.batch_year)
            )

            # Idempotently create or update StudentAcademicEnrollment
            enrollment, created = StudentAcademicEnrollment.objects.get_or_create(
                student=student,
                defaults={
                    "department": dept,
                    "program": target_program,
                    "current_semester": semester,
                    "section": section.strip().upper() if section else "A",
                    "academic_year": academic_year,
                    "batch_year": batch_year,
                    "roll_number": enrollment_id,
                    "is_active": True,
                },
            )

            # If enrollment already existed, do NOT replace its program (Requirement: assignment safety)

            mapping.status = MappingStatus.RESOLVED
            mapping.academic_enrollment = enrollment
            mapping.resolved_at = timezone.now()
            mapping.unresolved_entity_type = ""
            mapping.conflict_reason = ""
            mapping.resolution_source = resolution_source
            mapping.save()

            AuthAuditLog.log(
                event_type=AuthAuditEventType.ACADEMIC_MAPPING_RESOLVED,
                email=student.email,
                user=student,
                success=True,
                details={
                    "enrollment_id": enrollment_id,
                    "program": target_program.code,
                    "department": dept.code,
                    "resolution_source": resolution_source,
                    "actor": actor_email or "system",
                },
            )
            return mapping

        # Required academic entity is missing -> Store PENDING (Requirement 8 & 9)
        mapping.status = MappingStatus.PENDING
        mapping.unresolved_entity_type = "Program"
        mapping.conflict_reason = f"Academic master data for Program '{lookup_code}' does not exist yet."
        mapping.resolution_source = resolution_source
        mapping.save()

        AuthAuditLog.log(
            event_type=AuthAuditEventType.ACADEMIC_MAPPING_PENDING,
            email=student.email,
            user=student,
            success=True,
            details={
                "enrollment_id": enrollment_id,
                "missing_entity": "Program",
                "extracted_code": lookup_code,
                "actor": actor_email or "system",
            },
        )
        return mapping


def reconcile_pending_academic_mappings(
    program: Program | None = None,
    code: str | None = None,
    actor_email: str | None = None,
) -> dict:
    """
    Automatic reconciliation for pending academic mappings.
    Called when a Program or EnrollmentProgramMapping is created or updated.

    - Finds matching PENDING records
    - Validates academic relationships
    - Idempotently creates/links StudentAcademicEnrollment
    - Marks mappings RESOLVED
    - Safe from race conditions and duplicates using transaction.atomic() + select_for_update()

    Returns:
    {
        "total_attempted": int,
        "reconciled_count": int,
        "still_pending_count": int,
        "conflict_count": int,
        "reconciled_students": list[str],
    }
    """
    with transaction.atomic():
        qs = StudentAcademicMapping.objects.filter(status=MappingStatus.PENDING).select_for_update()

        if program:
            # University enrollment ID mappings match strictly against university_enrollment_program_code
            candidate_codes = []
            if program.university_enrollment_program_code:
                candidate_codes.append(program.university_enrollment_program_code)
            # Also check if any EnrollmentProgramMapping points to this program
            mapped_codes = list(
                EnrollmentProgramMapping.objects.filter(program=program, is_active=True).values_list("enrollment_code", flat=True)
            )
            candidate_codes.extend(mapped_codes)

            # For legacy non-10-digit mappings (where year_code is empty), match by program.code
            legacy_pks = list(StudentAcademicMapping.objects.filter(
                status=MappingStatus.PENDING,
                year_code="",
                program_code__iexact=program.code,
            ).values_list("pk", flat=True))

            qs = qs.filter(
                models.Q(program_code__in=list(set(candidate_codes))) |
                models.Q(pk__in=legacy_pks)
            )
        elif code:
            candidate_codes = [code.strip()]
            qs = qs.filter(program_code__iexact=code.strip())
        else:
            candidate_codes = []

        pending_mappings = list(qs.select_related("student"))

        # FIX 2: Identify students who have NO StudentAcademicMapping (e.g. legacy/unmapped students)
        # whose 10-digit enrollment ID matches candidate_codes
        from accounts.models import User, UserRole
        from .enrollment_parser import parse_university_enrollment_id

        unmapped_targets = []
        if candidate_codes:
            mapped_student_ids = StudentAcademicMapping.objects.values_list("student_id", flat=True)
            unmapped_students = list(
                User.objects.filter(
                    role=UserRole.STUDENT,
                    enrollment_id__isnull=False,
                )
                .exclude(id__in=mapped_student_ids)
                .select_for_update()
            )

            for u in unmapped_students:
                if not u.enrollment_id:
                    continue
                parsed_enr = parse_university_enrollment_id(u.enrollment_id)
                if parsed_enr.get("is_parsed") and parsed_enr.get("year_code"):
                    prog_cd = parsed_enr.get("program_code")
                    if prog_cd in candidate_codes:
                        unmapped_targets.append(u)

        total_attempted = len(pending_mappings) + len(unmapped_targets)
        reconciled_count = 0
        still_pending_count = 0
        conflict_count = 0
        reconciled_students = []

        for mapping in pending_mappings:
            student = mapping.student
            # Re-resolve using canonical resolution
            res = resolve_enrollment_academic_mapping(
                student=student,
                resolution_source="reconciliation",
                actor_email=actor_email or "system_reconciliation",
            )
            if res.status == MappingStatus.RESOLVED:
                reconciled_count += 1
                reconciled_students.append(student.email)
            elif res.status == MappingStatus.CONFLICT:
                conflict_count += 1
            else:
                still_pending_count += 1

        for student in unmapped_targets:
            existing_enrollment = getattr(student, "academic_profile", None)
            ctx = {}
            if existing_enrollment:
                ctx = {
                    "semester": existing_enrollment.current_semester,
                    "section": existing_enrollment.section,
                    "academic_year": existing_enrollment.academic_year,
                    "batch_year": existing_enrollment.batch_year,
                    "department_code": existing_enrollment.department.code if existing_enrollment.department else "",
                }
            elif student.batch_year:
                ctx = {"batch_year": student.batch_year}

            res = resolve_enrollment_academic_mapping(
                student=student,
                csv_context=ctx,
                resolution_source="reconciliation",
                actor_email=actor_email or "system_reconciliation",
            )
            if res.status == MappingStatus.RESOLVED:
                reconciled_count += 1
                reconciled_students.append(student.email)
            elif res.status == MappingStatus.CONFLICT:
                conflict_count += 1
            else:
                still_pending_count += 1

        if reconciled_count > 0:
            AuthAuditLog.log(
                event_type=AuthAuditEventType.ACADEMIC_RECONCILIATION,
                email=actor_email or "system",
                success=True,
                details={
                    "reconciled_count": reconciled_count,
                    "target_program": program.code if program else (code or "all"),
                    "reconciled_students": reconciled_students[:50],
                },
            )

        logger.info(
            "Academic reconciliation completed: %d reconciled, %d conflicts, %d still pending (target=%s)",
            reconciled_count,
            conflict_count,
            still_pending_count,
            program.code if program else (code or "all"),
        )

        return {
            "total_attempted": total_attempted,
            "reconciled_count": reconciled_count,
            "still_pending_count": still_pending_count,
            "conflict_count": conflict_count,
            "reconciled_students": reconciled_students,
        }
