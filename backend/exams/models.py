"""
Exam domain models.

Exam → Question → TestCase hierarchy.
ExamEnrollment ties a Student to a specific Exam.
"""

import logging
from decimal import Decimal
from django.db import models
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator

logger = logging.getLogger(__name__)


class QuestionType(models.TextChoices):
    """Supported question types for the universal examination engine."""
    MCQ_SINGLE = "mcq_single", "Single Choice / MCQ"
    MCQ_MULTI = "mcq_multi", "Multiple Select"
    TRUE_FALSE = "true_false", "True / False"
    FILL_BLANK = "fill_blank", "Fill in the Blank"
    SHORT_ANSWER = "short_answer", "Short Answer"
    LONG_ANSWER = "long_answer", "Long Answer"
    NUMERICAL = "numerical", "Numerical"
    CODING = "coding", "Coding"
    SQL = "sql", "SQL / Database"
    DJANGO = "django", "Django Application"


class Difficulty(models.TextChoices):
    """Cognitive difficulty level for a question."""
    EASY = "EASY", "Easy"
    MEDIUM = "MEDIUM", "Medium"
    HARD = "HARD", "Hard"


class Language(models.TextChoices):
    """Supported programming languages for code execution."""
    PYTHON3 = "python3", "Python 3"
    C = "c", "C"
    CPP17 = "cpp17", "C++17"
    JAVA = "java", "Java 17"
    JAVASCRIPT = "javascript", "JavaScript"
    GO = "go", "Go"
    RUST = "rust", "Rust"
    CSHARP = "csharp", "C#"
    KOTLIN = "kotlin", "Kotlin"
    TYPESCRIPT = "typescript", "TypeScript"
    R = "r", "R"
    PHP = "php", "PHP"
    SQL = "sql", "SQL / MySQL"
    DJANGO = "django", "Django"


class PaperStatus(models.TextChoices):
    """Lifecycle states for academic question papers."""
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted for Review"
    UNDER_REVIEW = "under_review", "Under Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"
    LOCKED = "locked", "Locked"


class QuestionPaper(models.Model):
    """
    Academic Question Paper authored by faculty or chief admin.
    Must belong to an explicit Subject and Department.
    Lifecycle: DRAFT -> SUBMITTED -> UNDER_REVIEW -> APPROVED -> LOCKED
    """
    title = models.CharField(max_length=255)
    subject = models.ForeignKey("academic.Subject", on_delete=models.PROTECT, related_name="question_papers")
    department = models.ForeignKey("academic.Department", on_delete=models.PROTECT, related_name="question_papers")
    program = models.ForeignKey("academic.Program", on_delete=models.SET_NULL, null=True, blank=True, related_name="question_papers")
    semester = models.PositiveSmallIntegerField(null=True, blank=True)
    created_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="authored_papers",
        limit_choices_to={"role__in": ["faculty", "admin"]},
    )
    status = models.CharField(
        max_length=30,
        choices=PaperStatus.choices,
        default=PaperStatus.DRAFT,
        db_index=True,
    )
    is_archived = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Archived papers are hidden from active views but remain resolvable for history and exams.",
    )
    version = models.PositiveIntegerField(default=1)
    total_marks = models.PositiveIntegerField(default=100)
    review_notes = models.TextField(blank=True)
    approved_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_papers",
        limit_choices_to={"role": "admin"},
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "exams_question_paper"
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["subject", "status"]),
            models.Index(fields=["created_by", "status"]),
            models.Index(fields=["is_archived", "status"]),
        ]

    def __str__(self):
        return f"{self.title} (v{self.version}) [{self.status}]"

    @property
    def author(self):
        """Canonical author of the question paper."""
        return self.created_by

    @property
    def is_editable(self):
        return self.status in (PaperStatus.DRAFT, PaperStatus.REJECTED)

    @property
    def is_locked(self):
        return self.status == PaperStatus.LOCKED

    def create_version_snapshot(self, user):
        """Freezes a snapshot of questions and test cases."""
        snapshot = {
            "version": self.version,
            "title": self.title,
            "total_marks": self.total_marks,
            "questions": [
                {
                    "order": q.order,
                    "title": q.title,
                    "statement": q.statement,
                    "question_type": q.question_type,
                    "type_config": q.type_config,
                    "negative_marks": str(q.negative_marks),
                    "difficulty": q.difficulty,
                    "explanation": q.explanation,
                    "input_format": q.input_format,
                    "output_format": q.output_format,
                    "constraints": q.constraints,
                    "notes": q.notes,
                    "sample_input": q.sample_input,
                    "sample_output": q.sample_output,
                    "sample_explanation": q.sample_explanation,
                    "time_limit_ms": q.time_limit_ms,
                    "memory_limit_mb": q.memory_limit_mb,
                    "marks": q.marks,
                    "allowed_languages": q.allowed_languages,
                    "test_cases": [
                        {
                            "input_data": tc.input_data,
                            "expected_output": tc.expected_output,
                            "is_hidden": tc.is_hidden,
                            "time_limit_ms": tc.time_limit_ms,
                            "memory_limit_mb": tc.memory_limit_mb,
                            "order": tc.order,
                            "explanation": tc.explanation,
                        }
                        for tc in q.test_cases.all().order_by("order")
                    ],
                }
                for q in self.questions.all().order_by("order")
            ],
        }
        return QuestionPaperVersion.objects.create(
            paper=self,
            version_number=self.version,
            status=self.status,
            snapshot=snapshot,
            created_by=user,
        )


class QuestionPaperVersion(models.Model):
    """
    Snapshot of a question paper at a specific version.
    """
    paper = models.ForeignKey(QuestionPaper, on_delete=models.CASCADE, related_name="versions")
    version_number = models.PositiveIntegerField()
    status = models.CharField(max_length=30)
    snapshot = models.JSONField(help_text="Frozen questions and test cases")
    created_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "exams_question_paper_version"
        unique_together = [("paper", "version_number")]
        ordering = ["paper", "-version_number"]

    def __str__(self):
        return f"{self.paper.title} - v{self.version_number}"


class Exam(models.Model):
    """
    An exam is a timed, scheduled set of questions.

    The backend is authoritative for start/end times.
    The frontend timer is cosmetic only — the backend validates
    submission timestamps against exam window.
    """

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    instructions = models.TextField(
        blank=True,
        help_text="Instructions shown to students before the exam begins",
    )

    # Scheduling
    scheduled_start = models.DateTimeField(db_index=True)
    scheduled_end = models.DateTimeField(db_index=True)
    duration_seconds = models.PositiveIntegerField(
        help_text="Wall-clock duration of the exam in seconds. "
                  "The student's personal timer starts when they enter the exam.",
        validators=[MinValueValidator(300)],  # minimum 5 minutes
    )

    # Language configuration
    allowed_languages = models.JSONField(
        default=list,
        help_text="List of Language enum values permitted in this exam",
    )

    # Network/access policy
    allowed_ip_ranges = models.JSONField(
        default=list,
        help_text="CIDR ranges that may access this exam. Empty = no restriction.",
    )

    passing_score = models.PositiveSmallIntegerField(
        null=True, blank=True,
        help_text="Minimum score to pass (optional, informational only)",
    )
    max_violations = models.PositiveSmallIntegerField(
        default=5,
        help_text="Maximum allowed anti-cheat violations before auto-submission and flagging",
    )
    disconnect_grace_seconds = models.PositiveIntegerField(
        default=120,
        help_text="Allowed disconnection grace period in seconds before attempt is marked DISCONNECTED or AUTO_SUBMITTED. 0 = immediate termination.",
    )
    allow_student_recovery = models.BooleanField(
        default=True,
        help_text="Allow student to resume session after disconnection if within grace window.",
    )
    require_lockdown_client = models.BooleanField(
        default=False,
        help_text="Require dedicated high-security Exam Client with active OS-level lockdown.",
    )
    early_login_minutes = models.PositiveIntegerField(
        default=30,
        help_text="Minutes prior to scheduled_start when candidates may log in and enter the exam lobby.",
    )

    # State flags
    is_published = models.BooleanField(
        default=False,
        help_text="Unpublished exams are invisible to students",
    )
    is_archived = models.BooleanField(default=False)

    # Academic hierarchy link
    question_paper = models.ForeignKey(
        QuestionPaper,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="exams",
        help_text="Academic question paper attached to this exam",
    )
    question_paper_version = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Specific approved version of the question paper",
    )
    subject = models.ForeignKey(
        "academic.Subject",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exams",
        help_text="Subject this exam belongs to",
    )

    created_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_exams",
        limit_choices_to={"role__in": ["admin", "proctor"]},
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "exams_exam"
        ordering = ["-scheduled_start"]
        indexes = [
            models.Index(fields=["scheduled_start", "scheduled_end"]),
            models.Index(fields=["is_published", "is_archived"]),
        ]

    def __str__(self):
        return self.title

    @property
    def is_active(self):
        """True if the exam window is currently open."""
        now = timezone.now()
        return self.scheduled_start <= now <= self.scheduled_end

    @property
    def login_window_start(self):
        """Timestamp from which candidates may log in and enter (default 30 min before scheduled start)."""
        import datetime
        buffer_mins = self.early_login_minutes if self.early_login_minutes is not None else 30
        return self.scheduled_start - datetime.timedelta(minutes=buffer_mins)

    @property
    def can_student_enter(self):
        """True if current time is within [login_window_start, scheduled_end]."""
        now = timezone.now()
        return self.login_window_start <= now <= self.scheduled_end

    @property
    def has_started(self):
        return timezone.now() >= self.scheduled_start

    @property
    def has_ended(self):
        return timezone.now() > self.scheduled_end

    @property
    def has_sessions(self):
        """Check if any student sessions exist for this exam."""
        return self.enrollments.filter(sessions__isnull=False).exists()

    def populate_from_paper(self, paper, version_number=None):
        """Populate exam questions and test cases from an approved question paper version snapshot."""
        from django.core.exceptions import ValidationError
        target_version = version_number or self.question_paper_version or paper.version
        self.question_paper = paper
        self.question_paper_version = target_version
        if not self.subject_id and paper.subject_id:
            self.subject = paper.subject
        self.save(update_fields=["question_paper", "question_paper_version", "subject"])

        if not self.questions.exists():
            version_snapshot = paper.versions.filter(version_number=target_version).first()
            if not version_snapshot or not version_snapshot.snapshot or "questions" not in version_snapshot.snapshot:
                raise ValidationError(
                    f"Question paper '{paper.title}' does not have any approved questions to import for version {target_version}. Please add questions to the paper and approve it first."
                )
            # Recreate questions strictly from the frozen snapshot of this version
            for q_data in version_snapshot.snapshot["questions"]:
                new_q = Question.objects.create(
                    exam=self,
                    paper=None,
                    order=q_data["order"],
                    title=q_data["title"],
                    statement=q_data.get("statement", ""),
                    question_type=q_data.get("question_type", QuestionType.CODING),
                    type_config=q_data.get("type_config", {}),
                    negative_marks=Decimal(str(q_data.get("negative_marks", "0.00"))),
                    difficulty=q_data.get("difficulty", Difficulty.MEDIUM),
                    explanation=q_data.get("explanation", ""),
                    input_format=q_data.get("input_format", ""),
                    output_format=q_data.get("output_format", ""),
                    constraints=q_data.get("constraints", ""),
                    notes=q_data.get("notes", ""),
                    sample_input=q_data.get("sample_input", ""),
                    sample_output=q_data.get("sample_output", ""),
                    sample_explanation=q_data.get("sample_explanation", ""),
                    time_limit_ms=q_data.get("time_limit_ms", 2000),
                    memory_limit_mb=q_data.get("memory_limit_mb", 256),
                    marks=q_data.get("marks", 10),
                    allowed_languages=q_data.get("allowed_languages"),
                )
                for tc_data in q_data.get("test_cases", []):
                    TestCase.objects.create(
                        question=new_q,
                        input_data=tc_data["input_data"],
                        expected_output=tc_data["expected_output"],
                        is_hidden=tc_data.get("is_hidden", True),
                        time_limit_ms=tc_data.get("time_limit_ms", 2000),
                        memory_limit_mb=tc_data.get("memory_limit_mb", 256),
                        order=tc_data.get("order", 1),
                        explanation=tc_data.get("explanation", ""),
                    )

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.scheduled_end <= self.scheduled_start:
            raise ValidationError("Exam end time must be after start time.")
        window_seconds = (self.scheduled_end - self.scheduled_start).total_seconds()
        if self.duration_seconds > window_seconds:
            raise ValidationError(
                "Exam duration cannot exceed the scheduled window length."
            )


class Question(models.Model):
    """
    A single programming problem within an exam or question paper.

    Questions have a defined order, marks, and display content.
    Test cases are a separate model linked here.
    """

    exam = models.ForeignKey(
        Exam,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="questions",
    )
    paper = models.ForeignKey(
        QuestionPaper,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="questions",
        help_text="Parent question paper",
    )
    order = models.PositiveSmallIntegerField(
        help_text="Display order within the exam (1-indexed)",
    )
    title = models.CharField(max_length=255)

    # Problem statement parts (stored separately for structured rendering)
    statement = models.TextField(help_text="Problem statement (supports Markdown)")
    input_format = models.TextField(blank=True)
    output_format = models.TextField(blank=True)
    constraints = models.TextField(blank=True)
    notes = models.TextField(blank=True)

    # Sample I/O shown to the student
    sample_input = models.TextField(blank=True)
    sample_output = models.TextField(blank=True)
    sample_explanation = models.TextField(blank=True)

    # Execution limits (can differ per question)
    time_limit_ms = models.PositiveIntegerField(
        default=2000,
        validators=[MinValueValidator(100), MaxValueValidator(30000)],
        help_text="Time limit in milliseconds",
    )
    memory_limit_mb = models.PositiveIntegerField(
        default=256,
        validators=[MinValueValidator(16), MaxValueValidator(1024)],
        help_text="Memory limit in megabytes",
    )

    marks = models.PositiveSmallIntegerField(default=10)
    negative_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Penalty marks deducted for an incorrect response",
    )
    question_type = models.CharField(
        max_length=32,
        choices=QuestionType.choices,
        default=QuestionType.CODING,
        db_index=True,
    )
    difficulty = models.CharField(
        max_length=16,
        choices=Difficulty.choices,
        default=Difficulty.MEDIUM,
    )
    explanation = models.TextField(
        blank=True,
        default="",
        help_text="Solution explanation or rationale shown during review",
    )
    type_config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Type-specific configuration (options, answers, tolerances, limits)",
    )

    # Per-question language override (null = use exam-level setting)
    allowed_languages = models.JSONField(
        null=True, blank=True,
        help_text="Override exam-level language list for this question. Null = use exam setting.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "exams_question"
        ordering = ["exam", "order"]
        unique_together = [("exam", "order")]

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError as DjangoValidationError
        from .validators import validate_question_config

        errors = {}
        if self.negative_marks is not None and self.marks is not None:
            neg = Decimal(str(self.negative_marks))
            pos = Decimal(str(self.marks))
            if neg < Decimal("0.00"):
                errors["negative_marks"] = "Negative marks cannot be negative."
            elif neg > pos:
                errors["negative_marks"] = f"Negative marks ({neg}) cannot exceed maximum marks ({pos})."

        try:
            validate_question_config(self.question_type, self.type_config)
        except Exception as e:
            detail = getattr(e, "detail", str(e))
            errors["type_config"] = detail

        if errors:
            raise DjangoValidationError(errors)

    def __str__(self):
        target = self.exam or self.paper
        return f"Q{self.order}: {self.title} [{target}]"


class TestCase(models.Model):
    """
    An individual test case for a question.

    Hidden test cases are not shown to students but are used for scoring.
    Visible (sample) test cases are shown in the UI.
    """

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="test_cases")
    input_data = models.TextField(help_text="stdin to feed the student's program")
    expected_output = models.TextField(help_text="Expected stdout (exact match after stripping trailing whitespace)")
    is_hidden = models.BooleanField(
        default=True,
        help_text="Hidden test cases are used for scoring but not shown to students",
    )

    # Per-test-case limit overrides (null = use question defaults)
    time_limit_ms = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Override question time limit for this specific test case",
    )
    memory_limit_mb = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Override question memory limit for this specific test case",
    )

    order = models.PositiveSmallIntegerField(
        default=0,
        help_text="Test case evaluation order (lower = first)",
    )
    explanation = models.TextField(
        blank=True,
        help_text="Admin-facing explanation of what this test case covers",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "exams_testcase"
        ordering = ["question", "order"]

    def __str__(self):
        visibility = "hidden" if self.is_hidden else "visible"
        return f"TC#{self.pk} ({visibility}) for Q#{self.question_id}"

    def effective_time_limit_ms(self):
        """Return the applicable time limit for this test case."""
        return self.time_limit_ms or self.question.time_limit_ms

    def effective_memory_limit_mb(self):
        """Return the applicable memory limit for this test case."""
        return self.memory_limit_mb or self.question.memory_limit_mb


class ExamEnrollment(models.Model):
    """
    Links a student to an exam they are permitted to sit.

    Created by admin during import; the student cannot self-enroll.
    """

    class Status(models.TextChoices):
        ENROLLED = "enrolled", "Enrolled"
        STARTED = "started", "Started"
        COMPLETED = "completed", "Completed"
        DISQUALIFIED = "disqualified", "Disqualified"

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="enrollments")
    student = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="enrollments",
        limit_choices_to={"role": "student"},
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ENROLLED)
    enrolled_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    # Final score (populated at exam end or on admin request)
    final_score = models.DecimalField(
        max_digits=7, decimal_places=2, null=True, blank=True,
    )

    class Meta:
        db_table = "exams_enrollment"
        unique_together = [("exam", "student")]
        indexes = [
            models.Index(fields=["student", "status"]),
            models.Index(fields=["exam", "status"]),
        ]

    def __str__(self):
        return f"{self.student} → {self.exam} [{self.status}]"


class ExamAssignment(models.Model):
    """
    Defines academic cohort eligibility for an Exam.
    Supports multi-branch assignments (e.g. CSE + IT).
    """
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="academic_assignments")
    department = models.ForeignKey("academic.Department", on_delete=models.CASCADE, related_name="exam_assignments")
    program = models.ForeignKey(
        "academic.Program",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="exam_assignments",
        help_text="Specific program/branch. Null = all programs in department",
    )
    semester = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Specific semester. Null = all semesters",
    )
    section = models.CharField(
        max_length=10,
        blank=True,
        help_text="Specific section (e.g. 'A'). Empty = all sections",
    )
    academic_year = models.CharField(max_length=20, default="2026-27")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "exams_academic_assignment"
        unique_together = [("exam", "department", "program", "semester", "section", "academic_year")]
        indexes = [
            models.Index(fields=["department", "program", "semester"]),
        ]

    def __str__(self):
        prog = self.program.code if self.program else "ALL_PROGRAMS"
        sem = f"Sem {self.semester}" if self.semester else "ALL_SEMS"
        sec = f"Sec {self.section}" if self.section else "ALL_SECS"
        return f"{self.exam.title} → {self.department.code} / {prog} / {sem} / {sec}"


class ReviewStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    IN_PROGRESS = "in_progress", "In Progress"
    SUBMITTED = "submitted", "Submitted"


class PaperReview(models.Model):
    """
    Faculty review on an approved QuestionPaper version.
    """
    paper = models.ForeignKey(
        QuestionPaper,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    paper_version = models.PositiveIntegerField(
        help_text="Exact QuestionPaper version being reviewed",
    )
    reviewer = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="paper_reviews",
        limit_choices_to={"role__in": ["faculty", "admin"]},
    )
    status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.IN_PROGRESS,
        db_index=True,
    )
    overall_feedback = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "exams_paper_review"
        unique_together = [("paper", "paper_version", "reviewer")]
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Review by {self.reviewer.email} on {self.paper.title} (v{self.paper_version}) [{self.status}]"


class PaperQuestionFeedback(models.Model):
    """
    Question-specific feedback attached to a specific PaperReview and Question.
    """
    review = models.ForeignKey(
        PaperReview,
        on_delete=models.CASCADE,
        related_name="question_feedbacks",
    )
    question = models.ForeignKey(
        Question,
        on_delete=models.CASCADE,
        related_name="paper_feedbacks",
    )
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "exams_paper_question_feedback"
        unique_together = [("review", "question")]
        ordering = ["question__order"]

    def __str__(self):
        return f"Feedback on Q{self.question.order} by {self.review.reviewer.email}"

