"""
Exam views — student and admin portals.

Student routes:  GET /api/v1/exams/my/               — enrolled exams
                 GET /api/v1/exams/{id}/detail/       — exam detail (for active exam)

Admin routes:    CRUD /api/v1/exams/
                 CRUD /api/v1/exams/{id}/questions/
                 CRUD /api/v1/exams/{id}/questions/{qid}/testcases/
                 POST /api/v1/exams/{id}/enroll/
                 GET  /api/v1/exams/{id}/enrollments/
                 GET  /api/v1/exams/{id}/results/
"""

import logging
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.db import models
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied as DRFPermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdmin, IsStudent, IsFaculty, IsFacultyOrAdmin
from .models import (
    Exam,
    Question,
    TestCase,
    ExamEnrollment,
    QuestionPaper,
    QuestionPaperVersion,
    ExamAssignment,
    PaperStatus,
)
from .serializers import (
    ExamListStudentSerializer,
    ExamDetailStudentSerializer,
    ExamAdminSerializer,
    ExamCreateUpdateSerializer,
    QuestionAdminSerializer,
    QuestionCreateSerializer,
    TestCaseAdminSerializer,
    TestCaseCreateUpdateSerializer,
    EnrollmentAdminSerializer,
    EnrollStudentsSerializer,
    QuestionPaperListSerializer,
    QuestionPaperDetailSerializer,
    QuestionPaperCreateUpdateSerializer,
    QuestionPaperVersionSerializer,
    ExamAssignmentSerializer,
)
from academic.services import (
    is_student_eligible_for_exam,
    get_eligible_exams_for_student,
    can_faculty_manage_subject,
    can_faculty_manage_paper,
    submit_paper_for_review,
    approve_paper,
    reject_paper,
    create_paper_new_version,
)

logger = logging.getLogger(__name__)


# ─── Student Views ─────────────────────────────────────────────────────────────

class StudentExamListView(generics.ListAPIView):
    """
    GET /api/v1/exams/my/
    Returns all exams the authenticated student is academically eligible for.
    Derived strictly from server-side academic identity.
    """
    permission_classes = [IsAuthenticated, IsStudent]
    serializer_class = ExamListStudentSerializer

    def get_queryset(self):
        return get_eligible_exams_for_student(self.request.user)


class StudentExamDetailView(generics.RetrieveAPIView):
    """
    GET /api/v1/exams/{id}/detail/
    Full exam detail including questions (no hidden test cases).
    Only accessible if the student is academically eligible and the exam has started.
    """
    permission_classes = [IsAuthenticated, IsStudent]
    serializer_class = ExamDetailStudentSerializer

    def get_queryset(self):
        return Exam.objects.filter(is_published=True, is_archived=False)

    def retrieve(self, request, *args, **kwargs):
        exam = self.get_object()
        if not is_student_eligible_for_exam(request.user, exam):
            return Response(
                {"success": False, "errors": {"detail": "You are not academically eligible for this examination."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not exam.can_student_enter:
            return Response(
                {"success": False, "errors": {"detail": f"Exam login opens {exam.early_login_minutes} minutes prior to scheduled start."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = self.get_serializer(exam, context={"request": request})
        return Response({"success": True, "data": serializer.data})


# ─── Admin: Exam CRUD ──────────────────────────────────────────────────────────

def parse_date_window_filter(request_params):
    """
    Parses date window parameters and returns (window_start, window_end) datetime objects
    in the application's timezone, or (None, None) if no date filter is active.
    Window overlap condition for exams:
      scheduled_start <= window_end AND scheduled_end >= window_start
    """
    import datetime
    import zoneinfo
    from django.utils import timezone

    tz_str = request_params.get("tz")
    tz = None
    if tz_str:
        try:
            tz = zoneinfo.ZoneInfo(tz_str)
        except Exception:
            tz = None
    if tz is None:
        tz = timezone.get_current_timezone()

    now_tz = timezone.now().astimezone(tz)
    today = now_tz.date()

    preset = request_params.get("date_preset")
    custom_date = request_params.get("date")
    date_from = request_params.get("date_from")
    date_to = request_params.get("date_to")

    start_date = None
    end_date = None

    if preset == "today":
        start_date = today
        end_date = today
    elif preset == "tomorrow":
        start_date = today + datetime.timedelta(days=1)
        end_date = start_date
    elif preset == "this_week":
        # Monday to Sunday of the current week
        start_date = today - datetime.timedelta(days=today.weekday())
        end_date = start_date + datetime.timedelta(days=6)
    elif preset == "this_month":
        start_date = today.replace(day=1)
        if today.month == 12:
            next_month = today.replace(year=today.year + 1, month=1, day=1)
        else:
            next_month = today.replace(month=today.month + 1, day=1)
        end_date = next_month - datetime.timedelta(days=1)
    elif preset == "custom" or custom_date:
        if custom_date:
            try:
                start_date = datetime.date.fromisoformat(custom_date)
                end_date = start_date
            except ValueError:
                pass
        elif date_from or date_to:
            if date_from:
                try:
                    start_date = datetime.date.fromisoformat(date_from)
                except ValueError:
                    pass
            if date_to:
                try:
                    end_date = datetime.date.fromisoformat(date_to)
                except ValueError:
                    pass
    elif date_from or date_to:
        if date_from:
            try:
                start_date = datetime.date.fromisoformat(date_from)
            except ValueError:
                pass
        if date_to:
            try:
                end_date = datetime.date.fromisoformat(date_to)
            except ValueError:
                pass

    if not start_date and not end_date:
        return None, None

    if start_date and not end_date:
        end_date = start_date
    elif end_date and not start_date:
        start_date = end_date

    if start_date > end_date:
        start_date, end_date = end_date, start_date

    window_start = datetime.datetime.combine(start_date, datetime.time.min).replace(tzinfo=tz)
    window_end = datetime.datetime.combine(end_date, datetime.time.max).replace(tzinfo=tz)

    return window_start, window_end


class AdminExamListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/exams/          — list all exams (admin) with search, status, archive, and date filters
    POST /api/v1/exams/          — create exam (admin)
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        qs = Exam.objects.all().select_related(
            "subject", "question_paper", "created_by"
        ).prefetch_related(
            "academic_assignments__department",
            "academic_assignments__program",
            "enrollments",
            "questions",
        ).order_by("-scheduled_start")

        # 1. Search filter
        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(
                models.Q(title__icontains=search) |
                models.Q(description__icontains=search) |
                models.Q(instructions__icontains=search)
            )

        # 2. Archive & status filter
        is_archived_param = self.request.query_params.get("is_archived")
        status_param = self.request.query_params.get("status")
        now = timezone.now()

        if is_archived_param is not None:
            is_arch = is_archived_param.lower() in ("true", "1", "yes")
            qs = qs.filter(is_archived=is_arch)
        elif status_param == "archived":
            qs = qs.filter(is_archived=True)
        else:
            # Default active view: only non-archived exams
            qs = qs.filter(is_archived=False)

        if status_param and status_param not in ("all", "archived"):
            if status_param == "draft":
                qs = qs.filter(is_published=False)
            elif status_param == "live":
                qs = qs.filter(is_published=True, scheduled_start__lte=now, scheduled_end__gte=now)
            elif status_param == "upcoming":
                qs = qs.filter(is_published=True, scheduled_start__gt=now)
            elif status_param == "ended":
                qs = qs.filter(is_published=True, scheduled_end__lt=now)

        # 3. Date window filter (overlap with exam window)
        window_start, window_end = parse_date_window_filter(self.request.query_params)
        if window_start and window_end:
            qs = qs.filter(scheduled_start__lte=window_end, scheduled_end__gte=window_start)

        return qs

    def get_serializer_class(self):
        if self.request.method == "GET":
            return ExamAdminSerializer
        return ExamCreateUpdateSerializer


class AdminExamDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/exams/{id}/    — exam detail (admin)
    PATCH  /api/v1/exams/{id}/    — update exam
    DELETE /api/v1/exams/{id}/    — delete exam
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    queryset = Exam.objects.all()

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return ExamCreateUpdateSerializer
        return ExamAdminSerializer

    def perform_update(self, serializer):
        exam = self.get_object()
        new_paper = serializer.validated_data.get("question_paper")
        new_version = serializer.validated_data.get("question_paper_version")
        if (new_paper and new_paper != exam.question_paper) or (new_version and new_version != exam.question_paper_version):
            if (exam.is_published and exam.has_started) or exam.has_sessions:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied(
                    "Cannot change the question paper or paper version on an exam that has started or has active/historical student sessions."
                )

        if serializer.validated_data.get("is_archived") is True and not exam.is_archived:
            now = timezone.now()
            if exam.is_published and (exam.scheduled_start <= now <= exam.scheduled_end):
                from rest_framework.exceptions import ValidationError
                raise ValidationError("Cannot archive an examination that is currently live and in progress.")
            if exam.is_published and now < exam.scheduled_start:
                from rest_framework.exceptions import ValidationError
                raise ValidationError("Cannot archive an upcoming scheduled examination. Please unpublish or wait until the examination ends before archiving.")

        serializer.save()

    def perform_destroy(self, instance):
        if instance.is_published:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot delete an examination that is published. Please unpublish the examination before deleting."
            )
        if instance.has_sessions:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot delete an examination that has active or historical student sessions."
            )
        from submissions.models import Submission
        if Submission.objects.filter(question__exam=instance).exists():
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot delete an examination that has student answer submissions."
            )
        instance.delete()


class AdminExamArchiveView(APIView):
    """
    POST /api/v1/exams/{id}/archive/
    Archive an examination. Live and upcoming scheduled exams cannot be archived.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        exam = generics.get_object_or_404(Exam, pk=pk)
        if exam.is_archived:
            serializer = ExamAdminSerializer(exam, context={"request": request})
            return Response({"success": True, "message": "Examination is already archived.", "data": serializer.data})

        now = timezone.now()
        if exam.is_published and (exam.scheduled_start <= now <= exam.scheduled_end):
            return Response(
                {"success": False, "errors": {"detail": "Cannot archive an examination that is currently live and in progress."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if exam.is_published and now < exam.scheduled_start:
            return Response(
                {"success": False, "errors": {"detail": "Cannot archive an upcoming scheduled examination. Please unpublish or wait until the examination ends before archiving."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        exam.is_archived = True
        exam.save(update_fields=["is_archived", "updated_at"])
        serializer = ExamAdminSerializer(exam, context={"request": request})
        return Response({"success": True, "message": "Examination archived successfully.", "data": serializer.data})


class AdminExamRestoreView(APIView):
    """
    POST /api/v1/exams/{id}/restore/
    Restore an archived examination back to the active pool.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        exam = generics.get_object_or_404(Exam, pk=pk)
        if not exam.is_archived:
            serializer = ExamAdminSerializer(exam, context={"request": request})
            return Response({"success": True, "message": "Examination is already active.", "data": serializer.data})

        exam.is_archived = False
        exam.save(update_fields=["is_archived", "updated_at"])
        serializer = ExamAdminSerializer(exam, context={"request": request})
        return Response({"success": True, "message": "Examination restored successfully.", "data": serializer.data})


# ─── Admin: Questions ─────────────────────────────────────────────────────────

class AdminQuestionListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/exams/{exam_id}/questions/
    POST /api/v1/exams/{exam_id}/questions/
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_exam(self):
        return Exam.objects.get(pk=self.kwargs["exam_id"])

    def get_queryset(self):
        return Question.objects.filter(exam_id=self.kwargs["exam_id"]).order_by("order")

    def get_serializer_class(self):
        if self.request.method == "GET":
            return QuestionAdminSerializer
        return QuestionCreateSerializer

    def perform_create(self, serializer):
        exam = self.get_exam()
        if exam.question_paper_id is not None:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Questions on an exam sourced from an approved question paper cannot be modified directly. Create a new approved version of the question paper instead."
            )
        if (exam.is_published and exam.has_started) or exam.is_archived or exam.has_sessions:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot add questions to an exam that has started, is archived, or has active/historical student sessions."
            )
        serializer.save(exam=exam)


class AdminQuestionDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/exams/{exam_id}/questions/{pk}/
    PATCH  /api/v1/exams/{exam_id}/questions/{pk}/
    DELETE /api/v1/exams/{exam_id}/questions/{pk}/
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        return Question.objects.filter(exam_id=self.kwargs["exam_id"])

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return QuestionCreateSerializer
        return QuestionAdminSerializer

    def perform_update(self, serializer):
        question = self.get_object()
        exam = question.exam
        if exam and exam.question_paper_id is not None:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Questions on an exam sourced from an approved question paper cannot be modified directly. Create a new approved version of the question paper instead."
            )
        if exam and ((exam.is_published and exam.has_started) or exam.is_archived or exam.has_sessions):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot modify questions on an exam that has started, is archived, or has active/historical student sessions."
            )
        serializer.save()

    def perform_destroy(self, instance):
        exam = instance.exam
        if exam and exam.question_paper_id is not None:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Questions on an exam sourced from an approved question paper cannot be modified directly. Create a new approved version of the question paper instead."
            )
        if exam and ((exam.is_published and exam.has_started) or exam.is_archived or exam.has_sessions):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot delete questions from an exam that has started, is archived, or has active/historical student sessions."
            )
        instance.delete()


# ─── Admin: Test Cases ────────────────────────────────────────────────────────

class AdminTestCaseListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/exams/{exam_id}/questions/{question_id}/testcases/
    POST /api/v1/exams/{exam_id}/questions/{question_id}/testcases/
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        return TestCase.objects.filter(
            question_id=self.kwargs["question_id"],
            question__exam_id=self.kwargs["exam_id"],
        ).order_by("order")

    def get_serializer_class(self):
        if self.request.method == "GET":
            return TestCaseAdminSerializer
        return TestCaseCreateUpdateSerializer

    def perform_create(self, serializer):
        question = Question.objects.get(
            pk=self.kwargs["question_id"],
            exam_id=self.kwargs["exam_id"],
        )
        exam = question.exam
        if exam and exam.question_paper_id is not None:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Test cases on an exam sourced from an approved question paper cannot be modified directly. Create a new approved version of the question paper instead."
            )
        if exam and ((exam.is_published and exam.has_started) or exam.is_archived or exam.has_sessions):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot add test cases to an exam that has started, is archived, or has active/historical student sessions."
            )
        serializer.save(question=question)


class AdminTestCaseDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/exams/{exam_id}/questions/{question_id}/testcases/{pk}/
    PATCH  /api/v1/exams/{exam_id}/questions/{question_id}/testcases/{pk}/
    DELETE /api/v1/exams/{exam_id}/questions/{question_id}/testcases/{pk}/
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_queryset(self):
        return TestCase.objects.filter(
            question_id=self.kwargs["question_id"],
            question__exam_id=self.kwargs["exam_id"],
        )

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return TestCaseCreateUpdateSerializer
        return TestCaseAdminSerializer

    def perform_update(self, serializer):
        tc = self.get_object()
        exam = tc.question.exam
        if exam and exam.question_paper_id is not None:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Test cases on an exam sourced from an approved question paper cannot be modified directly. Create a new approved version of the question paper instead."
            )
        if exam and ((exam.is_published and exam.has_started) or exam.is_archived or exam.has_sessions):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot modify test cases on an exam that has started, is archived, or has active/historical student sessions."
            )
        serializer.save()

    def perform_destroy(self, instance):
        exam = instance.question.exam
        if exam and exam.question_paper_id is not None:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Test cases on an exam sourced from an approved question paper cannot be modified directly. Create a new approved version of the question paper instead."
            )
        if exam and ((exam.is_published and exam.has_started) or exam.is_archived or exam.has_sessions):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot delete test cases from an exam that has started, is archived, or has active/historical student sessions."
            )
        instance.delete()


# ─── Admin: Enrollment Management ─────────────────────────────────────────────

class AdminEnrollStudentsView(APIView):
    """
    POST /api/v1/exams/{exam_id}/enroll/
    Enroll a list of student IDs into an exam.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, exam_id):
        exam = generics.get_object_or_404(Exam, pk=exam_id)
        serializer = EnrollStudentsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        from accounts.models import User, UserRole
        student_ids = serializer.validated_data["student_ids"]
        students = User.objects.filter(pk__in=student_ids, role=UserRole.STUDENT)

        enrolled, skipped = [], []
        for student in students:
            _, created = ExamEnrollment.objects.get_or_create(
                exam=exam, student=student,
            )
            if created:
                enrolled.append(student.pk)
            else:
                skipped.append(student.pk)

        logger.info(
            "Admin %d enrolled %d students into exam %d",
            request.user.pk, len(enrolled), exam_id,
        )
        return Response({
            "success": True,
            "data": {"enrolled": enrolled, "already_enrolled": skipped},
        }, status=status.HTTP_201_CREATED)


class AdminEnrollmentListView(generics.ListAPIView):
    """
    GET /api/v1/exams/{exam_id}/enrollments/
    List all enrollments for an exam.
    Admin sees all enrollments.
    Faculty sees only enrollments in their authorized sections.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]
    serializer_class = EnrollmentAdminSerializer

    def get_queryset(self):
        exam = generics.get_object_or_404(Exam, pk=self.kwargs["exam_id"])
        if self.request.user.role == "admin":
            return ExamEnrollment.objects.filter(
                exam_id=self.kwargs["exam_id"]
            ).select_related("student").order_by("student__full_name")

        from grading.authorization import can_faculty_access_exam, get_accessible_enrollments
        if not can_faculty_access_exam(self.request.user, exam):
            return ExamEnrollment.objects.none()

        return get_accessible_enrollments(self.request.user, exam).order_by("student__full_name")


class AdminExamResultsView(APIView):
    """
    GET /api/v1/exams/{exam_id}/results/
    Returns final scores for enrolled students.
    Admin sees all enrolled students.
    Faculty sees only students in their authorized sections.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, exam_id):
        exam = generics.get_object_or_404(Exam, pk=exam_id)

        if request.user.role == "admin":
            enrollments = ExamEnrollment.objects.filter(
                exam_id=exam_id
            ).select_related("student", "student__academic_profile").order_by("-final_score")
        else:
            from grading.authorization import can_faculty_access_exam, get_accessible_enrollments
            if not can_faculty_access_exam(request.user, exam):
                return Response(
                    {"success": False, "errors": {"detail": "You do not have access to results for this exam."}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            enrollments = get_accessible_enrollments(request.user, exam).order_by("-final_score")

        data = []
        for e in enrollments:
            academic = getattr(e.student, "academic_profile", None)
            data.append({
                "student_id": e.student_id,
                "student_name": e.student.full_name,
                "student_email": e.student.email,
                "roll_number": academic.roll_number if academic else (e.student.roll_number or ""),
                "section": academic.section if academic else "",
                "status": e.status,
                "final_score": float(e.final_score) if e.final_score is not None else None,
                "completed_at": e.completed_at,
            })
        return Response({"success": True, "data": data})


class ExamSubmissionListView(APIView):
    """
    GET /api/v1/exams/{exam_id}/submissions/
    Returns student submissions for an exam.
    Admin sees all submissions.
    Faculty sees only submissions from their authorized section(s).
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, exam_id):
        exam = generics.get_object_or_404(Exam, pk=exam_id)

        from submissions.models import Submission
        if request.user.role == "admin":
            qs = Submission.objects.filter(
                session__enrollment__exam=exam
            ).select_related(
                "session__enrollment__student",
                "session__enrollment__student__academic_profile",
                "question",
            ).order_by("-submitted_at")
        else:
            from grading.authorization import can_faculty_access_exam, get_accessible_enrollments
            if not can_faculty_access_exam(request.user, exam):
                return Response(
                    {"success": False, "errors": {"detail": "You do not have access to submissions for this exam."}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            accessible_enrollments = get_accessible_enrollments(request.user, exam)
            qs = Submission.objects.filter(
                session__enrollment__in=accessible_enrollments
            ).select_related(
                "session__enrollment__student",
                "session__enrollment__student__academic_profile",
                "question",
            ).order_by("-submitted_at")

        student_id = request.query_params.get("student_id")
        if student_id:
            qs = qs.filter(session__enrollment__student_id=student_id)

        verdict = request.query_params.get("verdict")
        if verdict:
            qs = qs.filter(verdict=verdict)

        question_id = request.query_params.get("question_id")
        if question_id:
            qs = qs.filter(question_id=question_id)

        section = request.query_params.get("section")
        if section:
            qs = qs.filter(session__enrollment__student__academic_profile__section__iexact=section.strip())

        data = []
        for sub in qs:
            student = sub.session.enrollment.student
            academic = getattr(student, "academic_profile", None)
            data.append({
                "id": sub.pk,
                "submission_id": sub.pk,
                "enrollment_id": sub.session.enrollment_id,
                "session_id": sub.session_id,
                "student_id": student.pk,
                "student_name": student.full_name,
                "student_email": student.email,
                "section": academic.section if academic else "",
                "roll_number": academic.roll_number if academic else (student.roll_number or ""),
                "question_id": sub.question_id,
                "question_order": sub.question.order,
                "question_title": sub.question.title,
                "question_type": sub.question.question_type,
                "verdict": sub.verdict,
                "status": sub.status,
                "score": float(sub.score) if sub.score is not None else None,
                "max_score": float(sub.max_score) if sub.max_score is not None else float(sub.question.marks),
                "is_correct": sub.is_correct,
                "feedback": sub.feedback,
                "submitted_at": sub.submitted_at,
                "answer_payload": sub.answer_payload,
                "language": sub.language,
                "code": sub.code,
            })

        return Response({"success": True, "data": data})


# ─── Question Papers Views ───────────────────────────────────────────────────

class QuestionPaperListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/exams/papers/  — List question papers (Chief Admin sees all; Faculty sees only assigned subjects)
    POST /api/v1/exams/papers/  — Create question paper (Faculty: only for assigned subjects; Chief Admin: all)
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return QuestionPaperCreateUpdateSerializer
        return QuestionPaperListSerializer

    def get_queryset(self):
        user = self.request.user
        exams_prefetch = models.Prefetch(
            "exams",
            queryset=Exam.objects.filter(is_archived=False).order_by("-is_published", "-scheduled_start", "-id")
        )
        if user.role == "admin":
            qs = QuestionPaper.objects.all().select_related(
                "subject", "department", "program", "created_by", "approved_by"
            ).annotate(
                question_count=models.Count("questions", distinct=True)
            ).prefetch_related(exams_prefetch)
        else:
            # Faculty: strictly scoped to assigned subjects
            # May view their own candidate papers in any status, or other faculty's finalized approved/locked papers
            from academic.models import FacultySubjectAssignment
            assigned_subject_ids = FacultySubjectAssignment.objects.filter(
                faculty=user,
                is_active=True,
            ).values_list("subject_id", flat=True)

            qs = QuestionPaper.objects.filter(
                subject_id__in=assigned_subject_ids
            ).filter(
                models.Q(created_by=user) | models.Q(status__in=[PaperStatus.APPROVED, PaperStatus.LOCKED])
            ).distinct().select_related(
                "subject", "department", "program", "created_by", "approved_by"
            ).annotate(
                question_count=models.Count("questions", distinct=True)
            ).prefetch_related(exams_prefetch)

        # Archival filtering:
        # Default: only non-archived (active) papers
        # If status_param == "archived" or archived=true: only archived papers
        # If status_param == "all" (or None): all active papers
        archived_param = self.request.query_params.get("archived") or self.request.query_params.get("is_archived")
        status_param = self.request.query_params.get("status")

        if archived_param is not None:
            is_arch = archived_param.lower() in ("true", "1", "yes")
            qs = qs.filter(is_archived=is_arch)
        elif status_param == "archived":
            qs = qs.filter(is_archived=True)
        else:
            qs = qs.filter(is_archived=False)

        # Query parameter filters
        dept_id = self.request.query_params.get("department")
        prog_id = self.request.query_params.get("program")
        subject_id = self.request.query_params.get("subject")
        semester = self.request.query_params.get("semester")

        if dept_id:
            qs = qs.filter(department_id=dept_id)
        if prog_id:
            qs = qs.filter(program_id=prog_id)
        if subject_id:
            qs = qs.filter(subject_id=subject_id)
        if semester:
            qs = qs.filter(semester=semester)
        if status_param and status_param not in ("all", "archived"):
            qs = qs.filter(status=status_param)

        search = self.request.query_params.get("search")
        if search:
            qs = qs.filter(
                models.Q(title__icontains=search) |
                models.Q(subject__name__icontains=search) |
                models.Q(subject__code__icontains=search)
            )

        return qs.order_by("-updated_at")

    def perform_create(self, serializer):
        user = self.request.user
        subject = serializer.validated_data.get("subject")
        if user.role == "faculty" and not can_faculty_manage_subject(user, subject):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(f"You are not assigned to subject {subject.code}.")
        serializer.save(created_by=user, department=subject.department)


class QuestionPaperDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/exams/papers/{id}/
    PUT    /api/v1/exams/papers/{id}/
    PATCH  /api/v1/exams/papers/{id}/
    DELETE /api/v1/exams/papers/{id}/
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get_serializer_class(self):
        if self.request.method in ("PUT", "PATCH"):
            return QuestionPaperCreateUpdateSerializer
        return QuestionPaperDetailSerializer

    def get_queryset(self):
        exams_prefetch = models.Prefetch(
            "exams",
            queryset=Exam.objects.filter(is_archived=False).order_by("-is_published", "-scheduled_start", "-id")
        )
        return QuestionPaper.objects.all().select_related(
            "subject", "department", "program", "created_by", "approved_by"
        ).prefetch_related(exams_prefetch)

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        action = "edit" if request.method in ("PUT", "PATCH", "DELETE") else "view"
        if action == "edit" and not obj.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Question paper cannot be modified in status '{obj.status}'. "
                f"Create a new version if revisions are required."
            )
        if not can_faculty_manage_paper(request.user, obj, action=action):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You are not authorized to access this question paper.")

    def perform_destroy(self, instance):
        if not instance.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Question paper cannot be deleted in status '{instance.status}'. "
                f"Only draft or rejected papers can be deleted."
            )
        if instance.exams.exists():
            from rest_framework.exceptions import ValidationError
            raise ValidationError(
                "Cannot delete question paper: it is attached to one or more examinations."
            )
        instance.delete()


class QuestionPaperSubmitView(APIView):
    """
    POST /api/v1/exams/papers/{id}/submit/
    Submits paper for review. Transitions status DRAFT -> SUBMITTED.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def post(self, request, pk):
        paper = generics.get_object_or_404(QuestionPaper, pk=pk)
        try:
            submit_paper_for_review(paper, request.user)
            return Response({
                "success": True,
                "message": "Question paper successfully submitted for review.",
                "data": QuestionPaperListSerializer(paper).data,
            })
        except (DjangoPermissionDenied, DRFPermissionDenied) as pe:
            return Response(
                {"success": False, "errors": {"detail": str(pe)}},
                status=status.HTTP_403_FORBIDDEN,
            )
        except Exception as e:
            return Response(
                {"success": False, "errors": {"detail": str(e)}},
                status=status.HTTP_400_BAD_REQUEST,
            )


class QuestionPaperApproveView(APIView):
    """
    POST /api/v1/exams/papers/{id}/approve/
    Chief Admin approves paper. Transitions to APPROVED and creates frozen snapshot.
    Faculty attempting to call this will receive 403 Forbidden.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        paper = generics.get_object_or_404(QuestionPaper, pk=pk)
        notes = request.data.get("review_notes", "")
        try:
            approved_paper, version = approve_paper(paper, request.user, notes=notes)
            return Response({
                "success": True,
                "message": f"Question paper approved (v{version.version_number}).",
                "data": QuestionPaperDetailSerializer(approved_paper).data,
            })
        except Exception as e:
            return Response(
                {"success": False, "errors": {"detail": str(e)}},
                status=status.HTTP_400_BAD_REQUEST,
            )


class QuestionPaperRejectView(APIView):
    """
    POST /api/v1/exams/papers/{id}/reject/
    Chief Admin rejects paper with feedback notes. Transitions to REJECTED.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        paper = generics.get_object_or_404(QuestionPaper, pk=pk)
        notes = request.data.get("review_notes", "")
        if not notes:
            return Response(
                {"success": False, "errors": {"review_notes": "Rejection reason / review notes are required."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            rejected_paper = reject_paper(paper, request.user, notes=notes)
            return Response({
                "success": True,
                "message": "Question paper rejected and returned to draft for revisions.",
                "data": QuestionPaperListSerializer(rejected_paper).data,
            })
        except Exception as e:
            return Response(
                {"success": False, "errors": {"detail": str(e)}},
                status=status.HTTP_400_BAD_REQUEST,
            )


class QuestionPaperArchiveView(APIView):
    """
    POST /api/v1/exams/papers/{id}/archive/
    Archive a question paper. Papers under review cannot be archived.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        paper = generics.get_object_or_404(QuestionPaper, pk=pk)
        if paper.is_archived:
            serializer = QuestionPaperDetailSerializer(paper, context={"request": request})
            return Response({"success": True, "message": "Question paper is already archived.", "data": serializer.data})

        if paper.status == PaperStatus.UNDER_REVIEW:
            return Response(
                {"success": False, "errors": {"detail": "Cannot archive a question paper while it is under review. Please approve or reject it first."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        paper.is_archived = True
        paper.save(update_fields=["is_archived", "updated_at"])
        serializer = QuestionPaperDetailSerializer(paper, context={"request": request})
        return Response({"success": True, "message": "Question paper archived successfully.", "data": serializer.data})


class QuestionPaperRestoreView(APIView):
    """
    POST /api/v1/exams/papers/{id}/restore/
    Restore an archived question paper back to the active pool.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        paper = generics.get_object_or_404(QuestionPaper, pk=pk)
        if not paper.is_archived:
            serializer = QuestionPaperDetailSerializer(paper, context={"request": request})
            return Response({"success": True, "message": "Question paper is already active.", "data": serializer.data})

        paper.is_archived = False
        paper.save(update_fields=["is_archived", "updated_at"])
        serializer = QuestionPaperDetailSerializer(paper, context={"request": request})
        return Response({"success": True, "message": "Question paper restored successfully.", "data": serializer.data})


class QuestionPaperNewVersionView(APIView):
    """
    POST /api/v1/exams/papers/{id}/new-version/
    Creates a new draft version of an approved or locked paper.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def post(self, request, pk):
        paper = generics.get_object_or_404(QuestionPaper, pk=pk)
        try:
            new_paper = create_paper_new_version(paper, request.user)
            return Response({
                "success": True,
                "message": f"New version {new_paper.version} created.",
                "data": QuestionPaperDetailSerializer(new_paper).data,
            }, status=status.HTTP_201_CREATED)
        except (DjangoPermissionDenied, DRFPermissionDenied) as pe:
            return Response(
                {"success": False, "errors": {"detail": str(pe)}},
                status=status.HTTP_403_FORBIDDEN,
            )
        except Exception as e:
            return Response(
                {"success": False, "errors": {"detail": str(e)}},
                status=status.HTTP_400_BAD_REQUEST,
            )


class QuestionPaperVersionsListView(APIView):
    """
    GET /api/v1/exams/papers/{id}/versions/
    Returns list of frozen versions for this paper.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, pk):
        paper = generics.get_object_or_404(QuestionPaper, pk=pk)
        if not can_faculty_manage_paper(request.user, paper, action="view"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You are not authorized to view this paper's versions.")
        versions = paper.versions.all().order_by("-version_number")
        serializer = QuestionPaperVersionSerializer(versions, many=True)
        return Response({"success": True, "data": serializer.data})


class QuestionPaperQuestionsListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/exams/papers/{paper_id}/questions/  — List questions in paper
    POST /api/v1/exams/papers/{paper_id}/questions/  — Add question to paper
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return QuestionCreateSerializer
        return QuestionAdminSerializer

    def get_queryset(self):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not can_faculty_manage_paper(self.request.user, paper, action="view"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You are not authorized to view questions for this paper.")
        return Question.objects.filter(paper=paper).order_by("order")

    def perform_create(self, serializer):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not paper.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot add questions: paper is in '{paper.status}' status. "
                f"Create a new version if revisions are required."
            )
        if not can_faculty_manage_paper(self.request.user, paper, action="edit"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot add questions: you are not authorized to edit this paper."
            )
        serializer.save(paper=paper)


class QuestionPaperQuestionDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/exams/papers/{paper_id}/questions/{pk}/
    PATCH  /api/v1/exams/papers/{paper_id}/questions/{pk}/
    DELETE /api/v1/exams/papers/{paper_id}/questions/{pk}/
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get_queryset(self):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not can_faculty_manage_paper(self.request.user, paper, action="view"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You are not authorized to access questions for this paper.")
        return Question.objects.filter(paper=paper)

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return QuestionCreateSerializer
        return QuestionAdminSerializer

    def perform_update(self, serializer):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not paper.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot modify questions: paper is in '{paper.status}' status. "
                f"Create a new version if revisions are required."
            )
        if not can_faculty_manage_paper(self.request.user, paper, action="edit"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot modify questions: you are not authorized to edit this paper."
            )
        serializer.save()

    def perform_destroy(self, instance):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not paper.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot delete questions: paper is in '{paper.status}' status. "
                f"Create a new version if revisions are required."
            )
        if not can_faculty_manage_paper(self.request.user, paper, action="edit"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot delete questions: you are not authorized to edit this paper."
            )
        instance.delete()


class QuestionPaperTestCaseListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/exams/papers/{paper_id}/questions/{question_id}/testcases/
    POST /api/v1/exams/papers/{paper_id}/questions/{question_id}/testcases/
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get_queryset(self):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not can_faculty_manage_paper(self.request.user, paper, action="view"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You are not authorized to view test cases for this paper.")
        return TestCase.objects.filter(
            question_id=self.kwargs["question_id"],
            question__paper=paper,
        ).order_by("order")

    def get_serializer_class(self):
        if self.request.method == "GET":
            return TestCaseAdminSerializer
        return TestCaseCreateUpdateSerializer

    def perform_create(self, serializer):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not paper.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot add test cases: paper is in '{paper.status}' status. "
                f"Create a new version if revisions are required."
            )
        if not can_faculty_manage_paper(self.request.user, paper, action="edit"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot add test cases: you are not authorized to edit this paper."
            )
        question = generics.get_object_or_404(
            Question, pk=self.kwargs["question_id"], paper=paper
        )
        serializer.save(question=question)


class QuestionPaperTestCaseDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/exams/papers/{paper_id}/questions/{question_id}/testcases/{pk}/
    PATCH  /api/v1/exams/papers/{paper_id}/questions/{question_id}/testcases/{pk}/
    DELETE /api/v1/exams/papers/{paper_id}/questions/{question_id}/testcases/{pk}/
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get_queryset(self):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not can_faculty_manage_paper(self.request.user, paper, action="view"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You are not authorized to access test cases for this paper.")
        return TestCase.objects.filter(
            question_id=self.kwargs["question_id"],
            question__paper=paper,
        )

    def get_serializer_class(self):
        if self.request.method == "GET":
            return TestCaseAdminSerializer
        return TestCaseCreateUpdateSerializer

    def perform_update(self, serializer):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not paper.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot modify test cases: paper is in '{paper.status}' status. "
                f"Create a new version if revisions are required."
            )
        if not can_faculty_manage_paper(self.request.user, paper, action="edit"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot modify test cases: you are not authorized to edit this paper."
            )
        serializer.save()

    def perform_destroy(self, instance):
        paper = generics.get_object_or_404(QuestionPaper, pk=self.kwargs["paper_id"])
        if not paper.is_editable:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot delete test cases: paper is in '{paper.status}' status. "
                f"Create a new version if revisions are required."
            )
        if not can_faculty_manage_paper(self.request.user, paper, action="edit"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                f"Cannot delete test cases: you are not authorized to edit this paper."
            )
        instance.delete()



# ─── Exam Assignment Views (Chief Admin) ──────────────────────────────────────

class ExamAssignmentListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/exams/{exam_id}/assignments/  — List cohort assignments for this exam
    POST /api/v1/exams/{exam_id}/assignments/  — Assign exam to department/branch/semester/section
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = ExamAssignmentSerializer

    def get_queryset(self):
        return ExamAssignment.objects.filter(
            exam_id=self.kwargs["exam_id"]
        ).select_related("department", "program", "exam").order_by("department", "program")

    def perform_create(self, serializer):
        exam = generics.get_object_or_404(Exam, pk=self.kwargs["exam_id"])
        if (exam.is_published and exam.has_started) or exam.has_sessions:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot add cohort assignments to an exam that has started, is live, or has active/historical student sessions."
            )
        serializer.save(exam=exam)


class ExamAssignmentDetailView(generics.DestroyAPIView):
    """
    DELETE /api/v1/exams/assignments/{id}/  — Remove cohort assignment
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = ExamAssignmentSerializer
    queryset = ExamAssignment.objects.all()

    def perform_destroy(self, instance):
        exam = instance.exam
        if (exam.is_published and exam.has_started) or exam.has_sessions:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(
                "Cannot delete cohort assignments from an exam that has started, is live, or has active/historical student sessions."
            )
        is_academic = (exam.question_paper_id is not None) or (exam.subject_id is not None)
        if exam.is_published and is_academic and exam.academic_assignments.count() <= 1:
            from rest_framework.exceptions import ValidationError
            raise ValidationError(
                "Cannot delete the only cohort assignment of a published academic examination. Unpublish the exam first."
            )
        instance.delete()


# ─── Paper Review & Feedback Views ────────────────────────────────────────────

class ReviewQueueListView(APIView):
    """
    GET /api/v1/exams/papers/review-queue/
    Returns list of finalized approved question papers available for this faculty
    member to review.
    - Paper must be in APPROVED or LOCKED status.
    - Must belong to the academic subject scope of the faculty's active assignment.
    - Section does NOT restrict review visibility.
    - Excludes papers authored by the requesting faculty member.
    - Includes current faculty member's review status (pending, in_progress, submitted).
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request):
        user = request.user
        from .models import QuestionPaper, PaperStatus, PaperReview, ReviewStatus
        from academic.models import FacultySubjectAssignment

        if user.role == "admin":
            papers = QuestionPaper.objects.filter(
                status__in=[PaperStatus.APPROVED, PaperStatus.LOCKED]
            ).select_related("subject", "department", "program", "created_by").order_by("-approved_at", "-updated_at")
        else:
            assigned_subject_ids = FacultySubjectAssignment.objects.filter(
                faculty=user,
                is_active=True,
            ).values_list("subject_id", flat=True).distinct()

            papers = QuestionPaper.objects.filter(
                subject_id__in=assigned_subject_ids,
                status__in=[PaperStatus.APPROVED, PaperStatus.LOCKED],
            ).exclude(
                created_by=user  # Author excluded from reviewing their own paper
            ).select_related("subject", "department", "program", "created_by").order_by("-approved_at", "-updated_at")

        paper_ids = [p.id for p in papers]
        reviews_map = {
            r.paper_id: r
            for r in PaperReview.objects.filter(
                paper_id__in=paper_ids,
                reviewer=user,
            )
        }

        data = []
        for p in papers:
            rev = reviews_map.get(p.id)
            review_status = rev.status if rev else ReviewStatus.PENDING
            data.append({
                "id": p.id,
                "title": p.title,
                "subject_id": p.subject_id,
                "subject_code": p.subject.code,
                "subject_name": p.subject.name,
                "department_id": p.department_id,
                "department_code": p.department.code,
                "program_id": p.program_id,
                "program_code": p.program.code if p.program else None,
                "semester": p.semester,
                "version": p.version,
                "total_marks": p.total_marks,
                "author_id": p.created_by_id,
                "author_name": p.created_by.full_name,
                "author_email": p.created_by.email,
                "paper_status": p.status,
                "review_status": review_status,
                "review_id": rev.id if rev else None,
                "reviewed_at": rev.submitted_at if rev and rev.submitted_at else (rev.updated_at if rev else None),
                "approved_at": p.approved_at,
                "updated_at": p.updated_at,
            })

        return Response({"success": True, "data": data})


class PaperReviewDetailView(APIView):
    """
    GET  /api/v1/exams/papers/{paper_id}/review/  — View paper and current reviewer's feedback state
    POST /api/v1/exams/papers/{paper_id}/review/  — Save draft or submit paper review
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, paper_id):
        paper = generics.get_object_or_404(
            QuestionPaper.objects.select_related("subject", "department", "program", "created_by"),
            pk=paper_id,
        )

        from academic.services import can_faculty_manage_paper
        if not can_faculty_manage_paper(request.user, paper, action="review"):
            if paper.created_by_id == request.user.id:
                return Response(
                    {"success": False, "errors": {"detail": "Paper authors cannot review their own paper."}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response(
                {"success": False, "errors": {"detail": "You are not authorized to review this question paper."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        from .models import PaperReview, ReviewStatus
        rev = PaperReview.objects.filter(
            paper=paper,
            paper_version=paper.version,
            reviewer=request.user,
        ).first()

        questions_data = []
        for q in paper.questions.all().order_by("order"):
            tc_samples = [
                {
                    "order": tc.order,
                    "input_data": tc.input_data,
                    "expected_output": tc.expected_output,
                    "is_hidden": tc.is_hidden,
                    "explanation": tc.explanation,
                }
                for tc in q.test_cases.filter(is_hidden=False).order_by("order")
            ]
            questions_data.append({
                "id": q.id,
                "order": q.order,
                "title": q.title,
                "statement": q.statement,
                "question_type": q.question_type,
                "marks": q.marks,
                "negative_marks": str(q.negative_marks),
                "type_config": q.type_config,
                "input_format": q.input_format,
                "output_format": q.output_format,
                "constraints": q.constraints,
                "notes": q.notes,
                "sample_input": q.sample_input,
                "sample_output": q.sample_output,
                "sample_explanation": q.sample_explanation,
                "test_cases": tc_samples,
            })

        feedback_dict = {}
        if rev:
            for qf in rev.question_feedbacks.all():
                feedback_dict[qf.question_id] = qf.comment

        review_payload = {
            "status": rev.status if rev else ReviewStatus.PENDING,
            "overall_feedback": rev.overall_feedback if rev else "",
            "question_feedbacks": [
                {"question_id": q["id"], "comment": feedback_dict.get(q["id"], "")}
                for q in questions_data
            ],
            "submitted_at": rev.submitted_at if rev else None,
            "updated_at": rev.updated_at if rev else None,
        }

        return Response({
            "success": True,
            "data": {
                "paper": {
                    "id": paper.id,
                    "title": paper.title,
                    "version": paper.version,
                    "status": paper.status,
                    "subject_code": paper.subject.code,
                    "subject_name": paper.subject.name,
                    "department_code": paper.department.code,
                    "program_code": paper.program.code if paper.program else None,
                    "semester": paper.semester,
                    "total_marks": paper.total_marks,
                    "author_name": paper.created_by.full_name,
                    "approved_at": paper.approved_at,
                },
                "questions": questions_data,
                "review": review_payload,
            }
        })

    def post(self, request, paper_id):
        paper = generics.get_object_or_404(QuestionPaper, pk=paper_id)

        from academic.services import can_faculty_manage_paper
        if not can_faculty_manage_paper(request.user, paper, action="review"):
            if paper.created_by_id == request.user.id:
                return Response(
                    {"success": False, "errors": {"detail": "Paper authors cannot review their own paper."}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response(
                {"success": False, "errors": {"detail": "You are not authorized to review this question paper."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        from .serializers import PaperReviewInputSerializer
        ser = PaperReviewInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        from .models import PaperReview, PaperQuestionFeedback, ReviewStatus
        rev, created = PaperReview.objects.get_or_create(
            paper=paper,
            paper_version=paper.version,
            reviewer=request.user,
        )

        if not created and rev.status == ReviewStatus.SUBMITTED and request.user.role != "admin":
            return Response(
                {"success": False, "errors": {"detail": "Review has already been submitted and cannot be modified."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Validate that all question IDs belong strictly to this paper
        valid_question_ids = set(paper.questions.values_list("id", flat=True))
        qf_list = data.get("question_feedbacks", [])
        for item in qf_list:
            qid = item["question_id"]
            if qid not in valid_question_ids:
                return Response(
                    {"success": False, "errors": {"detail": f"Question {qid} does not belong to this question paper version."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        # Update review fields
        rev.overall_feedback = data.get("overall_feedback", "")
        if data.get("submit", False):
            rev.status = ReviewStatus.SUBMITTED
            rev.submitted_at = timezone.now()
        else:
            rev.status = ReviewStatus.IN_PROGRESS
        rev.save()

        # Update/create question feedback items
        for item in qf_list:
            qid = item["question_id"]
            comment = item.get("comment", "").strip()
            PaperQuestionFeedback.objects.update_or_create(
                review=rev,
                question_id=qid,
                defaults={"comment": comment},
            )

        return Response({
            "success": True,
            "message": "Review submitted successfully." if rev.status == ReviewStatus.SUBMITTED else "Review draft saved.",
            "data": {
                "id": rev.id,
                "status": rev.status,
                "overall_feedback": rev.overall_feedback,
                "submitted_at": rev.submitted_at,
            },
        }, status=status.HTTP_200_OK)


class FeedbackReceivedListView(APIView):
    """
    GET /api/v1/exams/papers/feedback-received/
    Lists question paper versions authored by the requesting faculty member
    (or all for Admin) that are approved/locked, along with feedback counts.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request):
        user = request.user
        from .models import QuestionPaper, PaperStatus, PaperReview, PaperQuestionFeedback, ReviewStatus

        if user.role == "admin":
            papers = QuestionPaper.objects.filter(
                status__in=[PaperStatus.APPROVED, PaperStatus.LOCKED],
            ).select_related("subject", "department", "program", "created_by").order_by("-updated_at")
        else:
            papers = QuestionPaper.objects.filter(
                created_by=user,
                status__in=[PaperStatus.APPROVED, PaperStatus.LOCKED],
            ).select_related("subject", "department", "program", "created_by").order_by("-updated_at")

        data = []
        for p in papers:
            reviews = PaperReview.objects.filter(
                paper=p,
                paper_version=p.version,
                status=ReviewStatus.SUBMITTED,
            )
            reviewers_count = reviews.count()
            overall_count = reviews.exclude(overall_feedback="").count()
            q_feedbacks = PaperQuestionFeedback.objects.filter(review__in=reviews).exclude(comment="")
            q_feedback_count = q_feedbacks.count()
            commented_questions_count = q_feedbacks.values("question_id").distinct().count()

            total_feedback_count = overall_count + q_feedback_count

            data.append({
                "id": p.id,
                "title": p.title,
                "subject_code": p.subject.code,
                "subject_name": p.subject.name,
                "department_code": p.department.code,
                "program_code": p.program.code if p.program else None,
                "semester": p.semester,
                "version": p.version,
                "status": p.status,
                "total_feedback_count": total_feedback_count,
                "commented_questions_count": commented_questions_count,
                "reviewers_count": reviewers_count,
                "approved_at": p.approved_at,
                "updated_at": p.updated_at,
            })

        return Response({"success": True, "data": data})


class PaperFeedbackDetailView(APIView):
    """
    GET /api/v1/exams/papers/{paper_id}/feedback/
    Returns question-grouped and overall feedback received on a paper version.
    Author-facing view: paper author (or Chief Admin) only.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request, paper_id):
        paper = generics.get_object_or_404(
            QuestionPaper.objects.select_related("subject", "department", "program", "created_by"),
            pk=paper_id,
        )

        from academic.services import can_faculty_manage_paper
        if not can_faculty_manage_paper(request.user, paper, action="view_feedback"):
            return Response(
                {"success": False, "errors": {"detail": "You are not authorized to view feedback for this question paper."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        from .models import PaperReview, PaperQuestionFeedback, ReviewStatus
        reviews = PaperReview.objects.filter(
            paper=paper,
            paper_version=paper.version,
            status=ReviewStatus.SUBMITTED,
        ).select_related("reviewer")

        # Overall feedbacks
        overall_feedbacks = []
        for r in reviews:
            if r.overall_feedback.strip():
                overall_feedbacks.append({
                    "review_id": r.id,
                    "reviewer_id": r.reviewer_id,
                    "reviewer_name": r.reviewer.full_name,
                    "reviewer_email": r.reviewer.email,
                    "overall_feedback": r.overall_feedback,
                    "status": r.status,
                    "submitted_at": r.submitted_at,
                    "created_at": r.created_at,
                })

        # Question feedbacks grouped by question
        q_feedbacks = PaperQuestionFeedback.objects.filter(
            review__in=reviews
        ).exclude(comment="").select_related("review__reviewer", "question")

        q_map = {}
        for qf in q_feedbacks:
            q_map.setdefault(qf.question_id, []).append({
                "id": qf.id,
                "reviewer_id": qf.review.reviewer_id,
                "reviewer_name": qf.review.reviewer.full_name,
                "reviewer_email": qf.review.reviewer.email,
                "comment": qf.comment,
                "created_at": qf.created_at,
            })

        questions_data = []
        for q in paper.questions.all().order_by("order"):
            questions_data.append({
                "id": q.id,
                "order": q.order,
                "title": q.title,
                "statement": q.statement,
                "question_type": q.question_type,
                "marks": q.marks,
                "feedbacks": q_map.get(q.id, []),
            })

        return Response({
            "success": True,
            "data": {
                "paper": {
                    "id": paper.id,
                    "title": paper.title,
                    "version": paper.version,
                    "status": paper.status,
                    "subject_code": paper.subject.code,
                    "subject_name": paper.subject.name,
                    "department_code": paper.department.code,
                    "program_code": paper.program.code if paper.program else None,
                    "total_marks": paper.total_marks,
                    "author_name": paper.created_by.full_name,
                    "approved_at": paper.approved_at,
                },
                "questions": questions_data,
                "overall_feedbacks": overall_feedbacks,
            }
        })
