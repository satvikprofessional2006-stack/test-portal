"""
MCQ Evaluators: Single-choice and Multiple-select.
"""

from decimal import Decimal
from typing import Dict, Any


def evaluate_mcq_single(question, answer_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates MCQ_SINGLE question.
    - Correct selected_option_id -> full marks
    - Incorrect -> negative_marks if configured, else 0.00
    - Missing / unselected -> 0.00
    """
    marks = Decimal(str(question.marks))
    neg_marks = Decimal(str(question.negative_marks or "0.00"))
    selected_option_id = None
    if isinstance(answer_payload, dict):
        selected_option_id = answer_payload.get("selected_option_id") or answer_payload.get("selected_option")

    # Missing / unselected
    if not selected_option_id:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "UNANSWERED",
            "feedback": None,
        }

    options = question.type_config.get("options", [])
    correct_opt = next((o for o in options if o.get("is_correct")), None)
    correct_id = correct_opt.get("id") if correct_opt else (question.type_config.get("correct_option") or question.type_config.get("correct_option_id"))

    if selected_option_id == correct_id:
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


def evaluate_mcq_multi(question, answer_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates MCQ_MULTI question.
    Supports strategies:
    - 'all_or_nothing': exact correct set gets full marks, anything else is wrong/penalized.
    - 'proportional': partial credit for correct choices, penalty for wrong choices.
    """
    marks = Decimal(str(question.marks))
    neg_marks = Decimal(str(question.negative_marks or "0.00"))
    selected_ids = set(answer_payload.get("selected_option_ids") or []) if isinstance(answer_payload, dict) else set()

    options = question.type_config.get("options", [])
    correct_ids = set(o.get("id") for o in options if o.get("is_correct"))
    incorrect_ids = set(o.get("id") for o in options if not o.get("is_correct"))
    strategy = question.type_config.get("scoring_strategy", "all_or_nothing")

    if not selected_ids:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "UNANSWERED",
            "feedback": None,
        }

    if strategy == "all_or_nothing":
        if selected_ids == correct_ids:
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

    # Proportional strategy
    num_correct = len(correct_ids)
    num_incorrect = len(incorrect_ids)
    correct_selected = len(selected_ids & correct_ids)
    incorrect_selected = len(selected_ids & incorrect_ids)

    pos_ratio = Decimal(correct_selected) / Decimal(num_correct) if num_correct > 0 else Decimal(0)
    pos_score = pos_ratio * marks

    if incorrect_selected > 0 and neg_marks > 0:
        neg_ratio = Decimal(incorrect_selected) / Decimal(max(1, num_incorrect))
        neg_penalty = neg_ratio * neg_marks
        raw_score = pos_score - neg_penalty
    elif incorrect_selected > 0:
        # No negative marks configured, deduct from positive credit
        neg_ratio = Decimal(incorrect_selected) / Decimal(max(1, num_incorrect))
        raw_score = max(Decimal("0.00"), pos_score - (neg_ratio * marks))
    else:
        raw_score = pos_score

    min_score = -neg_marks if neg_marks > 0 else Decimal("0.00")
    score = round(max(min_score, min(marks, raw_score)), 2)

    if selected_ids == correct_ids:
        return {
            "status": "EVALUATED",
            "is_correct": True,
            "score": marks,
            "max_score": marks,
            "verdict": "CORRECT",
            "feedback": None,
        }
    elif score > 0:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": score,
            "max_score": marks,
            "verdict": "PARTIAL",
            "feedback": None,
        }
    else:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": score,
            "max_score": marks,
            "verdict": "WRONG_ANSWER",
            "feedback": None,
        }
