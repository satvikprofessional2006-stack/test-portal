"""
Boolean / True-False Evaluator.
"""

from decimal import Decimal
from typing import Dict, Any


def evaluate_true_false(question, answer_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates TRUE_FALSE question.
    - Exact boolean match -> full marks
    - Incorrect -> negative_marks if configured, else 0.00
    - Missing / null -> 0.00
    """
    marks = Decimal(str(question.marks))
    neg_marks = Decimal(str(question.negative_marks or "0.00"))

    selected_boolean = answer_payload.get("selected_boolean") if isinstance(answer_payload, dict) else None

    # Missing / unanswered
    if selected_boolean is None:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "UNANSWERED",
            "feedback": None,
        }

    correct_answer = question.type_config.get("correct_answer")
    if bool(selected_boolean) == bool(correct_answer):
        return {
            "status": "EVALUATED",
            "is_correct": True,
            "score": marks,
            "max_score": marks,
            "verdict": "CORRECT",
            "feedback": None,
        }
    else:
        penalty = neg_marks if neg_marks > 0 else Decimal("0.00")
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": -penalty if penalty > 0 else Decimal("0.00"),
            "max_score": marks,
            "verdict": "WRONG_ANSWER",
            "feedback": None,
        }
