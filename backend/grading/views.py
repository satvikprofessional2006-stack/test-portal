"""
Grading API views.

All authorization is server-side — never trust client-supplied IDs, scores,
faculty IDs, or cohort IDs.

URL structure (prefix: /api/v1/grading/):
  GET   exams/                           — Faculty: list accessible exams
  GET   exams/<exam_id>/results/         — Faculty: list student results for exam
  GET   exams/<exam_id>/results/<enrollment_id>/  — Faculty: student detail (q-by-q)
  POST  submissions/<submission_id>/grade/        — Faculty: manually grade
  POST  submissions/<submission_id>/adjust/       — Faculty: adjust auto score
  GET   submissions/<submission_id>/audit/        — Faculty/Admin: audit history
  POST  exams/<exam_id>/lock/            — Admin only: lock results
  POST  exams/<exam_id>/unlock/          — Admin only: unlock results
  POST  exams/<exam_id>/publish/         — Admin only: publish results
  POST  submissions/<submission_id>/override-grade/ — Admin only: override locked result
"""

import logging
from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsFacultyOrAdmin, IsAdmin, IsStudent
from exams.models import Exam, ExamEnrollment, Question, QuestionType
from submissions.models import Submission, SubmissionVerdict

from .authorization import (
    is_admin,
    can_faculty_access_exam,
    can_faculty_access_student_result,
    get_accessible_enrollments,
    check_result_locked,
)
from .models import (
    ManualEvaluation,
    GradingAuditLog,
    GradingActionType,
    ExamResultLock,
)
from .serializers import (
    ManualEvaluationSerializer,
    ManualGradeInputSerializer,
    ScoreAdjustmentInputSerializer,
    GradingAuditLogSerializer,
    ExamResultLockSerializer,
    FacultyExamResultSerializer,
    SubmissionReviewSerializer,
)

logger = logging.getLogger(__name__)


# ─── Helper utilities ──────────────────────────────────────────────────────────

def _get_or_create_manual_evaluation(submission: Submission) -> ManualEvaluation:
    """
    Ensure a ManualEvaluation row exists for a Submission safely under concurrency.
    If the submission already has a score (auto-eval), preserve it as
    original_auto_score.
    """
    is_subjective = (
        (submission.question and getattr(submission.question, "question_type", None) in ("long_answer", "subjective", "short_answer"))
        or submission.verdict == SubmissionVerdict.MANUAL_REVIEW
        or submission.status == "PENDING_REVIEW"
    )
    auto_score = None if is_subjective else submission.score
    max_score = submission.max_score or submission.question.marks

    me, created = ManualEvaluation.objects.get_or_create(
        submission=submission,
        defaults={
            "original_auto_score": auto_score,
            "final_score": auto_score,  # Starts equal to auto; updated on grading
            "max_score": Decimal(str(max_score)),
        },
    )
    # If it was previously created without original_auto_score and auto_score is now available:
    if not created and me.original_auto_score is None and auto_score is not None and not is_subjective:
        me.original_auto_score = auto_score
        if me.final_score is None:
            me.final_score = auto_score
        me.save(update_fields=["original_auto_score", "final_score"])
    return me


def _build_submission_review(question: Question, session) -> dict:
    """Build the per-question review payload for faculty."""
    sub = (
        Submission.objects
        .filter(session=session, question=question)
        .order_by("-submitted_at")
        .first()
    )

    requires_manual_review = False
    auto_score = None
    verdict = None
    answer_payload = None
    submission_id = None
    me = None

    if sub:
        submission_id = sub.pk
        auto_score = float(sub.score) if sub.score is not None else None
        verdict = sub.verdict
        answer_payload = sub.answer_payload

        requires_manual_review = (
            sub.verdict == SubmissionVerdict.MANUAL_REVIEW
            or sub.status == "PENDING_REVIEW"
            or question.question_type in ("long_answer", "subjective", "short_answer")
        )

        try:
            me = sub.manual_evaluation
        except ManualEvaluation.DoesNotExist:
            me = None

    is_sub_subjective = (
        question.question_type in ("long_answer", "subjective", "short_answer")
        or verdict == SubmissionVerdict.MANUAL_REVIEW
        or (me and me.original_auto_score is None and me.manual_score is not None)
    )
    orig_auto = (
        float(me.original_auto_score) if (me and me.original_auto_score is not None)
        else (None if is_sub_subjective else auto_score)
    )

    manual_val = (
        float(me.manual_score) if (me and me.manual_score is not None)
        else (float(auto_score) if (is_sub_subjective and auto_score is not None and question.question_type == "short_answer") else None)
    )

    final_val = (
        float(me.final_score) if (me and me.final_score is not None)
        else (manual_val if manual_val is not None else auto_score)
    )

    is_graded = me.is_manually_graded if me else (is_sub_subjective and manual_val is not None and question.question_type == "short_answer")

    return {
        "question_id": question.pk,
        "question_order": question.order,
        "question_title": question.title,
        "question_type": question.question_type,
        "marks": float(question.marks),
        "negative_marks": float(question.negative_marks),
        # Submission
        "submission_id": submission_id,
        "answer_payload": answer_payload,
        "verdict": verdict,
        "auto_score": auto_score,
        # ManualEvaluation
        "manual_evaluation_id": me.pk if me else None,
        "original_auto_score": orig_auto,
        "manual_score": manual_val,
        "adjustment_delta": float(me.adjustment_delta) if me and me.adjustment_delta is not None else None,
        "final_score": final_val,
        "is_manually_graded": is_graded,
        "faculty_notes": me.faculty_notes if me else "",
        "reviewed_by_name": me.reviewed_by.full_name if (me and me.reviewed_by) else None,
        "reviewed_at": me.reviewed_at.isoformat() if (me and me.reviewed_at) else None,
        "requires_manual_review": requires_manual_review,
    }


# ─── Views ────────────────────────────────────────────────────────────────────

class FacultyExamListView(APIView):
    """
    GET /api/v1/grading/exams/
    Returns exams the authenticated faculty member is authorized to grade.
    Admin sees all exams.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request):
        user = request.user
        all_exams = Exam.objects.select_related("subject").order_by("-scheduled_start")

        accessible = []
        for exam in all_exams:
            if can_faculty_access_exam(user, exam):
                if is_admin(user):
                    total_enrollments = exam.enrollments.count()
                    completed_sessions = exam.enrollments.filter(
                        status=ExamEnrollment.Status.COMPLETED
                    ).count()
                    pending_review_count = Submission.objects.filter(
                        session__enrollment__exam=exam,
                        verdict=SubmissionVerdict.MANUAL_REVIEW,
                    ).count()
                else:
                    accessible_enrollments = get_accessible_enrollments(user, exam)
                    total_enrollments = accessible_enrollments.count()
                    completed_sessions = accessible_enrollments.filter(
                        status=ExamEnrollment.Status.COMPLETED
                    ).count()
                    pending_review_count = Submission.objects.filter(
                        session__enrollment__in=accessible_enrollments,
                        verdict=SubmissionVerdict.MANUAL_REVIEW,
                    ).count()

                # Check lock status
                lock_status = "open"
                try:
                    lock = exam.result_lock
                    if lock.is_published:
                        lock_status = "published"
                    elif lock.is_locked:
                        lock_status = "locked"
                except ExamResultLock.DoesNotExist:
                    pass

                accessible.append({
                    "id": exam.pk,
                    "title": exam.title,
                    "subject": exam.subject.name if exam.subject else None,
                    "subject_code": exam.subject.code if exam.subject else None,
                    "scheduled_start": exam.scheduled_start,
                    "scheduled_end": exam.scheduled_end,
                    "is_published": exam.is_published,
                    "total_enrollments": total_enrollments,
                    "completed_sessions": completed_sessions,
                    "pending_manual_review_count": pending_review_count,
                    "result_lock_status": lock_status,
                })

        return Response({"success": True, "data": accessible})


class FacultyExamResultListView(APIView):
    """
    GET /api/v1/grading/exams/<exam_id>/results/
    Returns the list of student results the faculty can access for this exam.
    Strictly scoped to the faculty member's authorized sections.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, exam_id):
        exam = get_object_or_404(Exam, pk=exam_id)

        if not can_faculty_access_exam(request.user, exam):
            return Response(
                {"success": False, "errors": {"detail": "You do not have access to results for this exam."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        enrollments = get_accessible_enrollments(request.user, exam)
        questions = list(exam.questions.order_by("order"))
        exam_max_score = sum(float(q.marks) for q in questions)

        results = []
        for enrollment in enrollments:
            # Check for pending manual reviews
            has_pending = Submission.objects.filter(
                session__enrollment=enrollment,
                verdict=SubmissionVerdict.MANUAL_REVIEW,
            ).exists()

            # Also pending if no ManualEvaluation exists for MANUAL_REVIEW subs
            ungraded_manual = (
                Submission.objects.filter(
                    session__enrollment=enrollment,
                    verdict=SubmissionVerdict.MANUAL_REVIEW,
                )
                .exclude(manual_evaluation__is_manually_graded=True)
                .exists()
            )

            student = enrollment.student
            academic = getattr(student, "academic_profile", None)
            try:
                roll = academic.roll_number if academic else (student.roll_number or "")
            except Exception:
                roll = student.roll_number or ""

            results.append({
                "enrollment_id": enrollment.pk,
                "student_id": student.pk,
                "student_name": student.full_name,
                "student_email": student.email,
                "section": academic.section if academic else "",
                "roll_number": roll,
                "status": enrollment.status,
                "final_score": float(enrollment.final_score) if enrollment.final_score is not None else None,
                "max_score": exam_max_score,
                "has_pending_manual_review": ungraded_manual,
                "completed_at": enrollment.completed_at,
            })

        return Response({"success": True, "data": results})


class FacultyExamSubmissionListView(APIView):
    """
    GET /api/v1/grading/exams/<exam_id>/submissions/
    Returns submissions for the exam strictly filtered by the faculty member's
    authorized sections. Paper authorship does NOT grant cross-section access.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, exam_id):
        exam = get_object_or_404(Exam, pk=exam_id)

        if not can_faculty_access_exam(request.user, exam):
            return Response(
                {"success": False, "errors": {"detail": "You do not have access to submissions for this exam."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        accessible_enrollments = get_accessible_enrollments(request.user, exam)
        qs = Submission.objects.filter(
            session__enrollment__in=accessible_enrollments
        ).select_related(
            "session__enrollment__student",
            "session__enrollment__student__academic_profile",
            "question",
        ).order_by("-submitted_at")

        student_id = request.query_params.get("student_id")
        if student_id:
            qs = qs.filter(session__enrollment__student_id=student_id)

        verdict = request.query_params.get("verdict")
        if verdict:
            qs = qs.filter(verdict=verdict)

        question_id = request.query_params.get("question_id")
        if question_id:
            qs = qs.filter(question_id=question_id)

        section = request.query_params.get("section")
        if section:
            # Query parameter filter operates strictly WITHIN authorized enrollments
            qs = qs.filter(session__enrollment__student__academic_profile__section__iexact=section.strip())

        data = []
        for sub in qs:
            student = sub.session.enrollment.student
            academic = getattr(student, "academic_profile", None)
            data.append({
                "id": sub.pk,
                "submission_id": sub.pk,
                "enrollment_id": sub.session.enrollment_id,
                "session_id": sub.session_id,
                "student_id": student.pk,
                "student_name": student.full_name,
                "student_email": student.email,
                "section": academic.section if academic else "",
                "roll_number": academic.roll_number if academic else (student.roll_number or ""),
                "question_id": sub.question_id,
                "question_order": sub.question.order,
                "question_title": sub.question.title,
                "question_type": sub.question.question_type,
                "verdict": sub.verdict,
                "status": sub.status,
                "score": float(sub.score) if sub.score is not None else None,
                "max_score": float(sub.max_score) if sub.max_score is not None else float(sub.question.marks),
                "is_correct": sub.is_correct,
                "feedback": sub.feedback,
                "submitted_at": sub.submitted_at,
                "answer_payload": sub.answer_payload,
                "language": sub.language,
                "code": sub.code,
            })

        return Response({"success": True, "data": data})


class FacultyStudentResultDetailView(APIView):
    """
    GET /api/v1/grading/exams/<exam_id>/results/<enrollment_id>/
    Returns the question-by-question review for a specific student.
    Faculty sees the student's answers (for grading context) but not the
    answer key (correct answers) — answer payload is the student's submission.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, exam_id, enrollment_id):
        exam = get_object_or_404(Exam, pk=exam_id)
        enrollment = get_object_or_404(ExamEnrollment, pk=enrollment_id, exam=exam)

        if not can_faculty_access_student_result(request.user, enrollment):
            return Response(
                {"success": False, "errors": {"detail": "You do not have access to this student's result."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Fetch the most recent exam session for this enrollment
        session = enrollment.sessions.order_by("-id").first()
        questions = list(exam.questions.order_by("order"))

        question_reviews = []
        total_final_score = Decimal("0.00")
        exam_max_score = Decimal("0.00")

        for q in questions:
            exam_max_score += Decimal(str(q.marks))
            review = _build_submission_review(q, session)
            question_reviews.append(review)

            fs = review.get("final_score")
            if fs is not None:
                total_final_score += Decimal(str(fs))

        student = enrollment.student
        try:
            roll = student.academic_profile.roll_number
        except Exception:
            roll = student.roll_number or ""

        result_lock_status = "open"
        try:
            lock = exam.result_lock
            if lock.is_published:
                result_lock_status = "published"
            elif lock.is_locked:
                result_lock_status = "locked"
        except ExamResultLock.DoesNotExist:
            pass

        return Response({
            "success": True,
            "data": {
                "enrollment_id": enrollment.pk,
                "student_id": student.pk,
                "student_name": student.full_name,
                "student_email": student.email,
                "roll_number": roll,
                "enrollment_status": enrollment.status,
                "final_score": float(enrollment.final_score) if enrollment.final_score is not None else None,
                "max_score": float(exam_max_score),
                "computed_total_final": float(total_final_score),
                "result_lock_status": result_lock_status,
                "can_modify": result_lock_status == "open" or is_admin(request.user),
                "questions": question_reviews,
            },
        })


class ManualGradeView(APIView):
    """
    POST /api/v1/grading/submissions/<submission_id>/grade/
    Faculty manually grades a MANUAL_REVIEW (long-answer) submission.

    Body: { manual_score, reason, faculty_notes? }
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def post(self, request, submission_id):
        with transaction.atomic():
            submission = get_object_or_404(
                Submission.objects.select_for_update(of=("self",)).select_related(
                    "session__enrollment__exam",
                    "session__enrollment__student",
                    "question",
                ),
                pk=submission_id,
            )

            enrollment = submission.session.enrollment
            exam = enrollment.exam

            # Authorization: faculty must have access to this student's result
            if not can_faculty_access_student_result(request.user, enrollment):
                return Response(
                    {"success": False, "errors": {"detail": "You are not authorized to grade this submission."}},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Result lock check (admin can bypass)
            lock_error = check_result_locked(exam, request.user)
            if lock_error:
                return Response(
                    {"success": False, "errors": {"detail": lock_error}},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # Allow manual grading for subjective / long answer / short answer questions or submissions requiring manual review
            is_subjective = (
                submission.question
                and getattr(submission.question, "question_type", None) in ("long_answer", "subjective", "short_answer")
            )
            can_manual_grade = (
                is_subjective
                or submission.verdict == SubmissionVerdict.MANUAL_REVIEW
                or submission.status == "PENDING_REVIEW"
                or (hasattr(submission, "manual_evaluation") and submission.manual_evaluation.is_manually_graded)
            )
            if not can_manual_grade:
                return Response(
                    {
                        "success": False,
                        "errors": {
                            "detail": (
                                "This submission does not require manual grading. "
                                "Use the score adjustment endpoint for auto-evaluated questions."
                            )
                        },
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            ser = ManualGradeInputSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            data = ser.validated_data

            manual_score = Decimal(str(data["manual_score"]))
            max_score = Decimal(str(submission.question.marks))

            # Validate score boundaries
            if manual_score > max_score:
                return Response(
                    {
                        "success": False,
                        "errors": {
                            "manual_score": f"Score {manual_score} exceeds maximum marks {max_score}."
                        },
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            me = _get_or_create_manual_evaluation(submission)
            me.manual_score = manual_score
            me.adjustment_delta = None  # Not applicable for manual grade
            me.faculty_notes = data.get("faculty_notes", "")

            action_type = (
                GradingActionType.OVERRIDE_LOCKED
                if (is_admin(request.user) and check_result_locked(exam, request.user) is not None)
                else GradingActionType.MANUAL_GRADE
            )

            me.save_and_recalculate(
                reason=data["reason"],
                performed_by=request.user,
                action_type=action_type,
            )

            # Update submission verdict to EVALUATED since it's been graded
            Submission.objects.filter(pk=submission_id).update(
                verdict=SubmissionVerdict.CORRECT
                if manual_score > Decimal("0")
                else SubmissionVerdict.WRONG_ANSWER,
                score=manual_score,
                status="EVALUATED",
            )

        me.refresh_from_db()
        return Response({
            "success": True,
            "data": ManualEvaluationSerializer(me).data,
        }, status=status.HTTP_200_OK)


class ScoreAdjustmentView(APIView):
    """
    POST /api/v1/grading/submissions/<submission_id>/adjust/
    Faculty applies a signed adjustment (+/-) to an auto-evaluated score.

    Body: { adjustment_delta, reason, faculty_notes? }
    Original score is preserved. final_score = original + delta.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def post(self, request, submission_id):
        with transaction.atomic():
            submission = get_object_or_404(
                Submission.objects.select_for_update(of=("self",)).select_related(
                    "session__enrollment__exam",
                    "session__enrollment__student",
                    "question",
                ),
                pk=submission_id,
            )

            enrollment = submission.session.enrollment
            exam = enrollment.exam

            if not can_faculty_access_student_result(request.user, enrollment):
                return Response(
                    {"success": False, "errors": {"detail": "You are not authorized to adjust this submission."}},
                    status=status.HTTP_403_FORBIDDEN,
                )

            lock_error = check_result_locked(exam, request.user)
            if lock_error:
                return Response(
                    {"success": False, "errors": {"detail": lock_error}},
                    status=status.HTTP_403_FORBIDDEN,
                )

            is_subjective = (
                (submission.question and getattr(submission.question, "question_type", None) in ("long_answer", "subjective", "short_answer"))
                or submission.verdict == SubmissionVerdict.MANUAL_REVIEW
                or submission.status == "PENDING_REVIEW"
            )

            # Cannot adjust a manual-review question that hasn't been graded yet
            if is_subjective:
                me = _get_or_create_manual_evaluation(submission)
                if not me.is_manually_graded and me.manual_score is None:
                    if submission.score is not None:
                        me.manual_score = Decimal(str(submission.score)).quantize(Decimal("0.01"))
                        me.is_manually_graded = True
                    else:
                        return Response(
                            {
                                "success": False,
                                "errors": {
                                    "detail": (
                                        "This is a manual-review question. "
                                        "Use the grade endpoint to set the initial score first."
                                    )
                                },
                            },
                            status=status.HTTP_400_BAD_REQUEST,
                        )
            else:
                me = _get_or_create_manual_evaluation(submission)

            # Cannot adjust PENDING/RUNNING submissions
            if submission.verdict in (SubmissionVerdict.PENDING, SubmissionVerdict.RUNNING):
                return Response(
                    {
                        "success": False,
                        "errors": {"detail": "Cannot adjust a submission that is still being evaluated."},
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            ser = ScoreAdjustmentInputSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            data = ser.validated_data

            delta = Decimal(str(data["adjustment_delta"])).quantize(Decimal("0.01"))
            max_score = Decimal(str(submission.question.marks)).quantize(Decimal("0.01"))

            # Determine authoritative base score
            if is_subjective:
                base_score = Decimal(str(me.manual_score)).quantize(Decimal("0.01"))
            elif me.original_auto_score is not None:
                base_score = Decimal(str(me.original_auto_score)).quantize(Decimal("0.01"))
            elif submission.score is not None:
                base_score = Decimal(str(submission.score)).quantize(Decimal("0.01"))
                me.original_auto_score = base_score
            else:
                base_score = Decimal("0.00")
                me.original_auto_score = base_score

            proposed_final = base_score + delta
            sign = f"+{delta}" if delta > Decimal("0") else str(delta)

            # Strict validation: 0 <= proposed_final <= max_score
            if proposed_final > max_score:
                return Response(
                    {
                        "success": False,
                        "errors": {
                            "adjustment_delta": (
                                f"Adjustment of {sign} would produce a final score of {proposed_final}/{max_score}. "
                                f"Maximum allowed final score is {max_score}."
                            )
                        },
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if proposed_final < Decimal("0.00"):
                return Response(
                    {
                        "success": False,
                        "errors": {
                            "adjustment_delta": (
                                f"Adjustment of {sign} would produce a final score of {proposed_final}/{max_score}. "
                                f"Minimum allowed final score is 0."
                            )
                        },
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # For auto questions, clear manual_score; for subjective questions, retain manual_score as base!
            if not is_subjective:
                me.manual_score = None
            me.adjustment_delta = delta
            me.faculty_notes = data.get("faculty_notes", me.faculty_notes or "")

            action_type = (
                GradingActionType.GRACE_MARK
                if delta > Decimal("0")
                else GradingActionType.SCORE_ADJUSTMENT
            )

            if is_admin(request.user):
                try:
                    if exam.result_lock.is_locked:
                        action_type = GradingActionType.OVERRIDE_LOCKED
                except ExamResultLock.DoesNotExist:
                    pass

            me.save_and_recalculate(
                reason=data["reason"],
                performed_by=request.user,
                action_type=action_type,
            )

        me.refresh_from_db()
        return Response({
            "success": True,
            "data": ManualEvaluationSerializer(me).data,
        }, status=status.HTTP_200_OK)


class GradingAuditHistoryView(APIView):
    """
    GET /api/v1/grading/submissions/<submission_id>/audit/
    Returns the full append-only audit history for a submission.
    Accessible to faculty with access to the enrollment, and admin.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, submission_id):
        submission = get_object_or_404(
            Submission.objects.select_related("session__enrollment__exam"),
            pk=submission_id,
        )

        enrollment = submission.session.enrollment
        if not can_faculty_access_student_result(request.user, enrollment):
            return Response(
                {"success": False, "errors": {"detail": "You do not have access to this submission's audit log."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        logs = GradingAuditLog.objects.filter(
            submission=submission
        ).select_related("performed_by", "question").order_by("timestamp")

        return Response({
            "success": True,
            "data": GradingAuditLogSerializer(logs, many=True).data,
        })


class ExamResultLockView(APIView):
    """
    GET/POST /api/v1/grading/exams/<exam_id>/lock/
    Admin-only: lock or unlock exam results.

    POST body: { action: "lock"|"unlock"|"publish", reason? }
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request, exam_id):
        exam = get_object_or_404(Exam, pk=exam_id)
        try:
            lock = exam.result_lock
        except ExamResultLock.DoesNotExist:
            lock = None

        return Response({
            "success": True,
            "data": ExamResultLockSerializer(lock).data if lock else {
                "exam": exam_id,
                "is_locked": False,
                "is_published": False,
            },
        })

    def post(self, request, exam_id):
        exam = get_object_or_404(Exam, pk=exam_id)
        action = request.data.get("action")
        reason = request.data.get("reason", "")

        if action not in ("lock", "unlock", "publish"):
            return Response(
                {"success": False, "errors": {"action": "Must be 'lock', 'unlock', or 'publish'."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            lock, _ = ExamResultLock.objects.get_or_create(exam=exam)

            if action == "lock":
                lock.is_locked = True
                lock.locked_by = request.user
                lock.locked_at = timezone.now()
                lock.lock_reason = reason
            elif action == "unlock":
                lock.is_locked = False
            elif action == "publish":
                lock.is_locked = True
                lock.is_published = True
                lock.published_by = request.user
                lock.published_at = timezone.now()

            lock.save()

        return Response({
            "success": True,
            "data": ExamResultLockSerializer(lock).data,
        })


class AdminOverrideGradeView(APIView):
    """
    POST /api/v1/grading/submissions/<submission_id>/override-grade/
    Admin-only: override any grade even on a locked result.
    Requires explicit reason. Generates OVERRIDE_LOCKED audit entry.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, submission_id):
        submission = get_object_or_404(
            Submission.objects.select_related(
                "session__enrollment__exam",
                "question",
            ),
            pk=submission_id,
        )

        ser = ManualGradeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        manual_score = Decimal(str(data["manual_score"]))
        max_score = Decimal(str(submission.question.marks))

        if manual_score > max_score:
            return Response(
                {
                    "success": False,
                    "errors": {
                        "manual_score": f"Score {manual_score} exceeds maximum marks {max_score}."
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            me = _get_or_create_manual_evaluation(submission)
            me.manual_score = manual_score
            me.adjustment_delta = None
            me.faculty_notes = data.get("faculty_notes", "")

            me.save_and_recalculate(
                reason=f"[ADMIN OVERRIDE] {data['reason']}",
                performed_by=request.user,
                action_type=GradingActionType.OVERRIDE_LOCKED,
            )

            Submission.objects.filter(pk=submission_id).update(
                verdict=SubmissionVerdict.CORRECT if manual_score > Decimal("0") else SubmissionVerdict.WRONG_ANSWER,
                score=manual_score,
                status="EVALUATED",
            )

        me.refresh_from_db()
        return Response({
            "success": True,
            "data": ManualEvaluationSerializer(me).data,
        }, status=status.HTTP_200_OK)


# ─── Student-Facing Result Views ───────────────────────────────────────────────

class StudentResultListView(APIView):
    """
    GET /api/v1/grading/student/results/

    Returns the authenticated student's published exam results.

    Authorization:
      - IsAuthenticated + IsStudent only.
      - Never accepts a student_id or enrollment_id from the client.
      - Ownership derived entirely from request.user.
      - A result is only returned when ExamResultLock.is_published == True.
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request):
        student = request.user

        # Enrollments where results are published — ownership from request.user
        enrollments = (
            ExamEnrollment.objects
            .filter(
                student=student,
                exam__result_lock__is_published=True,
            )
            .select_related(
                "exam",
                "exam__subject",
                "exam__result_lock",
            )
            .order_by("-exam__scheduled_start")
        )

        results = []
        for enrollment in enrollments:
            exam = enrollment.exam
            lock = exam.result_lock  # guaranteed by filter

            max_score = sum(q.marks for q in exam.questions.only("marks"))
            obtained = float(enrollment.final_score) if enrollment.final_score is not None else None
            percentage = (
                round((obtained / float(max_score)) * 100, 1)
                if (obtained is not None and max_score and float(max_score) > 0)
                else None
            )

            grade_status = None
            if exam.passing_score is not None and obtained is not None:
                grade_status = "pass" if obtained >= exam.passing_score else "fail"

            results.append({
                "exam_id": exam.pk,
                "exam_title": exam.title,
                "subject": exam.subject.name if exam.subject else None,
                "scheduled_start": exam.scheduled_start.isoformat(),
                "scheduled_end": exam.scheduled_end.isoformat(),
                "marks_obtained": obtained,
                "max_marks": float(max_score),
                "percentage": percentage,
                "grade_status": grade_status,
                "published_at": lock.published_at.isoformat() if lock.published_at else None,
                "enrollment_status": enrollment.status,
            })

        return Response({"success": True, "data": results})


class StudentResultDetailView(APIView):
    """
    GET /api/v1/grading/student/results/<exam_id>/

    Returns the student's published result for one exam, with a
    question-level marks breakdown. Enforces IDOR protection.

    Authorization:
      - IsAuthenticated + IsStudent only.
      - Ownership enforced via request.user — exam_id just identifies the exam.
      - 403 if result not published. 404 if not enrolled.

    Student-safe per-question data:
      - order, title, question_type, marks, marks_earned, verdict

    NOT exposed:
      - faculty_notes, answer_payload, rubric, other students' data,
        grading adjustment internals, audit history.
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request, exam_id):
        student = request.user

        exam = get_object_or_404(
            Exam.objects.select_related("subject"),
            pk=exam_id,
        )

        # Publication gate — must check BEFORE looking up enrollment (avoids oracle attacks)
        try:
            lock = exam.result_lock
        except ExamResultLock.DoesNotExist:
            return Response(
                {"success": False, "errors": {"detail": "Results have not been published for this exam."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not lock.is_published:
            return Response(
                {"success": False, "errors": {"detail": "Results have not been published for this exam."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        # IDOR protection: always look up enrollment by request.user
        enrollment = get_object_or_404(
            ExamEnrollment,
            exam=exam,
            student=student,
        )

        session = enrollment.sessions.order_by("-id").first()
        questions = list(exam.questions.order_by("order"))

        question_breakdown = []
        total_final_score = Decimal("0.00")
        exam_max_score = Decimal("0.00")

        for q in questions:
            exam_max_score += Decimal(str(q.marks))
            marks_earned = None
            verdict_display = None

            if session:
                sub = (
                    Submission.objects
                    .filter(session=session, question=q)
                    .order_by("-submitted_at")
                    .first()
                )
                if sub:
                    verdict_display = sub.verdict
                    marks_earned = float(sub.score) if sub.score is not None else None
                    try:
                        me = sub.manual_evaluation
                        if me.final_score is not None:
                            marks_earned = float(me.final_score)
                    except ManualEvaluation.DoesNotExist:
                        pass

            if marks_earned is not None:
                total_final_score += Decimal(str(marks_earned))

            question_breakdown.append({
                "order": q.order,
                "title": q.title,
                "question_type": q.question_type,
                "marks": float(q.marks),
                "marks_earned": marks_earned,
                "verdict": verdict_display,
            })

        obtained = (
            float(enrollment.final_score)
            if enrollment.final_score is not None
            else float(total_final_score)
        )
        max_score_f = float(exam_max_score)
        percentage = (
            round((obtained / max_score_f) * 100, 1) if max_score_f > 0 else None
        )
        grade_status = None
        if exam.passing_score is not None:
            grade_status = "pass" if obtained >= exam.passing_score else "fail"

        return Response({
            "success": True,
            "data": {
                "exam_id": exam.pk,
                "exam_title": exam.title,
                "subject": exam.subject.name if exam.subject else None,
                "scheduled_start": exam.scheduled_start.isoformat(),
                "scheduled_end": exam.scheduled_end.isoformat(),
                "marks_obtained": obtained,
                "max_marks": max_score_f,
                "percentage": percentage,
                "grade_status": grade_status,
                "published_at": lock.published_at.isoformat() if lock.published_at else None,
                "enrollment_status": enrollment.status,
                "questions": question_breakdown,
            },
        })
