"""
Universal Evaluation Dispatcher.

Routes questions by question_type to modular type-specific evaluators
and produces a canonical evaluation result contract.
"""

from decimal import Decimal
from typing import Dict, Any, Optional

from exams.models import QuestionType
from .evaluators import (
    evaluate_mcq_single,
    evaluate_mcq_multi,
    evaluate_true_false,
    evaluate_fill_blank,
    evaluate_short_answer,
    evaluate_long_answer,
    evaluate_numerical,
    evaluate_coding,
)


def evaluate_answer(question, answer_payload: Dict[str, Any], session=None) -> Dict[str, Any]:
    """
    Canonical evaluation entry point.
    Dispatches to type-specific evaluator based on question.question_type.

    Score Contract:
    {
        "status": "EVALUATED" | "PENDING_REVIEW" | "PENDING" | "RUNNING",
        "is_correct": bool | None,
        "score": float | Decimal | None,
        "max_score": float | Decimal,
        "verdict": str,
        "feedback": str | None,
    }
    """
    q_type = question.question_type
    payload = answer_payload or {}

    if q_type == QuestionType.MCQ_SINGLE:
        result = evaluate_mcq_single(question, payload)
    elif q_type == QuestionType.MCQ_MULTI:
        result = evaluate_mcq_multi(question, payload)
    elif q_type == QuestionType.TRUE_FALSE:
        result = evaluate_true_false(question, payload)
    elif q_type == QuestionType.FILL_BLANK:
        result = evaluate_fill_blank(question, payload)
    elif q_type == QuestionType.SHORT_ANSWER:
        result = evaluate_short_answer(question, payload)
    elif q_type == QuestionType.LONG_ANSWER:
        result = evaluate_long_answer(question, payload)
    elif q_type == QuestionType.NUMERICAL:
        result = evaluate_numerical(question, payload)
    elif q_type in (QuestionType.CODING, QuestionType.SQL, QuestionType.DJANGO):
        result = evaluate_coding(question, payload, session=session)
    else:
        raise ValueError(f"Unknown or unsupported question type: '{q_type}'")

    # Enforce score contract invariants:
    # 1. Max score is question marks
    max_score = Decimal(str(question.marks))
    result["max_score"] = max_score

    # 2. Score cannot exceed max marks
    if result.get("score") is not None:
        score_dec = Decimal(str(result["score"]))
        if score_dec > max_score:
            result["score"] = max_score

    return result
