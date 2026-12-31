"""
Authorization helpers for grading endpoints.

A faculty member is authorized to access the results for a specific exam
if and only if ALL of the following hold:

1. The faculty has an active FacultySubjectAssignment for the exam's subject.
2. The exam has an ExamAssignment that overlaps with the faculty's dept/program.
3. The student belongs to a StudentAcademicEnrollment that is covered by the
   ExamAssignment (dept / program / semester / section match).

Chief Admin (role=admin) bypasses all these checks.

The student's academic identity is NEVER sourced from the client — only from
the server-authoritative StudentAcademicEnrollment table.
"""

import logging
from typing import Optional

from django.db.models import Q

from accounts.models import User, UserRole
from academic.models import FacultySubjectAssignment, StudentAcademicEnrollment
from exams.models import Exam, ExamAssignment, ExamEnrollment

logger = logging.getLogger(__name__)


def is_admin(user: User) -> bool:
    return user.is_authenticated and user.role == UserRole.ADMIN


def can_faculty_access_exam(faculty: User, exam: Exam) -> bool:
    """
    Returns True if the given faculty member is authorised to access grading
    data for the given exam.

    Chief Admin always returns True.
    Faculty access requires:
      - exam has a subject
      - faculty has an active FacultySubjectAssignment for that subject
      - the faculty's assignment dept/program/semester/section overlaps with the exam's ExamAssignment
    """
    if is_admin(faculty):
        return True

    if faculty.role != UserRole.FACULTY:
        return False

    if not exam.subject_id:
        # Exam has no subject — only admin can grade
        return False

    # Check 1: Faculty has active assignment for this subject
    subject_assignments = FacultySubjectAssignment.objects.filter(
        faculty=faculty,
        subject_id=exam.subject_id,
        is_active=True,
    )
    if not subject_assignments.exists():
        return False

    # Check 2: The exam has academic assignments
    exam_assignments = ExamAssignment.objects.filter(exam=exam)
    if not exam_assignments.exists():
        # Exam has no academic assignment — only admin can grade
        return False

    # Determine if this exam/subject is section-partitioned
    is_partitioned = (
        ExamAssignment.objects.filter(exam=exam).exclude(section="").exists()
        or FacultySubjectAssignment.objects.filter(subject_id=exam.subject_id, is_active=True).exclude(section="").exists()
    )

    for fa in subject_assignments:
        fa_sec = (fa.section or "").strip()
        for ea in exam_assignments:
            if ea.department_id != fa.department_id:
                continue
            if ea.program_id and fa.program_id and ea.program_id != fa.program_id:
                continue
            if ea.semester and fa.semester and ea.semester != fa.semester:
                continue

            ea_sec = (ea.section or "").strip()
            if fa_sec:
                # Faculty has a specific section assignment (e.g. 'A')
                if ea_sec:
                    if fa_sec.upper() == ea_sec.upper():
                        return True
                else:
                    # ExamAssignment covers all sections or unsectioned
                    return True
            else:
                # Faculty assignment has blank section
                if is_partitioned:
                    # When partitioned, blank section assignment only overlaps with blank ExamAssignment
                    if not ea_sec:
                        return True
                else:
                    # Legacy unpartitioned course
                    return True

    return False


def get_accessible_enrollments(faculty: User, exam: Exam):
    """
    Returns a queryset of ExamEnrollments that the given faculty is
    authorized to grade/view for the given exam.

    Chief Admin gets all enrollments.
    Faculty gets only enrollments whose authoritative StudentAcademicEnrollment
    matches their active FacultySubjectAssignment (section, dept, prog, sem).
    Paper authorship alone NEVER grants evaluation access.
    """
    base_qs = ExamEnrollment.objects.filter(exam=exam).select_related(
        "student", "student__academic_profile"
    )

    if is_admin(faculty):
        return base_qs

    if not can_faculty_access_exam(faculty, exam):
        return ExamEnrollment.objects.none()

    active_assignments = FacultySubjectAssignment.objects.filter(
        faculty=faculty,
        subject_id=exam.subject_id,
        is_active=True,
    )
    if not active_assignments.exists():
        return ExamEnrollment.objects.none()

    exam_assignments = ExamAssignment.objects.filter(exam=exam)
    if not exam_assignments.exists():
        return ExamEnrollment.objects.none()

    # Determine if this subject or exam has section divisions
    is_partitioned = (
        ExamAssignment.objects.filter(exam=exam).exclude(section="").exists()
        or FacultySubjectAssignment.objects.filter(subject_id=exam.subject_id, is_active=True).exclude(section="").exists()
    )

    faculty_q = Q()
    for fa in active_assignments:
        fa_q = Q(student__academic_profile__department_id=fa.department_id)
        if fa.program_id:
            fa_q &= Q(student__academic_profile__program_id=fa.program_id)
        if fa.semester:
            fa_q &= Q(student__academic_profile__current_semester=fa.semester)
        if fa.academic_year and fa.academic_year.strip():
            fa_q &= Q(student__academic_profile__academic_year__iexact=fa.academic_year.strip())

        fa_sec = (fa.section or "").strip()
        if fa_sec:
            fa_q &= Q(student__academic_profile__section__iexact=fa_sec)
        else:
            if is_partitioned:
                # Security rule: legacy/blank assignment must NEVER act as a wildcard
                # across sectioned exams. It can only match unsectioned students.
                fa_q &= (
                    Q(student__academic_profile__section="")
                    | Q(student__academic_profile__section__isnull=True)
                )
            else:
                # Legacy unpartitioned course: allow matching the unsectioned cohort
                pass

        faculty_q |= fa_q

    exam_q = Q()
    for ea in exam_assignments:
        ea_q = Q(student__academic_profile__department_id=ea.department_id)
        if ea.program_id:
            ea_q &= Q(student__academic_profile__program_id=ea.program_id)
        if ea.semester:
            ea_q &= Q(student__academic_profile__current_semester=ea.semester)
        if ea.academic_year and ea.academic_year.strip():
            ea_q &= Q(student__academic_profile__academic_year__iexact=ea.academic_year.strip())

        ea_sec = (ea.section or "").strip()
        if ea_sec:
            ea_q &= Q(student__academic_profile__section__iexact=ea_sec)

        exam_q |= ea_q

    return (
        base_qs.filter(student__academic_profile__is_active=True)
        .filter(faculty_q)
        .filter(exam_q)
        .distinct()
    )


def can_faculty_access_student_result(faculty: User, enrollment: ExamEnrollment) -> bool:
    """
    Returns True if the faculty can access/grade a specific student's result.

    Chief Admin always returns True.
    Faculty access requires:
      - Faculty can access the exam
      - The student's enrollment is in the faculty's section-authorized enrollments
    """
    if is_admin(faculty):
        return True

    if faculty.role != UserRole.FACULTY:
        return False

    return get_accessible_enrollments(faculty, enrollment.exam).filter(pk=enrollment.pk).exists()


def check_result_locked(exam: Exam, requesting_user: User) -> Optional[str]:
    """
    Returns an error string if the exam result is locked and the user cannot
    perform override actions; returns None if the action is allowed.
    """
    try:
        lock = exam.result_lock
        if lock.is_locked and not is_admin(requesting_user):
            return (
                "Results for this exam have been locked. "
                "Only a Chief Administrator can modify grades at this stage."
            )
    except Exception:
        pass  # No lock record means results are not locked
    return None
