"""
Academic authorization and workflow service functions.

Enforces server-authoritative invariants:
- INV-ACADEMIC-01: A faculty may only manage subjects explicitly assigned to them.
- INV-ACADEMIC-02: A student may only access exams assigned to their actual academic scope.
- INV-ACADEMIC-03: Client-supplied branch/department values cannot override server-side academic identity.
- INV-ACADEMIC-04: A question paper belongs to an explicit subject/academic scope.
- INV-ACADEMIC-05: A finalized exam references a specific approved question-paper version.
- INV-ACADEMIC-06: A locked paper cannot be silently changed.
- INV-ACADEMIC-07: Student submissions can only belong to their authorized exam session.
- INV-ACADEMIC-08: Historical exam results retain the exact paper/version used.
"""

import logging
from django.db import models, transaction
from django.utils import timezone
from django.core.exceptions import PermissionDenied, ValidationError

from accounts.models import UserRole
from academic.models import (
    Department,
    Program,
    Subject,
    FacultySubjectAssignment,
    StudentAcademicEnrollment,
)

logger = logging.getLogger(__name__)


# ─── Student Academic Scope & Eligibility ──────────────────────────────────────

def is_student_eligible_for_exam(student, exam) -> bool:
    """
    Check if a student is academically eligible to take an exam.
    Server-authoritative check based on authenticated student's academic profile.
    Client-supplied parameters (branch, department) are completely ignored.
    """
    if not student or not student.is_authenticated:
        return False
    if student.role != UserRole.STUDENT:
        return False

    # Check for server-side student academic profile
    profile = getattr(student, "academic_profile", None)
    if profile is None:
        try:
            profile = StudentAcademicEnrollment.objects.select_related("department", "program").get(
                student=student,
                is_active=True,
            )
        except StudentAcademicEnrollment.DoesNotExist:
            profile = None

    has_assignments = exam.academic_assignments.exists()
    # Check if the exam is an academic exam (has assignments, or belongs to a paper/subject)
    is_academic_exam = has_assignments or (exam.question_paper_id is not None) or (exam.subject_id is not None)
    if is_academic_exam:
        if not has_assignments or profile is None:
            # Academic exam without cohort assignments or student without profile cannot be accessed
            return False

        # Check if student's profile matches ANY of the academic assignments for this exam
        matching = exam.academic_assignments.filter(department=profile.department)
        for assignment in matching:
            # If assignment specifies a program, student must match
            if assignment.program_id and assignment.program_id != profile.program_id:
                continue
            # If assignment specifies a semester, student must match
            if assignment.semester is not None and assignment.semester != profile.current_semester:
                continue
            # If assignment specifies a section, student must match
            if assignment.section and assignment.section.strip() and assignment.section.strip().upper() != profile.section.strip().upper():
                continue
            # All conditions for this assignment met!
            return True

        # None of the assignments matched the student's cohort
        return False

    # Strictly genuinely legacy exams (no paper, no subject, no academic assignments)
    from exams.models import ExamEnrollment
    return ExamEnrollment.objects.filter(exam=exam, student=student).exists()


def get_eligible_exams_for_student(student):
    """
    Return queryset of published, active exams eligible for the given student.
    Derives scope strictly from server-side StudentAcademicEnrollment.
    """
    from exams.models import Exam, ExamAssignment, ExamEnrollment

    if not student or not student.is_authenticated or student.role != UserRole.STUDENT:
        return Exam.objects.none()

    profile = getattr(student, "academic_profile", None)
    if profile is None:
        try:
            profile = StudentAcademicEnrollment.objects.select_related("department", "program").get(
                student=student,
                is_active=True,
            )
        except StudentAcademicEnrollment.DoesNotExist:
            profile = None

    base_qs = Exam.objects.filter(is_published=True, is_archived=False)

    if profile is None:
        # Legacy fallback: only GENUINELY legacy exams where student has an explicit ExamEnrollment
        return base_qs.filter(
            question_paper__isnull=True,
            subject__isnull=True,
            academic_assignments__isnull=True,
            enrollments__student=student,
        ).distinct().order_by("scheduled_start")

    # Match assigned cohorts
    # 1. Exams with academic assignments matching student's department/program/sem/sec
    matched_exam_ids = ExamAssignment.objects.filter(
        department=profile.department,
    ).filter(
        models.Q(program__isnull=True) | models.Q(program=profile.program),
        models.Q(semester__isnull=True) | models.Q(semester=profile.current_semester),
        models.Q(section="") | models.Q(section__iexact=profile.section),
    ).values_list("exam_id", flat=True)

    # 2. Or genuinely legacy exams with direct enrollment
    direct_legacy_ids = ExamEnrollment.objects.filter(
        student=student,
        exam__question_paper__isnull=True,
        exam__subject__isnull=True,
        exam__academic_assignments__isnull=True,
    ).values_list("exam_id", flat=True)

    combined_ids = set(matched_exam_ids).union(set(direct_legacy_ids))
    return base_qs.filter(id__in=combined_ids).distinct().order_by("scheduled_start")


# ─── Faculty Academic Scope & Paper Workflow ──────────────────────────────────

def can_faculty_manage_subject(user, subject) -> bool:
    """
    Check if a faculty member is assigned to manage a specific subject.
    Chief Admin (role=admin) can manage ALL subjects.
    Faculty (role=faculty) can only manage subjects explicitly assigned to them.
    """
    if not user or not user.is_authenticated:
        return False
    if user.role == UserRole.ADMIN:
        return True
    if user.role != UserRole.FACULTY:
        return False

    return FacultySubjectAssignment.objects.filter(
        faculty=user,
        subject=subject,
        is_active=True,
    ).exists()


def can_faculty_manage_paper(user, paper, action="view") -> bool:
    """
    Check if user is authorized to perform action ('view', 'edit', 'delete', 'submit', 'approve', 'version')
    on a QuestionPaper.
    """
    if not user or not user.is_authenticated:
        return False

    # Chief Admin has global authority to view papers and approve/reject
    if user.role == UserRole.ADMIN:
        if action in ("edit", "delete"):
            # Even Chief Admin cannot directly edit or delete an approved or locked paper
            return paper.is_editable
        return True

    # Only faculty can author/edit papers
    if user.role != UserRole.FACULTY:
        return False

    # Faculty must be assigned to the paper's subject
    if not can_faculty_manage_subject(user, paper.subject):
        return False

    from exams.models import PaperStatus

    is_author = (paper.created_by_id == user.id)

    if action == "view":
        # Author can view paper in all lifecycle statuses.
        # Other faculty assigned to the same subject can ONLY view finalized approved or locked papers.
        if is_author:
            return True
        return paper.status in (PaperStatus.APPROVED, PaperStatus.LOCKED)

    if action in ("edit", "delete"):
        # Faculty can only edit or delete in DRAFT or REJECTED status
        if not paper.is_editable:
            return False
        # Must be canonical author and actively assigned faculty (cannot edit another faculty's paper)
        return is_author

    if action == "submit":
        # Can only submit from DRAFT or REJECTED
        if not paper.is_editable:
            return False
        return is_author

    if action == "version":
        # Only canonical author (or Chief Admin handled above) can create a new version
        return is_author

    if action == "approve":
        # Independent authority rule: faculty CANNOT approve their own paper
        return False

    if action == "review":
        # Faculty can review approved or locked paper for assigned subjects,
        # but author cannot review their own paper.
        if is_author:
            return False
        return paper.status in (PaperStatus.APPROVED, PaperStatus.LOCKED)

    if action == "view_feedback":
        # Paper author can view feedback received on their own paper.
        return is_author

    return False


@transaction.atomic
def submit_paper_for_review(paper, user):
    """
    Transitions QuestionPaper from DRAFT / REJECTED -> SUBMITTED.
    Faculty cannot modify paper once submitted.
    """
    from exams.models import PaperStatus
    if not can_faculty_manage_paper(user, paper, action="submit"):
        raise PermissionDenied("You are not authorized to submit this question paper for review.")

    if paper.status not in (PaperStatus.DRAFT, PaperStatus.REJECTED):
        raise ValidationError(f"Cannot submit paper with status '{paper.status}'.")

    paper.status = PaperStatus.SUBMITTED
    paper.save(update_fields=["status", "updated_at"])
    logger.info("Paper %s (id=%d) submitted for review by %s", paper.title, paper.pk, user.email)
    return paper


@transaction.atomic
def approve_paper(paper, admin_user, notes=""):
    """
    Chief Admin approves QuestionPaper.
    Transitions to APPROVED and freezes a QuestionPaperVersion snapshot.
    """
    from exams.models import PaperStatus
    if admin_user.role != UserRole.ADMIN:
        raise PermissionDenied("Only Chief Admin can approve question papers.")

    if paper.status not in (PaperStatus.SUBMITTED, PaperStatus.UNDER_REVIEW, PaperStatus.DRAFT):
        raise ValidationError(f"Paper in status '{paper.status}' cannot be approved.")

    paper.status = PaperStatus.APPROVED
    paper.approved_by = admin_user
    paper.approved_at = timezone.now()
    if notes:
        paper.review_notes = notes
    paper.save(update_fields=["status", "approved_by", "approved_at", "review_notes", "updated_at"])

    # Create immutable version snapshot
    version_snapshot = paper.create_version_snapshot(admin_user)
    logger.info("Paper %s (id=%d, v%d) approved by %s", paper.title, paper.pk, paper.version, admin_user.email)
    return paper, version_snapshot


@transaction.atomic
def reject_paper(paper, admin_user, notes):
    """
    Chief Admin rejects QuestionPaper with feedback notes.
    Transitions to REJECTED so faculty can revise.
    """
    from exams.models import PaperStatus
    if admin_user.role != UserRole.ADMIN:
        raise PermissionDenied("Only Chief Admin can reject question papers.")

    if paper.status not in (PaperStatus.SUBMITTED, PaperStatus.UNDER_REVIEW):
        raise ValidationError(f"Paper in status '{paper.status}' cannot be rejected.")

    paper.status = PaperStatus.REJECTED
    paper.review_notes = notes
    paper.save(update_fields=["status", "review_notes", "updated_at"])
    logger.info("Paper %s (id=%d) rejected by %s: %s", paper.title, paper.pk, admin_user.email, notes)
    return paper


@transaction.atomic
def create_paper_new_version(paper, user):
    """
    Creates a new draft version for a paper that is approved or locked.
    Only the canonical author or Chief Admin can create a new version.
    Clones questions and test cases into the new version.
    """
    from exams.models import PaperStatus, Question, TestCase

    if not can_faculty_manage_paper(user, paper, action="version"):
        raise PermissionDenied("Only the original paper author or Chief Admin can create a new version of this paper.")

    if paper.status not in (PaperStatus.APPROVED, PaperStatus.LOCKED):
        raise ValidationError(
            f"Cannot create new version: paper is in '{paper.status}' status. "
            f"Only approved or locked papers can be branched into new versions."
        )

    new_version_num = paper.version + 1
    new_paper = paper.__class__.objects.create(
        title=paper.title,
        subject=paper.subject,
        department=paper.department,
        program=paper.program,
        semester=paper.semester,
        created_by=paper.created_by,
        status=PaperStatus.DRAFT,
        version=new_version_num,
        total_marks=paper.total_marks,
    )

    for q in paper.questions.all().order_by("order"):
        new_q = Question.objects.create(
            paper=new_paper,
            order=q.order,
            title=q.title,
            statement=q.statement,
            input_format=q.input_format,
            output_format=q.output_format,
            constraints=q.constraints,
            notes=q.notes,
            sample_input=q.sample_input,
            sample_output=q.sample_output,
            sample_explanation=q.sample_explanation,
            time_limit_ms=q.time_limit_ms,
            memory_limit_mb=q.memory_limit_mb,
            marks=q.marks,
            allowed_languages=q.allowed_languages,
        )
        for tc in q.test_cases.all().order_by("order"):
            TestCase.objects.create(
                question=new_q,
                input_data=tc.input_data,
                expected_output=tc.expected_output,
                is_hidden=tc.is_hidden,
                time_limit_ms=tc.time_limit_ms,
                memory_limit_mb=tc.memory_limit_mb,
                order=tc.order,
                explanation=tc.explanation,
            )

    logger.info("Created new version %d for paper %d as paper %d", new_version_num, paper.pk, new_paper.pk)
    return new_paper
