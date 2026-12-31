"""
Modular validators and student sanitizers for Universal Question Engine.
Supports all 8 question types:
1. mcq_single
2. mcq_multi
3. true_false
4. fill_blank
5. short_answer
6. long_answer
7. numerical
8. coding
"""

import copy
import math
import re
from decimal import Decimal
from rest_framework.exceptions import ValidationError


def _parse_finite_number(val, field_name):
    """
    Validates and returns a finite float.
    Rejects booleans, NaN, Infinity, -Infinity, and non-numeric values.
    """
    if val is None:
        raise ValidationError({field_name: f"{field_name} is required."})
    if type(val) is bool:
        raise ValidationError({field_name: f"{field_name} must be a number, not boolean."})
    try:
        num = float(val)
    except (ValueError, TypeError):
        raise ValidationError({field_name: f"{field_name} must be a valid number."})
    if math.isnan(num) or math.isinf(num):
        raise ValidationError({field_name: f"{field_name} must be a finite number (rejects NaN, Infinity)."})
    return num


def validate_mcq_single_config(config):
    """
    MCQ Single Choice:
    - Minimum 2 options
    - Unique option IDs
    - Non-empty option text
    - EXACTLY 1 correct option
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    options = config.get("options")
    if not isinstance(options, list):
        raise ValidationError({"options": "MCQ configuration must contain an 'options' list."})
    if len(options) < 2:
        raise ValidationError({"options": "MCQ questions require at least 2 options."})

    seen_ids = set()
    correct_count = 0
    for idx, opt in enumerate(options):
        if not isinstance(opt, dict):
            raise ValidationError({"options": f"Option at index {idx} must be a JSON object."})
        opt_id = opt.get("id")
        if not opt_id or not isinstance(opt_id, str) or not opt_id.strip():
            raise ValidationError({"options": f"Option at index {idx} must have a non-empty string 'id'."})
        opt_id = opt_id.strip()
        if opt_id in seen_ids:
            raise ValidationError({"options": f"Duplicate option ID '{opt_id}' found."})
        seen_ids.add(opt_id)

        opt_text = opt.get("text")
        if not isinstance(opt_text, str) or not opt_text.strip():
            raise ValidationError({"options": f"Option '{opt_id}' must have non-empty 'text'."})
        if len(opt_text) > 10000:
            raise ValidationError({"options": f"Option '{opt_id}' text exceeds 10,000 characters."})

        is_correct = opt.get("is_correct")
        if type(is_correct) is not bool:
            raise ValidationError({"options": f"Option '{opt_id}' 'is_correct' must be a boolean."})
        if is_correct:
            correct_count += 1

    if correct_count != 1:
        raise ValidationError({"options": f"MCQ requires exactly 1 correct option, found {correct_count}."})


def validate_mcq_multi_config(config):
    """
    MCQ Multiple Select:
    - Minimum 2 options
    - At least 1 correct option
    - Unique option IDs
    - Valid option text
    - Supported scoring strategy: all_or_nothing, proportional
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    options = config.get("options")
    if not isinstance(options, list):
        raise ValidationError({"options": "Multiple Select configuration must contain an 'options' list."})
    if len(options) < 2:
        raise ValidationError({"options": "Multiple Select questions require at least 2 options."})

    seen_ids = set()
    correct_count = 0
    for idx, opt in enumerate(options):
        if not isinstance(opt, dict):
            raise ValidationError({"options": f"Option at index {idx} must be a JSON object."})
        opt_id = opt.get("id")
        if not opt_id or not isinstance(opt_id, str) or not opt_id.strip():
            raise ValidationError({"options": f"Option at index {idx} must have a non-empty string 'id'."})
        opt_id = opt_id.strip()
        if opt_id in seen_ids:
            raise ValidationError({"options": f"Duplicate option ID '{opt_id}' found."})
        seen_ids.add(opt_id)

        opt_text = opt.get("text")
        if not isinstance(opt_text, str) or not opt_text.strip():
            raise ValidationError({"options": f"Option '{opt_id}' must have non-empty 'text'."})
        if len(opt_text) > 10000:
            raise ValidationError({"options": f"Option '{opt_id}' text exceeds 10,000 characters."})

        is_correct = opt.get("is_correct")
        if type(is_correct) is not bool:
            raise ValidationError({"options": f"Option '{opt_id}' 'is_correct' must be a boolean."})
        if is_correct:
            correct_count += 1

    if correct_count < 1:
        raise ValidationError({"options": "Multiple Select questions require at least 1 correct option."})

    scoring_strategy = config.get("scoring_strategy", "all_or_nothing")
    if scoring_strategy not in ["all_or_nothing", "proportional"]:
        raise ValidationError(
            {"scoring_strategy": f"Invalid scoring_strategy '{scoring_strategy}'. Must be 'all_or_nothing' or 'proportional'."}
        )


def validate_true_false_config(config):
    """
    True / False:
    - correct_answer must be boolean
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    if "correct_answer" not in config:
        raise ValidationError({"correct_answer": "True/False questions require 'correct_answer' in type_config."})
    ans = config.get("correct_answer")
    if type(ans) is not bool:
        raise ValidationError({"correct_answer": "'correct_answer' must be a boolean (true or false)."})


def validate_fill_blank_config(config):
    """
    Fill in the Blank:
    - At least one blank
    - Unique blank IDs
    - At least one accepted answer per blank
    - Bounded string lengths
    - Valid normalization settings
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    blanks = config.get("blanks")
    if not isinstance(blanks, list):
        raise ValidationError({"blanks": "Fill in the Blank questions require a 'blanks' list in type_config."})
    if len(blanks) < 1:
        raise ValidationError({"blanks": "Fill in the Blank questions require at least one blank."})

    seen_ids = set()
    for idx, blank in enumerate(blanks):
        if not isinstance(blank, dict):
            raise ValidationError({"blanks": f"Blank at index {idx} must be a JSON object."})
        blank_id = blank.get("id")
        if not blank_id or not isinstance(blank_id, str) or not blank_id.strip():
            raise ValidationError({"blanks": f"Blank at index {idx} must have a non-empty string 'id'."})
        blank_id = blank_id.strip()
        if blank_id in seen_ids:
            raise ValidationError({"blanks": f"Duplicate blank ID '{blank_id}' found."})
        seen_ids.add(blank_id)

        accepted_answers = blank.get("accepted_answers")
        if not isinstance(accepted_answers, list) or len(accepted_answers) == 0:
            raise ValidationError({"blanks": f"Blank '{blank_id}' must have at least one accepted answer."})
        for a_idx, ans in enumerate(accepted_answers):
            if not isinstance(ans, str) or not ans.strip():
                raise ValidationError({"blanks": f"Blank '{blank_id}' accepted answer #{a_idx+1} must be a non-empty string."})
            if len(ans) > 500:
                raise ValidationError({"blanks": f"Blank '{blank_id}' accepted answer #{a_idx+1} exceeds 500 characters."})

        if "case_sensitive" in blank and type(blank["case_sensitive"]) is not bool:
            raise ValidationError({"blanks": f"Blank '{blank_id}' 'case_sensitive' must be a boolean."})
        if "ignore_whitespace" in blank and type(blank["ignore_whitespace"]) is not bool:
            raise ValidationError({"blanks": f"Blank '{blank_id}' 'ignore_whitespace' must be a boolean."})


def validate_short_answer_config(config):
    """
    Typeable / Short Answer:
    - At least one accepted answer
    - Supported match strategies: exact_normalized, regex, contains_keywords
    - Bounded answer lengths
    - Regex patterns must be valid and compilable
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    accepted = config.get("accepted_answers")
    if not isinstance(accepted, list) or len(accepted) == 0:
        raise ValidationError({"accepted_answers": "Short Answer questions require at least one accepted answer."})
    if len(accepted) > 100:
        raise ValidationError({"accepted_answers": "Short Answer questions cannot exceed 100 accepted answers."})

    match_strategy = config.get("match_strategy", "exact_normalized")
    if match_strategy not in ["exact_normalized", "regex", "contains_keywords"]:
        raise ValidationError(
            {"match_strategy": f"Invalid match_strategy '{match_strategy}'. Must be 'exact_normalized', 'regex', or 'contains_keywords'."}
        )

    for idx, ans in enumerate(accepted):
        if not isinstance(ans, str) or not ans.strip():
            raise ValidationError({"accepted_answers": f"Accepted answer #{idx+1} must be a non-empty string."})
        if len(ans) > 1000:
            raise ValidationError({"accepted_answers": f"Accepted answer #{idx+1} exceeds 1,000 characters."})
        if match_strategy == "regex":
            try:
                re.compile(ans)
            except re.error as e:
                raise ValidationError({"accepted_answers": f"Invalid regex pattern '{ans}': {str(e)}"})

    if "case_sensitive" in config and type(config["case_sensitive"]) is not bool:
        raise ValidationError({"case_sensitive": "'case_sensitive' must be a boolean."})

    if match_strategy == "contains_keywords":
        keywords = config.get("keywords")
        if keywords is not None:
            if not isinstance(keywords, list):
                raise ValidationError({"keywords": "'keywords' must be a list of strings."})
            for kw in keywords:
                if not isinstance(kw, str) or not kw.strip():
                    raise ValidationError({"keywords": "Each keyword in 'keywords' must be a non-empty string."})


def validate_long_answer_config(config):
    """
    Long Answer:
    - Optional min_words and max_words (min_words <= max_words)
    - Optional rubric_guide
    - requires_manual_grading boolean
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    min_words = config.get("min_words")
    max_words = config.get("max_words")
    if min_words is not None:
        if type(min_words) is not int or min_words < 0:
            raise ValidationError({"min_words": "min_words must be a non-negative integer."})
    if max_words is not None:
        if type(max_words) is not int or max_words < 0:
            raise ValidationError({"max_words": "max_words must be a non-negative integer."})
    if min_words is not None and max_words is not None and min_words > max_words:
        raise ValidationError({"max_words": "max_words cannot be less than min_words."})

    rubric = config.get("rubric_guide")
    if rubric is not None and not isinstance(rubric, str):
        raise ValidationError({"rubric_guide": "rubric_guide must be a string."})
    if rubric and len(rubric) > 20000:
        raise ValidationError({"rubric_guide": "rubric_guide cannot exceed 20,000 characters."})

    if "requires_manual_grading" in config and type(config["requires_manual_grading"]) is not bool:
        raise ValidationError({"requires_manual_grading": "requires_manual_grading must be a boolean."})


def validate_numerical_config(config):
    """
    Numerical:
    - correct_value must be a finite number (rejects NaN, Infinity, bool, string)
    - tolerance must be a finite number >= 0
    - tolerance_type in ['absolute', 'percentage']
    - unit optional string
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    if "correct_value" not in config:
        raise ValidationError({"correct_value": "Numerical questions require 'correct_value' in type_config."})
    _parse_finite_number(config["correct_value"], "correct_value")

    if "tolerance" not in config:
        raise ValidationError({"tolerance": "Numerical questions require 'tolerance' in type_config."})
    tol = _parse_finite_number(config["tolerance"], "tolerance")
    if tol < 0:
        raise ValidationError({"tolerance": "tolerance must be greater than or equal to 0."})

    tol_type = config.get("tolerance_type", "absolute")
    if tol_type not in ["absolute", "percentage"]:
        raise ValidationError({"tolerance_type": "tolerance_type must be either 'absolute' or 'percentage'."})

    unit = config.get("unit")
    if unit is not None and not isinstance(unit, str):
        raise ValidationError({"unit": "unit must be a string."})


def validate_coding_config(config):
    """
    Coding & SQL:
    - Scaffold configuration (single-file or multi-file)
    - Valid JSON object
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    from .scaffold import validate_scaffold_config
    validate_scaffold_config("coding", config)


def validate_django_config(config):
    """
    Django Application:
    - Multi-file project scaffold
    - Valid manage.py, settings, urls, and app structure
    - Path safety & limits
    """
    if not isinstance(config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    from .scaffold import validate_scaffold_config
    validate_scaffold_config("django", config)


VALIDATORS = {
    "mcq_single": validate_mcq_single_config,
    "mcq_multi": validate_mcq_multi_config,
    "true_false": validate_true_false_config,
    "fill_blank": validate_fill_blank_config,
    "short_answer": validate_short_answer_config,
    "long_answer": validate_long_answer_config,
    "numerical": validate_numerical_config,
    "coding": validate_coding_config,
    "sql": validate_coding_config,
    "django": validate_django_config,
}


def validate_question_config(question_type, type_config):
    """
    Canonical dispatcher for question type configuration validation.
    """
    if type_config is None:
        type_config = {}
    if not isinstance(type_config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON object."})
    validator = VALIDATORS.get(question_type)
    if not validator:
        raise ValidationError({"question_type": f"Unsupported question type '{question_type}'."})
    validator(type_config)


def sanitize_type_config_for_student(question_type, type_config):
    """
    Sanitizes type_config for student consumption.
    Strips answer keys, correct flags, accepted answers, tolerances, and rubric guides.
    """
    if not isinstance(type_config, dict):
        return {}
    clean_config = copy.deepcopy(type_config)

    if question_type in ("mcq_single", "mcq_multi"):
        clean_config.pop("correct_option", None)
        clean_config.pop("correct_options", None)
        clean_config.pop("correct_option_id", None)
        clean_config.pop("correct_option_ids", None)
        if "options" in clean_config and isinstance(clean_config["options"], list):
            for opt in clean_config["options"]:
                if isinstance(opt, dict):
                    # Strip correctness flag — students must not know which option is correct
                    opt.pop("is_correct", None)

    elif question_type == "true_false":
        # Strip the correct answer — student must not know the expected value
        clean_config.pop("correct_answer", None)

    elif question_type == "fill_blank":
        if "blanks" in clean_config and isinstance(clean_config["blanks"], list):
            for blank in clean_config["blanks"]:
                if isinstance(blank, dict):
                    # Strip accepted answers (answer keys) and grading evaluation internals
                    blank.pop("accepted_answers", None)
                    blank.pop("match_strategy", None)   # grading strategy, not needed for answering
                    blank.pop("case_sensitive", None)   # grading parameter

    elif question_type == "short_answer":
        # Strip answer keys and all grading evaluation internals
        clean_config.pop("accepted_answers", None)      # the actual correct answers / regex patterns
        clean_config.pop("keywords", None)              # keyword match list
        clean_config.pop("match_strategy", None)        # grading strategy (exact, regex, keywords)
        clean_config.pop("case_sensitive", None)        # grading parameter

    elif question_type == "long_answer":
        # Strip grading rubric — faculty/admin only
        clean_config.pop("rubric_guide", None)
        clean_config.pop("requires_manual_grading", None)  # internal flag

    elif question_type == "numerical":
        # Strip the correct numeric value and the full tolerance parameters
        clean_config.pop("correct_value", None)
        clean_config.pop("tolerance", None)
        clean_config.pop("tolerance_type", None)        # reveals evaluation logic

    elif question_type in ("coding", "sql", "django"):
        # Strip any hidden solution, private test data, or grading rubric
        clean_config.pop("hidden_solution", None)
        clean_config.pop("private_tests", None)
        clean_config.pop("solution_code", None)
        clean_config.pop("rubric_guide", None)
        # Ensure Django questions have default starter files if none provided
        if question_type == "django" and not clean_config.get("starter_files"):
            from .scaffold import DEFAULT_DJANGO_STARTER_FILES
            clean_config["starter_files"] = [dict(f) for f in DEFAULT_DJANGO_STARTER_FILES]
            clean_config["scaffold_mode"] = "multi_file"

    return clean_config


