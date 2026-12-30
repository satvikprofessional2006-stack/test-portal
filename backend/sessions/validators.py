"""
Validators for student answer drafts across all universal question types.

Validates that the student's answer payload matches the expected schema
for question.question_type and conforms to strict bounds and security constraints.
"""

import math
from decimal import Decimal
from rest_framework.exceptions import ValidationError
from exams.models import QuestionType


def validate_answer_for_question(question, answer_payload):
    """
    Validates that answer_payload is well-formed for the given question.
    Derives expected schema from question.question_type, NOT client assertions.
    """
    if not isinstance(answer_payload, dict):
        raise ValidationError({"answer": "Answer payload must be a JSON object."})

    # DoS protection: limit overall payload size (100 KB max)
    import json
    try:
        raw_size = len(json.dumps(answer_payload))
        if raw_size > 100_000:
            raise ValidationError({"answer": "Answer payload exceeds maximum allowable size (100 KB)."})
    except (TypeError, ValueError):
        raise ValidationError({"answer": "Answer payload must be valid JSON."})

    # Security: reject client attempts to inject evaluation metadata or correct answers
    forbidden_keys = {
        "score", "marks", "max_score", "verdict", "status", "negative_marks",
        "correct_answer", "correct_value", "is_correct", "evaluator_type", "accepted_answers"
    }
    injected = forbidden_keys.intersection(answer_payload.keys())
    if injected:
        first_key = next(iter(injected))
        raise ValidationError({first_key: f"Client cannot supply evaluation field '{first_key}'."})

    q_type = question.question_type

    if q_type == QuestionType.MCQ_SINGLE:
        _validate_mcq_single_answer(question, answer_payload)
    elif q_type == QuestionType.MCQ_MULTI:
        _validate_mcq_multi_answer(question, answer_payload)
    elif q_type == QuestionType.TRUE_FALSE:
        _validate_true_false_answer(question, answer_payload)
    elif q_type == QuestionType.FILL_BLANK:
        _validate_fill_blank_answer(question, answer_payload)
    elif q_type == QuestionType.SHORT_ANSWER:
        _validate_short_answer(question, answer_payload)
    elif q_type == QuestionType.LONG_ANSWER:
        _validate_long_answer(question, answer_payload)
    elif q_type == QuestionType.NUMERICAL:
        _validate_numerical_answer(question, answer_payload)
    elif q_type in (QuestionType.CODING, QuestionType.SQL, QuestionType.DJANGO):
        _validate_coding_answer(question, answer_payload)
    else:
        raise ValidationError({"question": f"Unsupported question type '{q_type}'."})


def _validate_mcq_single_answer(question, payload):
    if "selected_option_id" not in payload:
        raise ValidationError({"selected_option_id": "Field 'selected_option_id' is required for single-choice questions."})
    selected_id = payload.get("selected_option_id")
    if not isinstance(selected_id, str) or not selected_id.strip():
        raise ValidationError({"selected_option_id": "selected_option_id must be a non-empty string."})

    # Validate option belongs to this question
    options = question.type_config.get("options", [])
    valid_ids = {opt.get("id") for opt in options if isinstance(opt, dict) and "id" in opt}
    if selected_id not in valid_ids:
        raise ValidationError({"selected_option_id": f"Invalid option '{selected_id}'. Option does not belong to this question."})


def _validate_mcq_multi_answer(question, payload):
    if "selected_option_ids" not in payload:
        raise ValidationError({"selected_option_ids": "Field 'selected_option_ids' is required for multiple-select questions."})
    selected_ids = payload.get("selected_option_ids")
    if not isinstance(selected_ids, list):
        raise ValidationError({"selected_option_ids": "selected_option_ids must be a list of option IDs."})

    options = question.type_config.get("options", [])
    valid_ids = {opt.get("id") for opt in options if isinstance(opt, dict) and "id" in opt}

    if len(selected_ids) > len(valid_ids):
        raise ValidationError({"selected_option_ids": "Cannot select more options than are available."})

    # Duplicate ID check
    if len(selected_ids) != len(set(selected_ids)):
        raise ValidationError({"selected_option_ids": "Duplicate option IDs are not allowed."})

    for opt_id in selected_ids:
        if not isinstance(opt_id, str):
            raise ValidationError({"selected_option_ids": "Each option ID must be a string."})
        if opt_id not in valid_ids:
            raise ValidationError({"selected_option_ids": f"Invalid option '{opt_id}'. Option does not belong to this question."})


def _validate_true_false_answer(question, payload):
    if "selected_boolean" not in payload:
        raise ValidationError({"selected_boolean": "Field 'selected_boolean' is required for True/False questions."})
    val = payload.get("selected_boolean")
    if type(val) is not bool:
        raise ValidationError({"selected_boolean": "selected_boolean must be a boolean (true or false)."})


def _validate_fill_blank_answer(question, payload):
    if "answers" not in payload:
        raise ValidationError({"answers": "Field 'answers' is required for Fill in the Blank questions."})
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        raise ValidationError({"answers": "'answers' must be a JSON dictionary mapping blank IDs to text."})

    blanks = question.type_config.get("blanks", [])
    valid_blank_ids = {b.get("id") for b in blanks if isinstance(b, dict) and "id" in b}

    total_len = 0
    for blank_id, ans_text in answers.items():
        if blank_id not in valid_blank_ids:
            raise ValidationError({"answers": f"Unknown blank ID '{blank_id}'. Blank does not exist on this question."})
        if not isinstance(ans_text, str):
            raise ValidationError({"answers": f"Answer for blank '{blank_id}' must be a string."})
        if len(ans_text) > 500:
            raise ValidationError({"answers": f"Answer for blank '{blank_id}' exceeds maximum length of 500 characters."})
        total_len += len(ans_text)

    if total_len > 5000:
        raise ValidationError({"answers": "Total length of blank answers exceeds maximum limit (5,000 characters)."})


def _validate_short_answer(question, payload):
    if "text_answer" not in payload:
        raise ValidationError({"text_answer": "Field 'text_answer' is required for short answer questions."})
    text = payload.get("text_answer")
    if not isinstance(text, str):
        raise ValidationError({"text_answer": "text_answer must be a string."})
    if len(text) > 1000:
        raise ValidationError({"text_answer": "text_answer cannot exceed 1,000 characters."})


def _validate_long_answer(question, payload):
    if "text_answer" not in payload:
        raise ValidationError({"text_answer": "Field 'text_answer' is required for long answer questions."})
    text = payload.get("text_answer")
    if not isinstance(text, str):
        raise ValidationError({"text_answer": "text_answer must be a string."})
    if len(text) > 20000:
        raise ValidationError({"text_answer": "text_answer cannot exceed 20,000 characters."})


def _validate_numerical_answer(question, payload):
    if "numerical_value" not in payload:
        raise ValidationError({"numerical_value": "Field 'numerical_value' is required for numerical questions."})
    val = payload.get("numerical_value")
    if val is None or type(val) is bool:
        raise ValidationError({"numerical_value": "numerical_value must be a finite number."})
    try:
        num = float(val)
    except (ValueError, TypeError):
        raise ValidationError({"numerical_value": "numerical_value must be a valid number."})
    if math.isnan(num) or math.isinf(num):
        raise ValidationError({"numerical_value": "numerical_value must be a finite number (rejects NaN, Infinity)."})


def _validate_coding_answer(question, payload):
    if "language" not in payload:
        raise ValidationError({"language": "Field 'language' is required for coding questions."})

    has_code = "code" in payload and payload.get("code") is not None
    has_files = "files" in payload and isinstance(payload.get("files"), dict)

    if not has_code and not has_files:
        raise ValidationError({"code": "Field 'code' or 'files' is required for coding questions."})

    lang = payload.get("language")
    if not isinstance(lang, str) or not lang.strip():
        raise ValidationError({"language": "language must be a non-empty string."})

    if has_code:
        code = payload.get("code")
        if not isinstance(code, str):
            raise ValidationError({"code": "code must be a string."})
        if len(code) > 1048576:
            raise ValidationError({"code": "code exceeds maximum size of 1 MB."})

    if has_files:
        from exams.scaffold import sanitize_relative_path, DEFAULT_CONSTRAINTS
        files_dict = payload.get("files")
        constraints = {**DEFAULT_CONSTRAINTS, **(question.type_config.get("submission_constraints") or {})}
        if len(files_dict) > constraints["max_files"]:
            raise ValidationError({"files": f"Project exceeds maximum number of files ({constraints['max_files']})."})
        total_bytes = 0
        for fpath, fcontent in files_dict.items():
            clean_p = sanitize_relative_path(fpath, constraints)
            if not isinstance(fcontent, str):
                raise ValidationError({"files": f"Content for '{clean_p}' must be a string."})
            f_size = len(fcontent.encode("utf-8"))
            if f_size > constraints["max_file_size_bytes"]:
                raise ValidationError({"files": f"File '{clean_p}' exceeds limit of {constraints['max_file_size_bytes']} bytes."})
            total_bytes += f_size
        if total_bytes > constraints["max_total_size_bytes"]:
            raise ValidationError({"files": f"Total project size exceeds limit of {constraints['max_total_size_bytes']} bytes."})


    # Determine permitted languages
    allowed = question.allowed_languages
    if not allowed and question.exam:
        allowed = question.exam.allowed_languages
    if not allowed:
        allowed = [
            "python", "python3", "cpp", "cpp17", "c", "java",
            "javascript", "js", "go", "golang", "rust", "rs",
            "csharp", "cs", "kotlin", "kt", "typescript", "ts",
            "r", "php", "sql", "mysql", "django", "django_app",
        ]

    # Normalize aliases when checking allowed
    alias_map = {
        "python": "python3", "python3": "python",
        "cpp": "cpp17", "cpp17": "cpp",
        "javascript": "js", "js": "javascript",
        "go": "golang", "golang": "go",
        "rust": "rs", "rs": "rust",
        "csharp": "cs", "cs": "csharp",
        "kotlin": "kt", "kt": "kotlin",
        "typescript": "ts", "ts": "typescript",
        "sql": "mysql", "mysql": "sql",
        "django": "django_app", "django_app": "django",
    }
    is_allowed = (lang in allowed) or (alias_map.get(lang) in allowed)
    if not is_allowed:
        raise ValidationError({"language": f"Language '{lang}' is not permitted for this question. Allowed: {allowed}"})
