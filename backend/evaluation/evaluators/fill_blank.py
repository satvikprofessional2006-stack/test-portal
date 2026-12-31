"""
Fill in the Blank Evaluator.
"""

from decimal import Decimal
from typing import Dict, Any


def evaluate_fill_blank(question, answer_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates FILL_BLANK question.
    Proportional scoring per blank:
    - each blank is evaluated against its accepted_answers
    - whitespace and case normalization are applied based on config
    - score = (correct_blanks / total_blanks) * marks
    - never exposes accepted answers to students
    """
    marks = Decimal(str(question.marks))
    neg_marks = Decimal(str(question.negative_marks or "0.00"))

    answers = answer_payload.get("answers") or {} if isinstance(answer_payload, dict) else {}
    blanks = question.type_config.get("blanks", [])
    total_blanks = len(blanks)

    if total_blanks == 0:
        return {
            "status": "EVALUATED",
            "is_correct": True,
            "score": marks,
            "max_score": marks,
            "verdict": "CORRECT",
            "feedback": None,
        }

    correct_blanks = 0
    attempted_blanks = 0

    for b in blanks:
        bid = b.get("id")
        student_val = str(answers.get(bid, "")).strip()
        if student_val:
            attempted_blanks += 1

        case_sensitive = b.get("case_sensitive", False)
        ignore_ws = b.get("ignore_whitespace", True)

        norm_student = " ".join(student_val.split()) if ignore_ws else student_val
        if not case_sensitive:
            norm_student = norm_student.lower()

        accepted_list = b.get("accepted_answers", [])
        matched = False
        for acc in accepted_list:
            norm_acc = " ".join(str(acc).split()) if ignore_ws else str(acc)
            if not case_sensitive:
                norm_acc = norm_acc.lower()
            if norm_student == norm_acc:
                matched = True
                break

        if matched:
            correct_blanks += 1

    if attempted_blanks == 0:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "UNANSWERED",
            "feedback": None,
        }

    ratio = Decimal(correct_blanks) / Decimal(total_blanks)
    score = round(ratio * marks, 2)

    if correct_blanks == total_blanks:
        return {
            "status": "EVALUATED",
            "is_correct": True,
            "score": marks,
            "max_score": marks,
            "verdict": "CORRECT",
            "feedback": None,
        }
    elif correct_blanks > 0:
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": score,
            "max_score": marks,
            "verdict": "PARTIAL",
            "feedback": None,
        }
    else:
        # All attempted blanks incorrect
        penalty = neg_marks if neg_marks > 0 else Decimal("0.00")
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": -penalty if penalty > 0 else Decimal("0.00"),
            "max_score": marks,
            "verdict": "WRONG_ANSWER",
            "feedback": None,
        }
