"""
Exam serializers — student-facing and admin-facing variants.

Student serializers hide hidden test cases and internal fields.
Admin serializers expose everything.
"""

from decimal import Decimal
from django.utils import timezone
from rest_framework import serializers
from .models import (
    Exam,
    Question,
    TestCase,
    ExamEnrollment,
    Language,
    QuestionPaper,
    QuestionPaperVersion,
    ExamAssignment,
    PaperStatus,
    QuestionType,
    Difficulty,
)
from .validators import validate_question_config, sanitize_type_config_for_student
from academic.models import Department, Program, Subject


# ─── Test Case ────────────────────────────────────────────────────────────────

class TestCaseAdminSerializer(serializers.ModelSerializer):
    """Full test case — for admin use only."""

    class Meta:
        model = TestCase
        fields = (
            "id", "question", "input_data", "expected_output",
            "is_hidden", "time_limit_ms", "memory_limit_mb", "order", "explanation",
        )


class TestCaseStudentSerializer(serializers.ModelSerializer):
    """
    Visible (sample) test cases only — for student exam screen.
    Hidden test cases must NEVER appear in this serializer.
    """

    class Meta:
        model = TestCase
        fields = ("id", "input_data", "expected_output", "order")


class TestCaseCreateUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestCase
        fields = (
            "id", "input_data", "expected_output",
            "is_hidden", "time_limit_ms", "memory_limit_mb", "order", "explanation",
        )


# ─── Question ─────────────────────────────────────────────────────────────────

class QuestionAdminSerializer(serializers.ModelSerializer):
    """Full question with all test cases and complete configuration — admin and faculty."""

    test_cases = TestCaseAdminSerializer(many=True, read_only=True)

    class Meta:
        model = Question
        fields = (
            "id", "exam", "paper", "order", "title", "statement",
            "question_type", "type_config", "negative_marks", "difficulty", "explanation",
            "input_format", "output_format", "constraints", "notes",
            "sample_input", "sample_output", "sample_explanation",
            "time_limit_ms", "memory_limit_mb", "marks",
            "allowed_languages", "test_cases", "created_at", "updated_at",
        )
        read_only_fields = ("created_at", "updated_at")


class QuestionStudentSerializer(serializers.ModelSerializer):
    """
    Student-facing question: full problem statement + sanitized type configuration.
    Hidden test cases, answer keys, tolerances, and rubrics are excluded at the serializer level.
    """

    sample_test_cases = serializers.SerializerMethodField()
    type_config = serializers.SerializerMethodField()

    class Meta:
        model = Question
        fields = (
            "id", "order", "title", "statement",
            "question_type", "type_config", "marks", "negative_marks", "difficulty",
            "input_format", "output_format", "constraints", "notes",
            "sample_input", "sample_output", "sample_explanation",
            "time_limit_ms", "memory_limit_mb",
            "allowed_languages", "sample_test_cases",
        )

    def get_sample_test_cases(self, obj):
        import json as _json
        qt = obj.question_type

        # Coding: standard stdin/stdout sample test cases
        if qt == QuestionType.CODING:
            visible = obj.test_cases.filter(is_hidden=False).order_by("order")
            return TestCaseStudentSerializer(visible, many=True).data

        # SQL: expose schema + expected result for visible test cases only
        if qt == "sql":
            visible = obj.test_cases.filter(is_hidden=False).order_by("order")
            result = []
            for tc in visible:
                schema_sql = ""
                seed_sql = ""
                try:
                    parsed = _json.loads(tc.input_data or "")
                    if isinstance(parsed, dict):
                        schema_sql = parsed.get("schema_sql") or ""
                        seed_sql = parsed.get("seed_sql") or ""
                except Exception:
                    pass
                result.append({
                    "id": tc.id,
                    "order": tc.order,
                    "schema_sql": schema_sql,
                    "seed_sql": seed_sql,
                    "expected_output": tc.expected_output,
                })
            return result

        # Django: no test cases shown to students (test code is private)
        return []


    def get_type_config(self, obj):
        return sanitize_type_config_for_student(obj.question_type, obj.type_config)


class QuestionCreateSerializer(serializers.ModelSerializer):
    """Admin/Faculty: create/update a question across all supported question types."""

    exam = serializers.PrimaryKeyRelatedField(
        queryset=Exam.objects.all(), required=False, allow_null=True
    )
    paper = serializers.PrimaryKeyRelatedField(
        queryset=QuestionPaper.objects.all(), required=False, allow_null=True
    )
    test_cases = TestCaseCreateUpdateSerializer(many=True, required=False)
    type_config = serializers.JSONField(required=False, default=dict)

    class Meta:
        model = Question
        fields = (
            "id", "exam", "paper", "order", "title", "statement",
            "question_type", "type_config", "negative_marks", "difficulty", "explanation",
            "input_format", "output_format", "constraints", "notes",
            "sample_input", "sample_output", "sample_explanation",
            "time_limit_ms", "memory_limit_mb", "marks", "allowed_languages",
            "test_cases",
        )
        validators = []  # Handled in validate() to support both exam-bound and paper-bound questions

    def validate(self, data):
        exam = data.get("exam") or (self.instance.exam if self.instance else None)
        paper = data.get("paper") or (self.instance.paper if self.instance else None)
        order = data.get("order") or (self.instance.order if self.instance else None)

        if not paper and "view" in self.context and hasattr(self.context["view"], "kwargs"):
            paper_id = self.context["view"].kwargs.get("paper_id")
            if paper_id:
                try:
                    paper = QuestionPaper.objects.get(pk=paper_id)
                except QuestionPaper.DoesNotExist:
                    pass

        if not exam and "view" in self.context and hasattr(self.context["view"], "kwargs"):
            exam_id = self.context["view"].kwargs.get("exam_id")
            if exam_id:
                try:
                    exam = Exam.objects.get(pk=exam_id)
                except Exam.DoesNotExist:
                    pass

        if exam and order:
            qs = Question.objects.filter(exam=exam, order=order)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"order": f"Question with order {order} already exists for this exam."}
                )

        if paper and order:
            qs = Question.objects.filter(paper=paper, order=order)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"order": f"Question with order {order} already exists for this question paper."}
                )

        # Marks and negative marks validation
        negative_marks = (
            data.get("negative_marks")
            if "negative_marks" in data
            else (self.instance.negative_marks if self.instance else Decimal("0.00"))
        )
        marks = data.get("marks") if "marks" in data else (self.instance.marks if self.instance else 10)

        if negative_marks is not None and marks is not None:
            neg = Decimal(str(negative_marks))
            pos = Decimal(str(marks))
            if neg < Decimal("0.00"):
                raise serializers.ValidationError({"negative_marks": "Negative marks cannot be negative."})
            if neg > pos:
                raise serializers.ValidationError(
                    {"negative_marks": f"Negative marks ({neg}) cannot exceed maximum marks ({pos})."}
                )

        # Type configuration validation
        question_type = (
            data.get("question_type")
            or (self.instance.question_type if self.instance else QuestionType.CODING)
        )
        type_config = (
            data.get("type_config")
            if "type_config" in data
            else (self.instance.type_config if self.instance else {})
        )
        try:
            validate_question_config(question_type, type_config)
        except serializers.ValidationError as e:
            detail = getattr(e, "detail", str(e))
            raise serializers.ValidationError({"type_config": detail})

        return data

    def create(self, validated_data):
        test_cases_data = validated_data.pop("test_cases", [])
        question = Question.objects.create(**validated_data)
        for idx, tc_data in enumerate(test_cases_data):
            if "order" not in tc_data:
                tc_data["order"] = idx + 1
            TestCase.objects.create(question=question, **tc_data)
        return question

    def update(self, instance, validated_data):
        test_cases_data = validated_data.pop("test_cases", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if test_cases_data is not None:
            instance.test_cases.all().delete()
            for idx, tc_data in enumerate(test_cases_data):
                if "order" not in tc_data:
                    tc_data["order"] = idx + 1
                TestCase.objects.create(question=instance, **tc_data)
        return instance


# ─── Exam ─────────────────────────────────────────────────────────────────────

class ExamListStudentSerializer(serializers.ModelSerializer):
    """
    Compact exam representation for the student's exam list.
    Shows only scheduling info, enrollment status, and result publication flag.
    """

    enrollment_status = serializers.SerializerMethodField()
    question_count = serializers.SerializerMethodField()
    login_window_start = serializers.DateTimeField(read_only=True)
    can_student_enter = serializers.BooleanField(read_only=True)
    # True when admin has published results for this exam (student can view their result)
    result_published = serializers.SerializerMethodField()

    class Meta:
        model = Exam
        fields = (
            "id", "title", "description",
            "scheduled_start", "scheduled_end", "duration_seconds",
            "allowed_languages", "max_violations", "is_published",
            "early_login_minutes", "login_window_start", "can_student_enter",
            "require_lockdown_client",
            "enrollment_status", "question_count", "result_published",
        )

    def get_enrollment_status(self, obj):
        request = self.context.get("request")
        if not request:
            return None
        try:
            enr = obj.enrollments.get(student=request.user)
            return enr.status
        except Exception:
            return None

    def get_question_count(self, obj):
        return obj.questions.count()

    def get_result_published(self, obj):
        """Returns True only when ExamResultLock.is_published == True."""
        try:
            return bool(obj.result_lock.is_published)
        except Exception:
            return False


class ExamDetailStudentSerializer(serializers.ModelSerializer):
    """
    Full exam detail for active exam screen — includes all questions
    (without hidden test cases). Questions are unlocked once scheduled_start arrives.
    """

    questions = serializers.SerializerMethodField()
    enrollment_status = serializers.SerializerMethodField()
    login_window_start = serializers.DateTimeField(read_only=True)
    can_student_enter = serializers.BooleanField(read_only=True)
    questions_unlocked = serializers.SerializerMethodField()

    class Meta:
        model = Exam
        fields = (
            "id", "title", "instructions",
            "scheduled_start", "scheduled_end", "duration_seconds",
            "allowed_languages", "max_violations",
            "early_login_minutes", "login_window_start", "can_student_enter", "questions_unlocked",
            "disconnect_grace_seconds", "allow_student_recovery", "require_lockdown_client",
            "questions", "enrollment_status",
        )

    def get_questions_unlocked(self, obj):
        return obj.has_started

    def get_questions(self, obj):
        # Do not expose questions before scheduled start time
        if not obj.has_started:
            return []
        return QuestionStudentSerializer(obj.questions.all(), many=True).data

    def get_enrollment_status(self, obj):
        request = self.context.get("request")
        if not request:
            return None
        try:
            enr = obj.enrollments.get(student=request.user)
            return enr.status
        except Exception:
            return None


class ExamAdminSerializer(serializers.ModelSerializer):
    """Admin: full exam with question count, academic assignments, and enrollment stats."""

    questions = QuestionAdminSerializer(many=True, read_only=True)
    academic_assignments = serializers.SerializerMethodField()
    enrollment_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    login_window_start = serializers.DateTimeField(read_only=True)
    can_student_enter = serializers.BooleanField(read_only=True)
    status = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()

    class Meta:
        model = Exam
        fields = (
            "id", "title", "description", "instructions",
            "scheduled_start", "scheduled_end", "duration_seconds",
            "allowed_languages", "allowed_ip_ranges", "passing_score",
            "max_violations", "disconnect_grace_seconds", "allow_student_recovery", "require_lockdown_client",
            "early_login_minutes", "login_window_start", "can_student_enter",
            "is_published", "is_archived", "status", "status_display",
            "question_paper", "question_paper_version", "subject",
            "created_by", "created_by_name", "created_at", "updated_at",
            "questions", "academic_assignments", "enrollment_count",
        )
        read_only_fields = ("created_by", "created_at", "updated_at")

    def get_status(self, obj):
        if not obj.is_published:
            return "draft"
        now = timezone.now()
        if now < obj.scheduled_start:
            return "upcoming"
        if obj.scheduled_start <= now <= obj.scheduled_end:
            return "live"
        return "ended"

    def get_status_display(self, obj):
        status_map = {
            "draft": "Draft",
            "upcoming": "Upcoming",
            "live": "Live Now",
            "ended": "Ended",
        }
        return status_map.get(self.get_status(obj), "Draft")

    def get_enrollment_count(self, obj):
        return obj.enrollments.count()

    def get_created_by_name(self, obj):
        return obj.created_by.full_name if obj.created_by else ""

    def get_academic_assignments(self, obj):
        return ExamAssignmentSerializer(obj.academic_assignments.all(), many=True).data


class ExamCreateUpdateSerializer(serializers.ModelSerializer):
    """Admin: create or update an exam."""

    class Meta:
        model = Exam
        fields = (
            "id", "title", "description", "instructions",
            "scheduled_start", "scheduled_end", "duration_seconds",
            "allowed_languages", "allowed_ip_ranges", "passing_score",
            "max_violations", "disconnect_grace_seconds", "allow_student_recovery", "require_lockdown_client",
            "early_login_minutes",
            "is_published", "is_archived",
            "question_paper", "question_paper_version", "subject",
        )

    def validate(self, data):
        start = data.get("scheduled_start", getattr(self.instance, "scheduled_start", None))
        end = data.get("scheduled_end", getattr(self.instance, "scheduled_end", None))
        duration = data.get("duration_seconds", getattr(self.instance, "duration_seconds", None))
        if start and end and end <= start:
            raise serializers.ValidationError("End time must be after start time.")
        if start and end and duration:
            window = (end - start).total_seconds()
            if duration > window:
                raise serializers.ValidationError(
                    "Duration cannot exceed the exam window length."
                )

        paper = data.get("question_paper", getattr(self.instance, "question_paper", None))
        version_num = data.get("question_paper_version", getattr(self.instance, "question_paper_version", None))
        subject = data.get("subject", getattr(self.instance, "subject", None))

        if paper:
            # Paper must be approved or locked
            if paper.status not in (PaperStatus.APPROVED, PaperStatus.LOCKED):
                raise serializers.ValidationError({
                    "question_paper": f"Cannot create or configure exam from question paper in '{paper.status}' status. Only approved or locked papers can be used."
                })

            # Check frozen version snapshot
            if version_num is not None:
                if not paper.versions.filter(version_number=version_num).exists():
                    raise serializers.ValidationError({
                        "question_paper": f"Question paper '{paper.title}' does not have any approved questions finalized for version {version_num}. Please make sure questions are added and the paper is approved before creating an exam from it."
                    })
            else:
                latest_v = paper.versions.order_by("-version_number").first()
                if not latest_v:
                    raise serializers.ValidationError({
                        "question_paper": f"Question paper '{paper.title}' does not have any approved questions finalized. Please make sure questions are added and the paper is approved before creating an exam from it."
                    })
                data["question_paper_version"] = latest_v.version_number

            # Validate subject alignment
            if subject and paper.subject_id and subject.id != paper.subject_id:
                raise serializers.ValidationError({
                    "subject": f"Selected subject '{subject.code}' does not match question paper subject '{paper.subject.code}'."
                })
            elif not subject and paper.subject:
                data["subject"] = paper.subject

        # Enforce that publishing an academic exam requires at least one ExamAssignment
        is_published = data.get("is_published", getattr(self.instance, "is_published", False))
        if is_published:
            has_paper = paper is not None
            has_subject = subject is not None or (paper and paper.subject_id)
            if self.instance and self.instance.pk:
                if (has_paper or has_subject) and not self.instance.academic_assignments.exists():
                    raise serializers.ValidationError({
                        "is_published": "Academic exams require at least one cohort ExamAssignment before they can be published."
                    })
            else:
                if has_subject and not has_paper:
                    raise serializers.ValidationError({
                        "is_published": "Academic exams require at least one cohort ExamAssignment before they can be published. Create the exam as draft first, assign cohorts, then publish."
                    })

        # Immutability checks on update if exam has started or has sessions
        if self.instance and self.instance.pk:
            if (self.instance.is_published and self.instance.has_started) or self.instance.has_sessions:
                for critical_field in ("duration_seconds", "question_paper", "question_paper_version", "subject"):
                    if critical_field in data and data[critical_field] != getattr(self.instance, critical_field):
                        raise serializers.ValidationError({
                            critical_field: f"Cannot modify {critical_field} on an exam that has started or has active/historical student sessions."
                        })

        return data

    def create(self, validated_data):
        validated_data["created_by"] = self.context["request"].user
        exam = super().create(validated_data)
        if exam.question_paper:
            exam.populate_from_paper(exam.question_paper, version_number=exam.question_paper_version)
            if exam.question_paper.department and not exam.academic_assignments.exists():
                ExamAssignment.objects.create(
                    exam=exam,
                    department=exam.question_paper.department,
                    program=exam.question_paper.program,
                    semester=exam.question_paper.semester,
                )
        return exam

    def update(self, instance, validated_data):
        old_paper = instance.question_paper
        old_version = instance.question_paper_version
        exam = super().update(instance, validated_data)
        new_paper = exam.question_paper
        new_version = exam.question_paper_version
        if (new_paper and new_paper != old_paper) or (new_version and new_version != old_version):
            if not exam.has_sessions and not exam.has_started:
                exam.questions.all().delete()
                exam.populate_from_paper(new_paper, version_number=new_version)
        return exam


def get_linked_exam_for_paper(paper, user=None):
    """
    Returns linked exam state/id/title for a given question paper version.
    Avoids N+1 queries by leveraging prefetched `paper.exams`.
    """
    from django.utils import timezone

    matching_exams = [
        e for e in paper.exams.all()
        if not e.is_archived and (
            e.question_paper_version == paper.version or
            (e.question_paper_version is None and paper.version == 1)
        )
    ]
    if not matching_exams:
        return None

    # Pick the primary exam: published exams take precedence, then latest scheduled/created
    matching_exams.sort(key=lambda e: (e.is_published, e.scheduled_start or timezone.now(), e.id), reverse=True)
    exam = matching_exams[0]

    now = timezone.now()
    if not exam.is_published:
        status_key = "draft"
        status_display = "Draft"
    elif now < exam.scheduled_start:
        status_key = "upcoming"
        status_display = "Published"
    elif exam.scheduled_start <= now <= exam.scheduled_end:
        status_key = "live"
        status_display = "Live"
    else:
        status_key = "ended"
        status_display = "Ended"

    is_admin = bool(user and getattr(user, "role", None) == "admin")

    return {
        "id": exam.id,
        "title": exam.title,
        "status": status_key,
        "status_display": status_display,
        "is_published": exam.is_published,
        "scheduled_start": exam.scheduled_start.isoformat() if exam.scheduled_start else None,
        "scheduled_end": exam.scheduled_end.isoformat() if exam.scheduled_end else None,
        "can_view": is_admin,
    }


# ─── Question Papers ──────────────────────────────────────────────────────────

class QuestionPaperListSerializer(serializers.ModelSerializer):
    subject_code = serializers.CharField(source="subject.code", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)
    program_code = serializers.CharField(source="program.code", read_only=True, default="")
    author = serializers.IntegerField(source="created_by_id", read_only=True)
    author_name = serializers.CharField(source="created_by.full_name", read_only=True)
    author_email = serializers.CharField(source="created_by.email", read_only=True)
    question_count = serializers.SerializerMethodField()
    linked_exam = serializers.SerializerMethodField()

    class Meta:
        model = QuestionPaper
        fields = (
            "id", "title", "subject", "subject_code", "subject_name",
            "department", "department_code", "program", "program_code",
            "semester", "status", "version", "total_marks",
            "created_by", "author", "author_name", "author_email",
            "question_count", "linked_exam", "is_archived",
            "approved_by", "approved_at", "review_notes",
            "created_at", "updated_at",
        )

    def get_question_count(self, obj):
        if hasattr(obj, "question_count"):
            return obj.question_count
        return obj.questions.count()

    def get_linked_exam(self, obj):
        request = self.context.get("request")
        user = request.user if request else None
        return get_linked_exam_for_paper(obj, user=user)


class QuestionPaperDetailSerializer(serializers.ModelSerializer):
    subject_code = serializers.CharField(source="subject.code", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)
    program_code = serializers.CharField(source="program.code", read_only=True, default="")
    author = serializers.IntegerField(source="created_by_id", read_only=True)
    author_name = serializers.CharField(source="created_by.full_name", read_only=True)
    author_email = serializers.CharField(source="created_by.email", read_only=True)
    questions = QuestionAdminSerializer(many=True, read_only=True)
    linked_exam = serializers.SerializerMethodField()

    class Meta:
        model = QuestionPaper
        fields = (
            "id", "title", "subject", "subject_code", "subject_name",
            "department", "department_code", "program", "program_code",
            "semester", "status", "version", "total_marks",
            "created_by", "author", "author_name", "author_email",
            "questions", "linked_exam", "is_archived",
            "approved_by", "approved_at", "review_notes",
            "created_at", "updated_at",
        )

    def get_linked_exam(self, obj):
        request = self.context.get("request")
        user = request.user if request else None
        return get_linked_exam_for_paper(obj, user=user)


class QuestionPaperCreateUpdateSerializer(serializers.ModelSerializer):
    department = serializers.PrimaryKeyRelatedField(
        queryset=Department.objects.all(), required=False
    )
    program = serializers.PrimaryKeyRelatedField(
        queryset=Program.objects.all(), required=False, allow_null=True
    )
    semester = serializers.IntegerField(required=False, allow_null=True)
    author = serializers.IntegerField(source="created_by_id", read_only=True)

    class Meta:
        model = QuestionPaper
        fields = (
            "id", "title", "subject", "department", "program", "semester", "total_marks",
            "created_by", "author",
        )
        read_only_fields = ("created_by", "author")

    def validate_subject(self, value):
        request = self.context.get("request")
        if request and request.user.role == "faculty":
            from academic.services import can_faculty_manage_subject
            if not can_faculty_manage_subject(request.user, value):
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied(f"You are not assigned to manage subject {value.code}.")
        return value

    def validate(self, attrs):
        subject = attrs.get("subject") or (self.instance.subject if self.instance else None)
        if subject:
            # Auto-infer department if omitted
            if not attrs.get("department"):
                attrs["department"] = subject.department
            elif attrs["department"] != subject.department:
                raise serializers.ValidationError(
                    {"department": f"Department '{attrs['department'].code}' does not match subject's department '{subject.department.code}'."}
                )

            # Auto-infer program if omitted and subject has program
            if not attrs.get("program") and subject.program:
                attrs["program"] = subject.program
            elif attrs.get("program") and subject.program and attrs["program"] != subject.program:
                raise serializers.ValidationError(
                    {"program": f"Program '{attrs['program'].code}' does not match subject's program '{subject.program.code}'."}
                )

            # Auto-infer semester if omitted and subject has semester
            if attrs.get("semester") is None and subject.semester:
                attrs["semester"] = subject.semester
            elif attrs.get("semester") and subject.program:
                if attrs["semester"] < 1 or attrs["semester"] > subject.program.total_semesters:
                    raise serializers.ValidationError(
                        {"semester": f"Semester {attrs['semester']} is outside program range (1..{subject.program.total_semesters})."}
                    )

        # Immutability check on update
        if self.instance and not self.instance.is_editable:
            raise serializers.ValidationError(
                f"Question paper cannot be modified in status '{self.instance.status}'. "
                f"Create a new version if revisions are required."
            )

        # Duplicate draft check on create for this author
        if not self.instance and subject and attrs.get("title"):
            title_clean = attrs["title"].strip()
            request = self.context.get("request")
            draft_filter = {
                "subject": subject,
                "title__iexact": title_clean,
                "status": PaperStatus.DRAFT,
            }
            if request and request.user and request.user.is_authenticated:
                draft_filter["created_by"] = request.user
            if QuestionPaper.objects.filter(**draft_filter).exists():
                raise serializers.ValidationError(
                    {"title": "An active draft question paper with this title already exists for this subject."}
                )

        return attrs

    def create(self, validated_data):
        user = self.context["request"].user
        validated_data["created_by"] = user
        if not validated_data.get("department") and validated_data.get("subject"):
            validated_data["department"] = validated_data["subject"].department
        return super().create(validated_data)


class QuestionPaperVersionSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="created_by.full_name", read_only=True)

    class Meta:
        model = QuestionPaperVersion
        fields = (
            "id", "paper", "version_number", "status", "snapshot", "author_name", "created_at",
        )


class ExamAssignmentSerializer(serializers.ModelSerializer):
    exam = serializers.PrimaryKeyRelatedField(queryset=Exam.objects.all(), required=False)
    department_code = serializers.CharField(source="department.code", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    program_code = serializers.CharField(source="program.code", read_only=True, default="")
    program_name = serializers.CharField(source="program.name", read_only=True, default="")
    exam_title = serializers.CharField(source="exam.title", read_only=True)

    class Meta:
        model = ExamAssignment
        fields = (
            "id", "exam", "exam_title",
            "department", "department_code", "department_name",
            "program", "program_code", "program_name",
            "semester", "section", "academic_year", "created_at",
        )
        validators = []

    def validate(self, data):
        exam = data.get("exam")
        if not exam and "view" in self.context and hasattr(self.context["view"], "kwargs"):
            exam_id = self.context["view"].kwargs.get("exam_id")
            if exam_id:
                try:
                    exam = Exam.objects.get(pk=exam_id)
                except Exam.DoesNotExist:
                    pass
        dept = data.get("department")
        prog = data.get("program")
        sem = data.get("semester")
        sec = data.get("section", "")
        ay = data.get("academic_year", "2026-27")

        if prog and not dept:
            dept = prog.department
            data["department"] = dept

        if prog and dept and prog.department_id != dept.id:
            raise serializers.ValidationError(
                {"program": f"Program '{prog.code}' belongs to department '{prog.department.code}', not '{dept.code}'."}
            )

        if sem is not None:
            if sem < 1:
                raise serializers.ValidationError({"semester": "Semester must be a positive integer."})
            if prog and sem > prog.total_semesters:
                raise serializers.ValidationError(
                    {"semester": f"Semester {sem} exceeds program maximum of {prog.total_semesters} semesters."}
                )

        if exam and dept:
            qs = ExamAssignment.objects.filter(
                exam=exam, department=dept, program=prog, semester=sem, section=sec, academic_year=ay
            )
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("This cohort assignment already exists for this exam.")
        return data


# ─── Enrollment ───────────────────────────────────────────────────────────────

class EnrollmentAdminSerializer(serializers.ModelSerializer):
    student_email = serializers.EmailField(source="student.email", read_only=True)
    student_name = serializers.CharField(source="student.full_name", read_only=True)
    roll_number = serializers.CharField(source="student.roll_number", read_only=True)
    session_id = serializers.SerializerMethodField()
    session_status = serializers.SerializerMethodField()
    is_flagged = serializers.SerializerMethodField()

    class Meta:
        model = ExamEnrollment
        fields = (
            "id", "exam", "student", "student_email", "student_name",
            "roll_number", "status", "final_score", "enrolled_at", "completed_at",
            "session_id", "session_status", "is_flagged",
        )
        read_only_fields = ("enrolled_at", "completed_at", "status")

    def get_session_id(self, obj):
        latest = obj.sessions.order_by("-id").first()
        return latest.id if latest else None

    def get_session_status(self, obj):
        latest = obj.sessions.order_by("-id").first()
        return latest.status if latest else None

    def get_is_flagged(self, obj):
        latest = obj.sessions.order_by("-id").first()
        return latest.is_flagged if latest else False


class EnrollStudentsSerializer(serializers.Serializer):
    """Admin: enroll a list of student IDs into an exam."""
    student_ids = serializers.ListField(
        child=serializers.IntegerField(),
        min_length=1,
    )


# ─── Paper Review & Feedback ──────────────────────────────────────────────────

class PaperQuestionFeedbackInputSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    comment = serializers.CharField(allow_blank=True, default="")


class PaperReviewInputSerializer(serializers.Serializer):
    overall_feedback = serializers.CharField(allow_blank=True, default="")
    question_feedbacks = PaperQuestionFeedbackInputSerializer(many=True, required=False, default=list)
    submit = serializers.BooleanField(default=False)


class PaperQuestionFeedbackSerializer(serializers.ModelSerializer):
    reviewer_name = serializers.CharField(source="review.reviewer.full_name", read_only=True)
    reviewer_email = serializers.EmailField(source="review.reviewer.email", read_only=True)
    question_order = serializers.IntegerField(source="question.order", read_only=True)

    class Meta:
        from .models import PaperQuestionFeedback
        model = PaperQuestionFeedback
        fields = (
            "id", "question_id", "question_order", "comment",
            "reviewer_name", "reviewer_email", "created_at", "updated_at",
        )


class PaperReviewSerializer(serializers.ModelSerializer):
    reviewer_name = serializers.CharField(source="reviewer.full_name", read_only=True)
    reviewer_email = serializers.EmailField(source="reviewer.email", read_only=True)
    question_feedbacks = PaperQuestionFeedbackSerializer(many=True, read_only=True)

    class Meta:
        from .models import PaperReview
        model = PaperReview
        fields = (
            "id", "paper", "paper_version", "reviewer", "reviewer_name",
            "reviewer_email", "status", "overall_feedback",
            "question_feedbacks", "created_at", "updated_at", "submitted_at",
        )
        read_only_fields = ("id", "paper", "paper_version", "reviewer", "created_at", "updated_at", "submitted_at")

