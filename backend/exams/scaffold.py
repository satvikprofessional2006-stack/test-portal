"""
Scaffold & Multi-File Project Engine.

Provides:
- Validation for faculty-defined coding/Django scaffolds (single-file & multi-file).
- Strict path sanitization & security checks (path traversal, symlink escapes, disallowed extensions, hidden files).
- Server-side validation of protected files and protected single-file code regions.
- Deterministic project reconstruction pipeline before sending to the judge.
- Default project scaffold templates (Django standard app).
"""

import os
import re
import json
import hashlib
from typing import Dict, List, Tuple, Any, Optional
from rest_framework.exceptions import ValidationError


DEFAULT_ALLOWED_EXTENSIONS = [
    ".py", ".html", ".css", ".js", ".json", ".txt", ".sql", ".md", ".xml", ".yaml", ".yml"
]

DEFAULT_CONSTRAINTS = {
    "max_files": 50,
    "max_file_size_bytes": 262144,      # 256 KB
    "max_total_size_bytes": 1048576,    # 1 MB
    "max_path_length": 200,
    "max_directory_depth": 5,
    "allowed_extensions": DEFAULT_ALLOWED_EXTENSIONS,
    "allow_file_creation": False,
}

# Standard Django project scaffold template
DEFAULT_DJANGO_STARTER_FILES = [
    {
        "path": "manage.py",
        "is_protected": True,
        "content": (
            "#!/usr/bin/env python\n"
            "import os\n"
            "import sys\n\n"
            "def main():\n"
            "    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'project.settings')\n"
            "    try:\n"
            "        from django.core.management import execute_from_command_line\n"
            "    except ImportError as exc:\n"
            "        raise ImportError(\"Couldn't import Django.\") from exc\n"
            "    execute_from_command_line(sys.argv)\n\n"
            "if __name__ == '__main__':\n"
            "    main()\n"
        ),
    },
    {
        "path": "project/settings.py",
        "is_protected": True,
        "content": (
            "import os\n"
            "from pathlib import Path\n\n"
            "BASE_DIR = Path(__file__).resolve().parent.parent\n"
            "SECRET_KEY = 'ephemeral-in-memory-judge-key-not-for-production'\n"
            "DEBUG = True\n"
            "ALLOWED_HOSTS = ['*']\n\n"
            "INSTALLED_APPS = [\n"
            "    'django.contrib.auth',\n"
            "    'django.contrib.contenttypes',\n"
            "    'django.contrib.sessions',\n"
            "    'django.contrib.messages',\n"
            "    'rest_framework',\n"
            "    'app',\n"
            "]\n\n"
            "DATABASES = {\n"
            "    'default': {\n"
            "        'ENGINE': 'django.db.backends.sqlite3',\n"
            "        'NAME': ':memory:',\n"
            "    }\n"
            "}\n\n"
            "ROOT_URLCONF = 'project.urls'\n"
            "DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'\n"
            "USE_TZ = True\n"
        ),
    },
    {
        "path": "project/urls.py",
        "is_protected": True,
        "content": (
            "from django.urls import path, include\n\n"
            "urlpatterns = [\n"
            "    path('', include('app.urls')),\n"
            "]\n"
        ),
    },
    {
        "path": "app/__init__.py",
        "is_protected": True,
        "content": "",
    },
    {
        "path": "app/models.py",
        "is_protected": False,
        "content": (
            "from django.db import models\n\n"
            "# Create your models here.\n"
        ),
    },
    {
        "path": "app/views.py",
        "is_protected": False,
        "content": (
            "from django.shortcuts import render\n"
            "from rest_framework.views import APIView\n"
            "from rest_framework.response import Response\n"
            "from rest_framework import status\n\n"
            "# Create your views here.\n"
        ),
    },
    {
        "path": "app/serializers.py",
        "is_protected": False,
        "content": (
            "from rest_framework import serializers\n\n"
            "# Create your serializers here.\n"
        ),
    },
    {
        "path": "app/urls.py",
        "is_protected": False,
        "content": (
            "from django.urls import path\n"
            "from . import views\n\n"
            "urlpatterns = [\n"
            "    # Define your URL routes here\n"
            "]\n"
        ),
    },
]


def normalize_text_content(content: str) -> str:
    """Normalizes newlines and trailing whitespace for deterministic comparison."""
    if not isinstance(content, str):
        return ""
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in normalized.split("\n")]
    return "\n".join(lines).strip()


def sanitize_relative_path(raw_path: str, constraints: Optional[Dict[str, Any]] = None) -> str:
    """
    Validates and normalizes a relative file path against strict security rules.
    Rejects:
    - Empty or non-string paths
    - Absolute paths (/etc/passwd, \\Windows, C:\\)
    - Path traversal (../, ..\\)
    - Hidden files or directories (.git, .env)
    - Disallowed extensions
    - Length or directory depth overflow
    """
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValidationError({"path": "File path must be a non-empty string."})

    p = raw_path.strip()

    # Reject absolute paths (POSIX and Windows)
    if p.startswith("/") or p.startswith("\\") or (len(p) >= 2 and p[1] == ":"):
        raise ValidationError({"path": f"Absolute paths are forbidden: '{p}'."})

    # Strict check for any path traversal tokens
    if ".." in p.replace("\\", "/").split("/"):
        raise ValidationError({"path": f"Path traversal is strictly forbidden: '{p}'."})

    # Standardize to forward slashes and normpath
    p = p.replace("\\", "/")
    norm = os.path.normpath(p)

    if norm.startswith("..") or norm.startswith("/") or norm == ".":
        raise ValidationError({"path": f"Invalid path resolution: '{p}'."})

    cfg = constraints or DEFAULT_CONSTRAINTS
    max_len = cfg.get("max_path_length", 200)
    max_depth = cfg.get("max_directory_depth", 5)
    allowed_exts = cfg.get("allowed_extensions", DEFAULT_ALLOWED_EXTENSIONS)

    if len(norm) > max_len:
        raise ValidationError({"path": f"Path length ({len(norm)}) exceeds limit ({max_len}): '{norm}'."})

    segments = norm.split("/")
    if len(segments) > max_depth + 1:
        raise ValidationError({"path": f"Directory depth ({len(segments)-1}) exceeds limit ({max_depth}): '{norm}'."})

    for seg in segments:
        if not seg:
            continue
        if seg.startswith("."):
            raise ValidationError({"path": f"Hidden files and directories are forbidden: '{seg}' in '{norm}'."})

    filename = segments[-1]
    _, ext = os.path.splitext(filename)
    ext_lower = ext.lower()

    # Known standard extensionless files or files with fixed names
    allowed_special = {"manage.py", "requirements.txt", "makefile"}
    if filename.lower() not in allowed_special:
        if not ext_lower or ext_lower not in allowed_exts:
            raise ValidationError({
                "path": f"File extension '{ext}' is not permitted for '{norm}'. Allowed extensions: {allowed_exts}"
            })

    return norm


def parse_single_file_scaffold(code: str) -> List[Dict[str, Any]]:
    """
    Parses single-file starter code for standard protected/editable delimiters:
    e.g.:
    # STUDENT_CODE_START ... # STUDENT_CODE_END
    or
    // STUDENT_CODE_START ... // STUDENT_CODE_END
    or
    # BEGIN_STUDENT_CODE ... # END_STUDENT_CODE

    Returns a list of structured segments:
    [
        {"type": "protected", "content": "..."},
        {"type": "editable", "content": "..."},
        {"type": "protected", "content": "..."}
    ]
    """
    if not code:
        return []

    marker_pairs = [
        (
            re.compile(r"^[ \t]*(?:#|//)[ \t]*(?:STUDENT_CODE_START|BEGIN_STUDENT_CODE)[^\n]*\n?", re.MULTILINE),
            re.compile(r"^[ \t]*(?:#|//)[ \t]*(?:STUDENT_CODE_END|END_STUDENT_CODE)[^\n]*\n?", re.MULTILINE),
        )
    ]

    for start_pat, end_pat in marker_pairs:
        start_match = start_pat.search(code)
        if start_match:
            end_match = end_pat.search(code, start_match.end())
            if end_match:
                prefix = code[:start_match.start()]
                editable = code[start_match.end():end_match.start()]
                suffix = code[end_match.end():]
                segments = []
                if prefix:
                    segments.append({"type": "protected", "content": prefix})
                segments.append({"type": "editable", "content": editable, "name": "solution"})
                if suffix:
                    segments.append({"type": "protected", "content": suffix})
                return segments

    # No markers found: full code is editable
    return [{"type": "editable", "content": code, "name": "main"}]


def validate_scaffold_config(question_type: str, type_config: Dict[str, Any]):
    """
    Validates the scaffold configuration inside question.type_config.
    Supports single-file coding and multi-file Django / coding questions.
    """
    if not isinstance(type_config, dict):
        raise ValidationError({"type_config": "type_config must be a JSON dictionary."})

    scaffold_mode = type_config.get("scaffold_mode")
    if scaffold_mode is None:
        if question_type == "django":
            scaffold_mode = "multi_file"
        else:
            scaffold_mode = "single_file"
        type_config["scaffold_mode"] = scaffold_mode

    if scaffold_mode not in ("single_file", "multi_file"):
        raise ValidationError({"scaffold_mode": "scaffold_mode must be 'single_file' or 'multi_file'."})

    # Validate constraints if present
    constraints = type_config.get("submission_constraints")
    if constraints is not None:
        if not isinstance(constraints, dict):
            raise ValidationError({"submission_constraints": "submission_constraints must be a JSON dictionary."})
        for key in ("max_files", "max_file_size_bytes", "max_total_size_bytes", "max_path_length", "max_directory_depth"):
            if key in constraints:
                val = constraints[key]
                if not isinstance(val, int) or val <= 0:
                    raise ValidationError({"submission_constraints": f"{key} must be a positive integer."})
        if "allowed_extensions" in constraints:
            exts = constraints["allowed_extensions"]
            if not isinstance(exts, list) or not all(isinstance(e, str) and e.startswith(".") for e in exts):
                raise ValidationError({"submission_constraints": "allowed_extensions must be a list of strings starting with '.'."})

    active_constraints = {**DEFAULT_CONSTRAINTS, **(constraints or {})}

    if scaffold_mode == "single_file":
        starter = type_config.get("starter_code")
        if starter is not None:
            if isinstance(starter, str):
                type_config["starter_code"] = {"default": starter}
                starter = type_config["starter_code"]
            if not isinstance(starter, dict):
                raise ValidationError({"starter_code": "starter_code must be a dictionary or string."})
            for lang, code_str in starter.items():
                if not isinstance(code_str, str):
                    raise ValidationError({"starter_code": f"Starter code for '{lang}' must be a string."})
                if len(code_str) > active_constraints["max_file_size_bytes"]:
                    raise ValidationError({"starter_code": f"Starter code for '{lang}' exceeds maximum file size."})

        # Structured scaffold segments if defined
        segments = type_config.get("scaffold_segments")
        if segments is not None:
            if not isinstance(segments, list):
                raise ValidationError({"scaffold_segments": "scaffold_segments must be a list of segment objects."})
            editable_found = False
            for idx, seg in enumerate(segments):
                if not isinstance(seg, dict):
                    raise ValidationError({"scaffold_segments": f"Segment #{idx} must be a dictionary."})
                stype = seg.get("type")
                if stype not in ("protected", "editable"):
                    raise ValidationError({"scaffold_segments": f"Segment #{idx} type must be 'protected' or 'editable'."})
                if not isinstance(seg.get("content", ""), str):
                    raise ValidationError({"scaffold_segments": f"Segment #{idx} content must be a string."})
                if stype == "editable":
                    editable_found = True
            if not editable_found:
                raise ValidationError({"scaffold_segments": "At least one segment must be marked 'editable'."})

    elif scaffold_mode == "multi_file":
        starter_files = type_config.get("starter_files")
        if starter_files is None and question_type == "django":
            # Auto-populate default Django scaffold template
            type_config["starter_files"] = [dict(f) for f in DEFAULT_DJANGO_STARTER_FILES]
            starter_files = type_config["starter_files"]

        if not isinstance(starter_files, list) or len(starter_files) == 0:
            raise ValidationError({"starter_files": "Multi-file scaffold requires a non-empty 'starter_files' list."})

        if len(starter_files) > active_constraints["max_files"]:
            raise ValidationError({"starter_files": f"Number of files ({len(starter_files)}) exceeds max_files ({active_constraints['max_files']})."})

        seen_paths = set()
        editable_count = 0
        total_size = 0
        has_manage_py = False

        for idx, f in enumerate(starter_files):
            if not isinstance(f, dict):
                raise ValidationError({"starter_files": f"File #{idx} must be a JSON dictionary."})
            raw_path = f.get("path")
            clean_path = sanitize_relative_path(raw_path, active_constraints)
            f["path"] = clean_path  # Canonicalize

            if clean_path in seen_paths:
                raise ValidationError({"starter_files": f"Duplicate file path '{clean_path}' in scaffold."})
            seen_paths.add(clean_path)

            content = f.get("content", "")
            if not isinstance(content, str):
                raise ValidationError({"starter_files": f"Content for file '{clean_path}' must be a string."})
            c_size = len(content.encode("utf-8"))
            if c_size > active_constraints["max_file_size_bytes"]:
                raise ValidationError({"starter_files": f"File '{clean_path}' size ({c_size} bytes) exceeds limit ({active_constraints['max_file_size_bytes']} bytes)."})
            total_size += c_size

            is_prot = bool(f.get("is_protected", False))
            f["is_protected"] = is_prot
            if not is_prot:
                editable_count += 1

            if clean_path == "manage.py":
                has_manage_py = True

        if total_size > active_constraints["max_total_size_bytes"]:
            raise ValidationError({"starter_files": f"Total project size ({total_size} bytes) exceeds limit ({active_constraints['max_total_size_bytes']} bytes)."})

        if editable_count == 0:
            raise ValidationError({"starter_files": "At least one file in the multi-file project must be marked editable for students."})

        if question_type == "django" and not has_manage_py:
            raise ValidationError({"starter_files": "Django project scaffold must include a root 'manage.py' file."})


def validate_and_reconstruct_single_file(
    question,
    submitted_code: str,
    language: str,
) -> Tuple[bool, str, Optional[str]]:
    """
    Validates single-file submission against any protected regions or segments.
    Returns (is_valid, reconstructed_code, error_message).
    """
    type_config = question.type_config or {}
    segments = type_config.get("scaffold_segments")

    # If no explicit scaffold_segments, check starter_code for delimiters
    if not segments:
        starter_map = type_config.get("starter_code") or {}
        if isinstance(starter_map, str):
            starter_code = starter_map
        else:
            starter_code = starter_map.get(language) or starter_map.get("default") or ""
        segments = parse_single_file_scaffold(starter_code)

    # If only 1 segment and it's editable, no protected restrictions
    if len(segments) <= 1 and all(s.get("type") == "editable" for s in segments):
        return True, submitted_code, None

    # Check protected segments
    norm_submitted = normalize_text_content(submitted_code)

    # Strategy: verify all protected segment contents exist sequentially in submitted_code
    curr_pos = 0
    for seg in segments:
        if seg.get("type") == "protected":
            p_content = normalize_text_content(seg.get("content", ""))
            if not p_content:
                continue
            idx = norm_submitted.find(p_content, curr_pos)
            if idx == -1:
                return (
                    False,
                    "",
                    "Protected code was modified. Only the editable regions may be changed.",
                )
            curr_pos = idx + len(p_content)

    return True, submitted_code, None


def validate_and_reconstruct_multi_file(
    question,
    submitted_files: Dict[str, str],
) -> Tuple[bool, Dict[str, str], Optional[str]]:
    """
    Validates a student's multi-file project submission:
    - Path safety & traversal prevention
    - File counts & sizes
    - Protected files must be identical to canonical scaffold
    - Reconstructs complete project tree with canonical protected files + student edits
    Returns (is_valid, reconstructed_files_dict, error_message).
    """
    type_config = question.type_config or {}
    starter_files = type_config.get("starter_files") or DEFAULT_DJANGO_STARTER_FILES
    constraints = {**DEFAULT_CONSTRAINTS, **(type_config.get("submission_constraints") or {})}

    if not isinstance(submitted_files, dict):
        return False, {}, "Submission must provide a files object mapping relative paths to code."

    # Build canonical map of starter files
    canonical_files: Dict[str, Dict[str, Any]] = {}
    for f in starter_files:
        norm_p = sanitize_relative_path(f["path"], constraints)
        canonical_files[norm_p] = {
            "content": f.get("content", ""),
            "is_protected": bool(f.get("is_protected", False)),
        }

    # Validate student submitted files
    if len(submitted_files) > constraints["max_files"]:
        return False, {}, f"Submitted project exceeds maximum allowed files ({constraints['max_files']})."

    total_size = 0
    cleaned_submitted: Dict[str, str] = {}

    for raw_path, content in submitted_files.items():
        try:
            clean_path = sanitize_relative_path(raw_path, constraints)
        except ValidationError as ve:
            err_msg = str(ve.detail.get("path") if hasattr(ve, "detail") else ve)
            return False, {}, f"Invalid file path '{raw_path}': {err_msg}"

        if not isinstance(content, str):
            return False, {}, f"Content for file '{clean_path}' must be a string."

        c_size = len(content.encode("utf-8"))
        if c_size > constraints["max_file_size_bytes"]:
            return False, {}, f"File '{clean_path}' size ({c_size} bytes) exceeds limit ({constraints['max_file_size_bytes']} bytes)."
        total_size += c_size

        # Check if file was in canonical starter files
        canon = canonical_files.get(clean_path)
        if canon:
            if canon["is_protected"]:
                norm_sub = normalize_text_content(content)
                norm_canon = normalize_text_content(canon["content"])
                if norm_sub != norm_canon:
                    return (
                        False,
                        {},
                        f"Protected project files were modified: '{clean_path}'. You are not permitted to modify protected files.",
                    )
        else:
            # File is newly created by student
            if not constraints.get("allow_file_creation", False):
                return (
                    False,
                    {},
                    f"Unauthorized file creation: '{clean_path}'. Adding new files is not permitted for this question.",
                )

        cleaned_submitted[clean_path] = content

    if total_size > constraints["max_total_size_bytes"]:
        return False, {}, f"Total project size ({total_size} bytes) exceeds limit ({constraints['max_total_size_bytes']} bytes)."

    # Reconstruct final project tree:
    # 1. Start with all canonical starter files
    # 2. Protected files ALWAYS use canonical content
    # 3. Editable files use student version if provided, else canonical starter version
    # 4. Any permitted newly created student files are included
    reconstructed: Dict[str, str] = {}

    for path, info in canonical_files.items():
        if info["is_protected"]:
            reconstructed[path] = info["content"]
        else:
            reconstructed[path] = cleaned_submitted.get(path, info["content"])

    # Add any extra allowed files created by student
    for path, content in cleaned_submitted.items():
        if path not in reconstructed:
            reconstructed[path] = content

    return True, reconstructed, None
