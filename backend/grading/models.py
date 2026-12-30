"""
Phase 9 — Faculty Manual Evaluation & Score Adjustment Models.

Three concerns:
1. ManualEvaluation — per-submission grading record that tracks original auto
   score vs. faculty-entered manual/adjustment score vs. final score.
2. GradingAuditLog — append-only audit trail for every grade action.
3. ExamResultLock — per-exam result publication / locking gate.

Design invariants:
- ManualEvaluation never overwrites the raw Submission.score (auto score).
- GradingAuditLog is append-only; records are never deleted.
- ExamResultLock.is_locked prevents normal faculty from altering grades.
- Faculty access is derived from FacultySubjectAssignment (not paper authorship).
"""

import logging
from decimal import Decimal
from django.db import models, transaction
from django.utils import timezone
from django.core.validators import MinValueValidator

logger = logging.getLogger(__name__)


class GradingActionType(models.TextChoices):
    """Describes what kind of grading action was taken."""
    MANUAL_GRADE = "manual_grade", "Manual Grade (Long Answer)"
    SCORE_ADJUSTMENT = "score_adjustment", "Score Adjustment"
    GRACE_MARK = "grace_mark", "Grace Mark Applied"
    OVERRIDE_LOCKED = "override_locked", "Override on Locked Result"
    RESET_TO_AUTO = "reset_to_auto", "Reset to Auto Score"


class ManualEvaluation(models.Model):
    """
    Tracks the manual evaluation state for a single Submission.

    Only one ManualEvaluation record may exist per Submission.
    If the question was auto-evaluated, original_auto_score mirrors Submission.score.
    If the question was MANUAL_REVIEW (long answer), original_auto_score is null.

    final_score is the authoritative score used in result aggregation.
    It is computed as:
        - Long answer (original_auto_score is null): final_score = manual_score
        - Adjustment of auto score: final_score = original_auto_score + adjustment_delta
    """

    submission = models.OneToOneField(
        "submissions.Submission",
        on_delete=models.PROTECT,
        related_name="manual_evaluation",
    )

    # Preserved original auto score (never modified after creation)
    original_auto_score = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Original auto-evaluated score. Null for manual_review questions.",
    )

    # Faculty-entered score (for long-answer grading) or adjustment reference
    manual_score = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Faculty-entered marks for manual-review questions.",
    )

    # Signed delta for auto-score adjustments (positive = grace/increase, negative = deduction)
    adjustment_delta = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Signed adjustment applied on top of original_auto_score. 0 = no change.",
    )

    # The single authoritative final score used for result calculation
    final_score = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Authoritative final score after manual grading / adjustments.",
    )

    # Max score reference (copied from question.marks at evaluation time)
    max_score = models.DecimalField(
        max_digits=7, decimal_places=2, null=False,
    )

    # State tracking
    is_manually_graded = models.BooleanField(
        default=False,
        help_text="True once a faculty member has explicitly set a grade.",
    )

    reviewed_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name="manual_evaluations_performed",
        limit_choices_to={"role__in": ["faculty", "admin"]},
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    # Optional notes from faculty during grading
    faculty_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "grading_manual_evaluation"
        indexes = [
            models.Index(fields=["submission"]),
            models.Index(fields=["reviewed_by"]),
        ]

    def __str__(self):
        return (
            f"ManualEval(sub={self.submission_id}, "
            f"auto={self.original_auto_score}, final={self.final_score})"
        )

    def get_base_score(self) -> Decimal:
        """
        Determine the authoritative base score:
        - For manual / subjective questions: base = manual_score (if set)
        - For auto-evaluated questions: base = original_auto_score (or submission.score)
        """
        if self.manual_score is not None:
            return Decimal(str(self.manual_score)).quantize(Decimal("0.01"))

        if self.original_auto_score is not None:
            return Decimal(str(self.original_auto_score)).quantize(Decimal("0.01"))

        if self.submission and self.submission.score is not None:
            auto = Decimal(str(self.submission.score)).quantize(Decimal("0.01"))
            self.original_auto_score = auto
            return auto

        return Decimal("0.00")

    def compute_final_score(self) -> Decimal:
        """
        Compute the authoritative final score.

        Rules:
        - If manual / subjective question:
            Base Score = manual_score
            Final Score = manual_score + (adjustment_delta or 0.00)
        - If auto-evaluated question:
            Base Score = original_auto_score
            Final Score = original_auto_score + (adjustment_delta or 0.00)

        Safety clamp: [0.00, max_score]
        Precision: 2 decimal places (quantized)
        """
        max_s = Decimal(str(self.max_score)).quantize(Decimal("0.01"))
        base = self.get_base_score()
        if self.adjustment_delta is not None:
            base += Decimal(str(self.adjustment_delta)).quantize(Decimal("0.01"))

        # Clamp [0, max_score]
        clamped = max(Decimal("0.00"), min(max_s, base))
        return clamped.quantize(Decimal("0.01"))

    def save_and_recalculate(self, reason: str, performed_by, action_type: str):
        """
        Atomically:
        1. Compute and persist final_score.
        2. Write a GradingAuditLog entry.
        3. Trigger session-level score re-aggregation.
        """
        with transaction.atomic():
            old_final = self.final_score
            self.final_score = self.compute_final_score()
            self.is_manually_graded = True
            self.reviewed_by = performed_by
            self.reviewed_at = timezone.now()
            self.save()

            GradingAuditLog.objects.create(
                manual_evaluation=self,
                submission=self.submission,
                student=self.submission.session.enrollment.student,
                exam=self.submission.session.enrollment.exam,
                question=self.submission.question,
                action_type=action_type,
                old_score=old_final,
                new_score=self.final_score,
                adjustment_amount=self.adjustment_delta,
                reason=reason,
                performed_by=performed_by,
            )

            # Re-aggregate session score with new final_score
            try:
                _aggregate_with_manual(self.submission.session)
            except Exception as exc:
                logger.error(
                    "Score re-aggregation failed after manual grading (sub=%d): %s",
                    self.submission_id, exc,
                )


class GradingAuditLog(models.Model):
    """
    Append-only audit trail for every manual grading / adjustment action.

    NEVER delete rows from this table.
    Multiple rows may exist for the same submission, showing the full history.
    """

    manual_evaluation = models.ForeignKey(
        ManualEvaluation,
        on_delete=models.PROTECT,
        related_name="audit_logs",
        null=True, blank=True,
    )
    submission = models.ForeignKey(
        "submissions.Submission",
        on_delete=models.PROTECT,
        related_name="grading_audit_logs",
    )
    student = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="grading_audit_student_logs",
        limit_choices_to={"role": "student"},
    )
    exam = models.ForeignKey(
        "exams.Exam",
        on_delete=models.PROTECT,
        related_name="grading_audit_logs",
    )
    question = models.ForeignKey(
        "exams.Question",
        on_delete=models.PROTECT,
        related_name="grading_audit_logs",
    )

    action_type = models.CharField(
        max_length=30,
        choices=GradingActionType.choices,
        db_index=True,
    )

    # Score trail
    old_score = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Score before this action.",
    )
    new_score = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Score after this action.",
    )
    adjustment_amount = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
        help_text="Signed adjustment amount (for adjustment actions).",
    )

    # Mandatory reason for every action
    reason = models.TextField(
        help_text="Mandatory explanation for the grading action.",
    )

    performed_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="grading_audit_performed_logs",
        limit_choices_to={"role__in": ["faculty", "admin"]},
    )
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "grading_audit_log"
        ordering = ["timestamp"]
        indexes = [
            models.Index(fields=["exam", "student"]),
            models.Index(fields=["performed_by", "timestamp"]),
            models.Index(fields=["submission", "timestamp"]),
        ]

    def __str__(self):
        return (
            f"[{self.timestamp:%Y-%m-%d %H:%M}] {self.action_type} "
            f"sub={self.submission_id} {self.old_score}→{self.new_score} "
            f"by {self.performed_by_id}"
        )


class ExamResultLock(models.Model):
    """
    Publication / locking gate for exam results.

    When is_locked=True, normal faculty cannot modify grades.
    Only a Chief Admin can perform override actions (which are also audited).
    """

    exam = models.OneToOneField(
        "exams.Exam",
        on_delete=models.CASCADE,
        related_name="result_lock",
    )

    is_locked = models.BooleanField(
        default=False,
        help_text="When True, prevents normal faculty from modifying grades.",
    )
    is_published = models.BooleanField(
        default=False,
        help_text="Results are visible to students after publishing.",
    )

    locked_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name="result_locks_created",
        limit_choices_to={"role": "admin"},
    )
    locked_at = models.DateTimeField(null=True, blank=True)
    lock_reason = models.TextField(blank=True)

    published_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        null=True, blank=True,
        related_name="result_locks_published",
        limit_choices_to={"role": "admin"},
    )
    published_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "grading_exam_result_lock"

    def __str__(self):
        status = "LOCKED" if self.is_locked else "OPEN"
        pub = " PUBLISHED" if self.is_published else ""
        return f"ResultLock(exam={self.exam_id}, {status}{pub})"


# ─── Internal helper ─────────────────────────────────────────────────────────

def _aggregate_with_manual(session):
    """
    Re-aggregate the session score, incorporating ManualEvaluation.final_score
    wherever a ManualEvaluation exists for a submission.
    """
    from decimal import Decimal
    from submissions.models import Submission, SubmissionVerdict
    from exams.models import Question

    exam = session.enrollment.exam
    questions = list(exam.questions.all().order_by("order"))

    total_score = Decimal("0.00")
    exam_max_score = Decimal("0.00")

    with transaction.atomic():
        for q in questions:
            q_marks = Decimal(str(q.marks))
            exam_max_score += q_marks

            sub = (
                Submission.objects
                .filter(session=session, question=q)
                .order_by("-submitted_at")
                .first()
            )
            if not sub:
                continue

            # Check if a ManualEvaluation overrides the score
            try:
                me = sub.manual_evaluation
                if me.final_score is not None:
                    total_score += Decimal(str(me.final_score))
                    continue
            except ManualEvaluation.DoesNotExist:
                pass

            # Fall back to auto score
            if sub.verdict in (SubmissionVerdict.PENDING, SubmissionVerdict.RUNNING):
                pass  # Skip running jobs
            elif sub.verdict == SubmissionVerdict.MANUAL_REVIEW:
                pass  # Still awaiting review
            elif sub.score is not None:
                total_score += Decimal(str(sub.score))

        final_total = max(Decimal("0.00"), min(exam_max_score, total_score))
        final_rounded = round(final_total, 2)

        session.score = final_rounded
        session.save(update_fields=["score"])

        enrollment = session.enrollment
        enrollment.final_score = final_rounded
        enrollment.save(update_fields=["final_score"])

    return float(final_rounded)
