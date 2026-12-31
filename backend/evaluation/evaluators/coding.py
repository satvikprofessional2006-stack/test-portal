"""
Coding Evaluator Bridge.
Connects the universal evaluation dispatcher to the authoritative Celery/Docker judge pipeline.
"""

from decimal import Decimal
from typing import Dict, Any, Optional


def evaluate_coding(question, answer_payload: Dict[str, Any], session=None) -> Dict[str, Any]:
    """
    Evaluates CODING question.
    Preserves existing Docker/Celery judge architecture.
    - If code is empty -> returns UNANSWERED (score 0.00).
    - If session is provided and a judged Submission exists -> returns existing judged score/verdict.
    - If submission is still pending/running -> returns status PENDING/RUNNING.
    """
    marks = Decimal(str(question.marks))
    code = (answer_payload.get("code") or "").strip() if isinstance(answer_payload, dict) else ""
    files = (answer_payload.get("files") or answer_payload.get("reconstructed_files")) if isinstance(answer_payload, dict) else None
    has_code = bool(code or files)

    if not has_code:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "UNANSWERED",
            "feedback": None,
        }

    if session:
        from submissions.models import Submission, SubmissionVerdict
        sub = Submission.objects.filter(session=session, question=question).order_by("-submitted_at").first()
        if sub and sub.is_final:
            is_acc = (sub.verdict == SubmissionVerdict.ACCEPTED)
            return {
                "status": "EVALUATED",
                "is_correct": is_acc,
                "score": sub.score if sub.score is not None else Decimal("0.00"),
                "max_score": marks,
                "verdict": "CORRECT" if is_acc else "WRONG_ANSWER",
                "feedback": sub.compiler_output or None,
            }
        elif sub:
            status_val = "RUNNING" if sub.verdict == SubmissionVerdict.RUNNING else "PENDING"
            return {
                "status": status_val,
                "is_correct": None,
                "score": None,
                "max_score": marks,
                "verdict": "PENDING",
                "feedback": None,
            }

    # If no session or not submitted yet
    return {
        "status": "PENDING",
        "is_correct": None,
        "score": None,
        "max_score": marks,
        "verdict": "PENDING",
        "feedback": None,
    }
