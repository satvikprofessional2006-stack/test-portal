"""
Numerical Evaluator.
"""

from decimal import Decimal
import math
from typing import Dict, Any


def evaluate_numerical(question, answer_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates NUMERICAL question.
    Supports:
    - absolute tolerance: abs(student - correct) <= tolerance
    - percentage tolerance: abs(student - correct) <= abs(correct) * tolerance / 100
    - rejects NaN, Infinity, non-finite values safely
    - precision handled deterministically
    """
    marks = Decimal(str(question.marks))
    neg_marks = Decimal(str(question.negative_marks or "0.00"))

    raw_val = answer_payload.get("numerical_value") if isinstance(answer_payload, dict) else None
    if raw_val is None or str(raw_val).strip() == "":
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "UNANSWERED",
            "feedback": None,
        }

    try:
        student_val = float(raw_val)
        if math.isnan(student_val) or math.isinf(student_val):
            return {
                "status": "EVALUATED",
                "is_correct": False,
                "score": Decimal("0.00"),
                "max_score": marks,
                "verdict": "WRONG_ANSWER",
                "feedback": "Invalid numerical value: rejected NaN/Infinity.",
            }
    except (ValueError, TypeError):
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "WRONG_ANSWER",
            "feedback": "Invalid number format.",
        }

    tc = question.type_config or {}
    try:
        correct_val = float(tc.get("correct_value", 0.0))
        tol = float(tc.get("tolerance", 0.0))
    except (ValueError, TypeError):
        correct_val = 0.0
        tol = 0.0

    tol_type = tc.get("tolerance_type", "absolute")
    if tol_type == "percentage":
        allowed_diff = abs(correct_val) * (tol / 100.0)
    else:
        allowed_diff = tol

    diff = abs(student_val - correct_val)
    # Epsilon for float rounding boundary precision
    if diff <= (allowed_diff + 1e-9):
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
