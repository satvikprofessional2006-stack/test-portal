"""
Text Evaluators: Short Answer and Long Answer.
"""

from decimal import Decimal
import re
from typing import Dict, Any


def evaluate_short_answer(question, answer_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates SHORT_ANSWER question.
    Supported match strategies:
    - 'exact_normalized'
    - 'regex'
    - 'contains_keywords'
    """
    marks = Decimal(str(question.marks))
    neg_marks = Decimal(str(question.negative_marks or "0.00"))

    text_answer = answer_payload.get("text_answer") if isinstance(answer_payload, dict) else None
    if text_answer is None or str(text_answer).strip() == "":
        return {
            "status": "EVALUATED",
            "is_correct": False,
            "score": Decimal("0.00"),
            "max_score": marks,
            "verdict": "UNANSWERED",
            "feedback": None,
        }

    tc = question.type_config or {}
    strategy = tc.get("match_strategy", "exact_normalized")
    case_sensitive = tc.get("case_sensitive", False)
    ignore_ws = tc.get("ignore_whitespace", True)

    student_str = str(text_answer)
    norm_student = " ".join(student_str.split()) if ignore_ws else student_str
    if not case_sensitive:
        norm_student = norm_student.lower()

    matched = False

    if strategy == "exact_normalized":
        accepted = tc.get("accepted_answers", [])
        for acc in accepted:
            norm_acc = " ".join(str(acc).split()) if ignore_ws else str(acc)
            if not case_sensitive:
                norm_acc = norm_acc.lower()
            if norm_student == norm_acc:
                matched = True
                break

    elif strategy == "regex":
        patterns = tc.get("accepted_answers") or []
        if not patterns and tc.get("regex_pattern"):
            patterns = [tc.get("regex_pattern")]
        flags = 0 if case_sensitive else re.IGNORECASE
        target = student_str.strip() if not ignore_ws else " ".join(student_str.split())
        for pattern in patterns:
            if not isinstance(pattern, str) or not pattern.strip():
                continue
            try:
                # Full match to prevent accidental substring matches
                if re.fullmatch(pattern.strip(), target, flags):
                    matched = True
                    break
            except re.error:
                # Item 18: Invalid regex protection - reject safely without crashing
                continue

    elif strategy == "contains_keywords":
        keywords = tc.get("keywords", [])
        matched = True
        for kw in keywords:
            norm_kw = kw.strip().lower() if not case_sensitive else kw.strip()
            if norm_kw not in norm_student:
                matched = False
                break

    if matched:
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


def evaluate_long_answer(question, answer_payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates LONG_ANSWER question.
    Long answer questions are NOT graded automatically.
    Returns status PENDING_REVIEW and preserves answer metadata.
    """
    marks = Decimal(str(question.marks))
    return {
        "status": "PENDING_REVIEW",
        "is_correct": None,
        "score": None,
        "max_score": marks,
        "verdict": "MANUAL_REVIEW",
        "feedback": None,
    }
