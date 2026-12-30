"""
Exam Score Aggregation Service.

Aggregates individual question scores into exam-level session and enrollment scores.
Handles mixed question types:
- Coding (asynchronously judged via Celery)
- Objective questions (instant auto-evaluation)
- Long Answer (pending manual review)
"""

from decimal import Decimal
import logging
from typing import Dict, Any
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def aggregate_exam_score(session) -> Dict[str, Any]:
    """
    Computes and persists the aggregate score for an ExamSession.
    - Evaluates any unsubmitted AnswerDraft records into Submissions.
    - Aggregates final score from the latest submission for each exam question.
    - Guarantees total exam score never drops below 0.00.
    - Caps total exam score at sum of question marks.
    - Updates session.score and session.enrollment.final_score atomically.
    """
    from submissions.models import Submission, SubmissionVerdict
    from sessions.models import AnswerDraft
    from exams.models import QuestionType
    from .dispatcher import evaluate_answer

    exam = session.enrollment.exam
    questions = list(exam.questions.all().order_by("order"))

    total_score = Decimal("0.00")
    exam_max_score = Decimal("0.00")
    has_pending_review = False
    has_running_code = False
    breakdown = []

    with transaction.atomic():
        for q in questions:
            q_marks = Decimal(str(q.marks))
            exam_max_score += q_marks

            # Find latest submission for this question in this session
            sub = Submission.objects.filter(session=session, question=q).order_by("-submitted_at").first()

            if not sub:
                # Check if there is an AnswerDraft for this question
                draft = AnswerDraft.objects.filter(session=session, question=q).first()
                draft_payload = draft.answer_payload if (draft and draft.answer_payload) else None

                if draft_payload:
                    if q.question_type in (QuestionType.CODING, QuestionType.SQL, QuestionType.DJANGO):
                        code = draft_payload.get("code", "") if isinstance(draft_payload, dict) else ""
                        if not code and isinstance(draft_payload, dict) and draft_payload.get("files"):
                            import json
                            code = json.dumps(draft_payload["files"])
                        lang = draft_payload.get("language", "") if isinstance(draft_payload, dict) else ""
                        if not lang:
                            if q.question_type == QuestionType.DJANGO:
                                lang = "django"
                            elif q.question_type == QuestionType.SQL:
                                lang = "sql"
                        if str(code).strip():
                            sub = Submission.objects.create(
                                session=session,
                                question=q,
                                language=lang,
                                code=code,
                                answer_payload=draft_payload,
                                verdict=SubmissionVerdict.PENDING,
                                status="PENDING",
                            )
                            has_running_code = True
                    else:
                        eval_result = evaluate_answer(q, draft_payload, session=session)
                        verdict_str = eval_result.get("verdict", "WRONG_ANSWER").lower()
                        if verdict_str == "correct":
                            v_enum = SubmissionVerdict.CORRECT
                        elif verdict_str == "partial":
                            v_enum = SubmissionVerdict.PARTIAL
                        elif verdict_str == "manual_review":
                            v_enum = SubmissionVerdict.MANUAL_REVIEW
                        elif verdict_str == "unanswered":
                            v_enum = SubmissionVerdict.UNANSWERED
                        else:
                            v_enum = SubmissionVerdict.WRONG_ANSWER

                        sub = Submission.objects.create(
                            session=session,
                            question=q,
                            answer_payload=draft_payload,
                            verdict=v_enum,
                            status=eval_result.get("status", "EVALUATED"),
                            score=eval_result.get("score"),
                            max_score=q_marks,
                            is_correct=eval_result.get("is_correct"),
                            feedback=eval_result.get("feedback") or "",
                        )

            if not sub:
                # Unanswered question with no submission and no draft
                breakdown.append({
                    "question_id": q.pk,
                    "question_type": q.question_type,
                    "status": "UNANSWERED",
                    "score": 0.0,
                    "max_score": float(q_marks),
                })
                continue

            # Process submission verdict and score
            me_final = None
            try:
                me = getattr(sub, "manual_evaluation", None)
                if me and me.final_score is not None:
                    me_final = Decimal(str(me.final_score))
            except Exception:
                pass

            if me_final is not None:
                total_score += me_final
                breakdown.append({
                    "question_id": q.pk,
                    "question_type": q.question_type,
                    "status": "EVALUATED",
                    "score": float(me_final),
                    "max_score": float(q_marks),
                })
            elif sub.status == "PENDING_REVIEW" or sub.verdict == SubmissionVerdict.MANUAL_REVIEW:
                has_pending_review = True
                breakdown.append({
                    "question_id": q.pk,
                    "question_type": q.question_type,
                    "status": "PENDING_REVIEW",
                    "score": None,
                    "max_score": float(q_marks),
                })
            elif sub.verdict in [SubmissionVerdict.PENDING, SubmissionVerdict.RUNNING]:
                has_running_code = True
                breakdown.append({
                    "question_id": q.pk,
                    "question_type": q.question_type,
                    "status": "RUNNING",
                    "score": None,
                    "max_score": float(q_marks),
                })
            else:
                q_score = Decimal(str(sub.score)) if sub.score is not None else Decimal("0.00")
                total_score += q_score
                breakdown.append({
                    "question_id": q.pk,
                    "question_type": q.question_type,
                    "status": "EVALUATED",
                    "score": float(q_score),
                    "max_score": float(q_marks),
                })

        # Score floor is 0.00 (overall exam score cannot be negative)
        final_total = max(Decimal("0.00"), min(exam_max_score, total_score))
        final_rounded = round(final_total, 2)

        session.score = final_rounded
        session.save(update_fields=["score"])

        enrollment = session.enrollment
        enrollment.final_score = final_rounded
        enrollment.save(update_fields=["final_score"])

    logger.info(
        "ExamSession %d aggregated score: %s/%s (pending_review=%s, running_code=%s)",
        session.pk, final_rounded, exam_max_score, has_pending_review, has_running_code,
    )

    return {
        "session_id": session.pk,
        "total_score": float(final_rounded),
        "max_score": float(exam_max_score),
        "has_pending_review": has_pending_review,
        "has_running_code": has_running_code,
        "breakdown": breakdown,
    }
