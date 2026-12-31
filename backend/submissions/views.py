import logging
from datetime import timedelta
from django.db import transaction, IntegrityError
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdmin, IsStudent, IsFacultyOrAdmin
from config.throttling import CodeRunRateThrottle, SubmissionRateThrottle, ResultsRetrievalRateThrottle
from sessions.models import ExamSession
from sessions.views import get_active_session
from execution.models import ExecutionJob
from .models import Submission, SubmissionVerdict, RunRequest
from .serializers import (
    RunCodeSerializer,
    SubmitCodeSerializer,
    SubmissionSerializer,
    RunRequestSerializer,
    AdminSubmissionSerializer,
)

logger = logging.getLogger(__name__)


class RunCodeView(APIView):
    """
    POST /api/v1/submissions/run/
    Queue a run-code request (not graded, custom stdin).
    Returns run_request_id for polling.
    """
    permission_classes = [IsAuthenticated, IsStudent]
    throttle_classes = [CodeRunRateThrottle]

    def post(self, request):
        session = get_active_session(request.user)
        if not session:
            flagged = ExamSession.objects.filter(
                enrollment__student=request.user,
                is_flagged=True,
            ).order_by("-id").first()
            if flagged:
                return Response(
                    {"success": False, "errors": {"detail": "Exam attempt has been terminated and flagged for proctor review."}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response(
                {"success": False, "errors": {"detail": "No active exam session."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        if session.is_expired:
            session.time_out()
            return Response(
                {"success": False, "errors": {"detail": "Exam session expired."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        exam = session.enrollment.exam
        if not exam.has_started:
            return Response(
                {"success": False, "errors": {"detail": "Examination has not started yet."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        if exam.has_ended and session.expires_at <= timezone.now():
            return Response(
                {"success": False, "errors": {"detail": "Exam has ended — execution rejected."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        if getattr(session, "is_flagged", False) or session.status != ExamSession.Status.ACTIVE:
            return Response(
                {"success": False, "errors": {"detail": "Exam attempt has been terminated and flagged for proctor review."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        ser = RunCodeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        from exams.models import Question, QuestionType
        try:
            question = Question.objects.get(
                pk=data["question_id"],
                exam=session.enrollment.exam,
            )
        except Question.DoesNotExist:
            return Response(
                {"success": False, "errors": {"detail": "Question not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        sub_lang = (data.get("language") or "").strip()
        sub_code = data.get("code") or ""
        scaffold_mode = question.type_config.get("scaffold_mode") or ("multi_file" if question.question_type == QuestionType.DJANGO else "single_file")
        is_multi_file = (scaffold_mode == "multi_file")

        if not is_multi_file and isinstance(sub_code, str) and sub_code.strip().startswith("{") and sub_code.strip().endswith("}"):
            try:
                import json
                c_dict = json.loads(sub_code)
                if isinstance(c_dict, dict) and c_dict:
                    is_multi_file = True
            except Exception:
                pass

        if is_multi_file:
            import json
            from exams.scaffold import validate_and_reconstruct_multi_file
            try:
                files_dict = json.loads(sub_code) if isinstance(sub_code, str) else sub_code
            except Exception:
                files_dict = {}
            is_valid, reconstructed, err_msg = validate_and_reconstruct_multi_file(question, files_dict)
            if not is_valid:
                return Response(
                    {"success": False, "errors": {"files": err_msg or "Protected project files were modified."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            final_code = json.dumps(reconstructed)
        else:
            from exams.scaffold import validate_and_reconstruct_single_file
            is_valid, reconstructed_code, err_msg = validate_and_reconstruct_single_file(question, sub_code, sub_lang)
            if not is_valid:
                return Response(
                    {"success": False, "errors": {"code": err_msg or "Protected code was modified."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            final_code = reconstructed_code

        run = RunRequest.objects.create(
            session=session,
            question=question,
            language=sub_lang,
            code=final_code,
            stdin=data["stdin"],
        )
        job = ExecutionJob.objects.create(
            job_type=ExecutionJob.JobType.RUN,
            run_request=run,
        )

        from execution.tasks import execute_run_request
        task = execute_run_request.apply_async(
            args=[run.pk],
            queue="execution",
        )
        ExecutionJob.objects.filter(pk=job.pk).update(celery_task_id=task.id)
        RunRequest.objects.filter(pk=run.pk).update(celery_task_id=task.id)

        return Response({
            "success": True,
            "data": {"run_request_id": run.pk, "status": "queued"},
        }, status=status.HTTP_202_ACCEPTED)



class RunCodeStatusView(APIView):
    """
    GET /api/v1/submissions/run/{run_id}/
    Poll status of a run-code request.
    """
    permission_classes = [IsAuthenticated, IsStudent]

    def get(self, request, run_id):
        session = get_active_session(request.user)
        if not session:
            return Response(
                {"success": False, "errors": {"detail": "No active session."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            run = RunRequest.objects.get(pk=run_id, session=session)
        except RunRequest.DoesNotExist:
            return Response(
                {"success": False, "errors": {"detail": "Run request not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = RunRequestSerializer(run)
        return Response({"success": True, "data": serializer.data})


class SubmitCodeView(APIView):
    """
    POST /api/v1/submissions/submit/
    Submit code for grading against hidden test cases.
    Validates session is active and within exam window.
    """
    permission_classes = [IsAuthenticated, IsStudent]
    throttle_classes = [SubmissionRateThrottle]

    def post(self, request):
        # Security: reject client attempts to inject evaluation metadata or correct answers
        forbidden_keys = {
            "score", "marks", "max_score", "verdict", "status", "negative_marks",
            "correct_answer", "correct_value", "is_correct", "evaluator_type", "accepted_answers"
        }
        injected = forbidden_keys.intersection(request.data.keys())
        if injected:
            key = next(iter(injected))
            return Response(
                {"success": False, "errors": {key: f"Client cannot supply evaluation field '{key}'."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ser = SubmitCodeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        idempotency_key = (
            data.get("idempotency_key")
            or request.headers.get("Idempotency-Key")
            or request.headers.get("X-Idempotency-Key")
            or ""
        ).strip() or None

        session = get_active_session(request.user)
        if not session:
            flagged = ExamSession.objects.filter(
                enrollment__student=request.user,
                is_flagged=True,
            ).order_by("-id").first()
            if flagged:
                return Response(
                    {"success": False, "errors": {"detail": "Exam attempt has been terminated and flagged for proctor review."}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return Response(
                {"success": False, "errors": {"detail": "No active exam session."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Double-check exam window (server-authoritative)
        exam = session.enrollment.exam
        if not exam.has_started:
            return Response(
                {"success": False, "errors": {"detail": "Examination has not started yet."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        if exam.has_ended and session.expires_at <= timezone.now():
            return Response(
                {"success": False, "errors": {"detail": "Exam has ended — submission rejected."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        from exams.models import Question, QuestionType
        try:
            question = Question.objects.get(
                pk=data["question_id"],
                exam=exam,
            )
        except Question.DoesNotExist:
            return Response(
                {"success": False, "errors": {"detail": "Question not found."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        with transaction.atomic():
            locked_session = ExamSession.objects.select_for_update().get(pk=session.pk)

            if locked_session.is_expired:
                locked_session.auto_submit(reason="Exam timer expired")
                return Response(
                    {"success": False, "errors": {"detail": "Exam session expired."}},
                    status=status.HTTP_403_FORBIDDEN,
                )

            if getattr(locked_session, "is_flagged", False) or locked_session.status != ExamSession.Status.ACTIVE:
                return Response(
                    {"success": False, "errors": {"detail": "Exam attempt has been terminated and flagged for proctor review."}},
                    status=status.HTTP_403_FORBIDDEN,
                )

            # 1. Idempotency key check
            if idempotency_key:
                existing = Submission.objects.filter(
                    session=locked_session,
                    idempotency_key=idempotency_key,
                ).first()
                if existing:
                    return Response({
                        "success": True,
                        "data": {
                            "submission_id": existing.pk,
                            "status": existing.status or existing.verdict,
                            "verdict": existing.verdict,
                            "score": float(existing.score) if existing.score is not None else None,
                            "max_score": float(existing.max_score) if existing.max_score is not None else float(question.marks),
                            "is_correct": existing.is_correct,
                            "idempotent_replay": True,
                        },
                    }, status=status.HTTP_200_OK)

            # 2. Universal Non-Coding Questions evaluation
            # 2. Universal Non-Coding Questions evaluation
            if question.question_type not in (QuestionType.CODING, QuestionType.SQL, QuestionType.DJANGO):
                answer_payload = data.get("answer")
                if answer_payload is None:
                    from sessions.models import AnswerDraft
                    draft = AnswerDraft.objects.filter(session=locked_session, question=question).first()
                    answer_payload = draft.answer_payload if draft else {}

                # Security & Schema Validation
                from sessions.validators import validate_answer_for_question
                validate_answer_for_question(question, answer_payload)

                from evaluation.dispatcher import evaluate_answer
                from evaluation.aggregation import aggregate_exam_score

                eval_result = evaluate_answer(question, answer_payload, session=locked_session)
                verdict_str = str(eval_result.get("verdict", "WRONG_ANSWER")).lower()
                if verdict_str == "correct":
                    v_enum = SubmissionVerdict.CORRECT
                elif verdict_str == "partial":
                    v_enum = SubmissionVerdict.PARTIAL
                elif verdict_str == "manual_review":
                    v_enum = SubmissionVerdict.MANUAL_REVIEW
                elif verdict_str == "unanswered":
                    v_enum = SubmissionVerdict.UNANSWERED
                else:
                    v_enum = SubmissionVerdict.WRONG_ANSWER

                sub = Submission.objects.create(
                    session=locked_session,
                    question=question,
                    answer_payload=answer_payload,
                    verdict=v_enum,
                    status=eval_result.get("status", "EVALUATED"),
                    score=eval_result.get("score"),
                    max_score=eval_result.get("max_score"),
                    is_correct=eval_result.get("is_correct"),
                    feedback=eval_result.get("feedback") or "",
                    idempotency_key=idempotency_key,
                )

                from sessions.models import AnswerDraft
                AnswerDraft.objects.update_or_create(
                    session=locked_session,
                    question=question,
                    defaults={"answer_payload": answer_payload},
                )

                aggregate_exam_score(locked_session)

                return Response({
                    "success": True,
                    "data": {
                        "submission_id": sub.pk,
                        "status": sub.status,
                        "verdict": sub.verdict,
                        "score": float(sub.score) if sub.score is not None else None,
                        "max_score": float(sub.max_score) if sub.max_score is not None else float(question.marks),
                        "is_correct": sub.is_correct,
                    },
                }, status=status.HTTP_200_OK)

            # 3. Coding / SQL / Django Questions Flow (Scaffold Validation + Reconstruction + Celery execution)
            sub_lang = (data.get("language") or "").strip()
            sub_code = data.get("code") or ""
            sub_answer = data.get("answer") or {}

            if isinstance(sub_answer, dict):
                if not sub_lang and sub_answer.get("language"):
                    sub_lang = str(sub_answer.get("language")).strip()
                if not sub_code and sub_answer.get("code"):
                    sub_code = sub_answer.get("code")

            if not sub_lang:
                if question.question_type == QuestionType.DJANGO:
                    sub_lang = "django"
                elif question.question_type == QuestionType.SQL:
                    sub_lang = "sql"
                elif question.allowed_languages and len(question.allowed_languages) > 0:
                    sub_lang = question.allowed_languages[0]
                else:
                    sub_lang = "python3"

            scaffold_mode = question.type_config.get("scaffold_mode") or ("multi_file" if question.question_type == QuestionType.DJANGO else "single_file")
            is_multi_file = (scaffold_mode == "multi_file") or (isinstance(sub_answer, dict) and "files" in sub_answer)

            if not is_multi_file and isinstance(sub_code, str) and sub_code.strip().startswith("{") and sub_code.strip().endswith("}"):
                try:
                    import json
                    c_dict = json.loads(sub_code)
                    if isinstance(c_dict, dict) and c_dict:
                        is_multi_file = True
                except Exception:
                    pass

            if is_multi_file:
                import json
                from exams.scaffold import validate_and_reconstruct_multi_file
                if isinstance(sub_answer, dict) and "files" in sub_answer:
                    files_dict = sub_answer["files"]
                else:
                    try:
                        files_dict = json.loads(sub_code) if isinstance(sub_code, str) else sub_code
                    except Exception:
                        files_dict = {}

                is_valid, reconstructed, err_msg = validate_and_reconstruct_multi_file(question, files_dict)
                if not is_valid:
                    return Response(
                        {"success": False, "errors": {"files": err_msg or "Protected project files were modified."}},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                final_code = json.dumps(reconstructed)
                final_payload = {"language": sub_lang, "files": files_dict, "reconstructed_files": reconstructed}
            else:
                from exams.scaffold import validate_and_reconstruct_single_file
                is_valid, reconstructed_code, err_msg = validate_and_reconstruct_single_file(question, sub_code, sub_lang)
                if not is_valid:
                    return Response(
                        {"success": False, "errors": {"code": err_msg or "Protected code was modified."}},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                final_code = reconstructed_code
                final_payload = {"language": sub_lang, "code": sub_code, "reconstructed_code": reconstructed_code}

            # Sync latest answer draft
            from sessions.models import AnswerDraft
            AnswerDraft.objects.update_or_create(
                session=locked_session,
                question=question,
                defaults={"answer_payload": final_payload},
            )

            recent = Submission.objects.filter(
                session=locked_session,
                question=question,
                language=sub_lang,
                code=final_code,
                submitted_at__gte=timezone.now() - timedelta(seconds=3),
            ).first()
            if recent:
                return Response({
                    "success": True,
                    "data": {
                        "submission_id": recent.pk,
                        "status": recent.verdict,
                        "idempotent_replay": True,
                    },
                }, status=status.HTTP_200_OK)

            try:
                sub = Submission.objects.create(
                    session=locked_session,
                    question=question,
                    language=sub_lang,
                    code=final_code,
                    answer_payload=final_payload,
                    verdict=SubmissionVerdict.PENDING,
                    status="PENDING",
                    max_score=question.marks,
                    idempotency_key=idempotency_key,
                )

            except IntegrityError:
                if idempotency_key:
                    existing = Submission.objects.filter(
                        session=locked_session,
                        idempotency_key=idempotency_key,
                    ).first()
                    if existing:
                        return Response({
                            "success": True,
                            "data": {
                                "submission_id": existing.pk,
                                "status": existing.verdict,
                                "idempotent_replay": True,
                            },
                        }, status=status.HTTP_200_OK)
                raise

            job = ExecutionJob.objects.create(
                job_type=ExecutionJob.JobType.SUBMIT,
                submission=sub,
            )

            from execution.tasks import execute_submission
            task = execute_submission.apply_async(
                args=[sub.pk],
                queue="execution",
            )
            ExecutionJob.objects.filter(pk=job.pk).update(celery_task_id=task.id)
            Submission.objects.filter(pk=sub.pk).update(celery_task_id=task.id)

        logger.info(
            "Submission %d queued for student %d, question %d, lang %s (key=%s)",
            sub.pk, request.user.pk, question.pk, data["language"], idempotency_key,
        )
        return Response({
            "success": True,
            "data": {"submission_id": sub.pk, "status": "queued"},
        }, status=status.HTTP_202_ACCEPTED)


class SubmissionStatusView(APIView):
    """
    GET /api/v1/submissions/{submission_id}/
    Poll status and results of a submission.
    - Students may view only their own submissions.
    - Faculty may view only submissions from their authorized section(s).
    - Admins have global access.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, submission_id):
        user = request.user
        if user.role == "student":
            session = get_active_session(user)
            if not session:
                # Allow viewing past submissions after session ends
                try:
                    sub = Submission.objects.get(
                        pk=submission_id,
                        session__enrollment__student=user,
                    )
                except Submission.DoesNotExist:
                    return Response(
                        {"success": False, "errors": {"detail": "Submission not found."}},
                        status=status.HTTP_404_NOT_FOUND,
                    )
            else:
                try:
                    sub = Submission.objects.get(pk=submission_id, session=session)
                except Submission.DoesNotExist:
                    return Response(
                        {"success": False, "errors": {"detail": "Submission not found."}},
                        status=status.HTTP_404_NOT_FOUND,
                    )
            serializer = SubmissionSerializer(sub)
            return Response({"success": True, "data": serializer.data})

        elif user.role == "faculty":
            sub = generics.get_object_or_404(
                Submission.objects.select_related(
                    "session__enrollment__exam",
                    "session__enrollment__student",
                    "question",
                ),
                pk=submission_id,
            )
            from grading.authorization import can_faculty_access_student_result
            if not can_faculty_access_student_result(user, sub.session.enrollment):
                return Response(
                    {"success": False, "errors": {"detail": "You do not have permission to view submissions from this section."}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            serializer = AdminSubmissionSerializer(sub)
            return Response({"success": True, "data": serializer.data})

        elif user.role == "admin":
            sub = generics.get_object_or_404(
                Submission.objects.select_related(
                    "session__enrollment__exam",
                    "session__enrollment__student",
                    "question",
                ),
                pk=submission_id,
            )
            serializer = AdminSubmissionSerializer(sub)
            return Response({"success": True, "data": serializer.data})

        return Response(
            {"success": False, "errors": {"detail": "Permission denied."}},
            status=status.HTTP_403_FORBIDDEN,
        )


class StudentSubmissionListView(generics.ListAPIView):
    """
    GET /api/v1/submissions/my/
    Student's own submissions (all exams).
    """
    permission_classes = [IsAuthenticated, IsStudent]
    serializer_class = SubmissionSerializer

    def get_queryset(self):
        return Submission.objects.filter(
            session__enrollment__student=self.request.user,
        ).order_by("-submitted_at")


# ─── Admin & Faculty views ───────────────────────────────────────────────────

class AdminSubmissionListView(generics.ListAPIView):
    """
    GET /api/v1/submissions/?exam_id=&student_id=&verdict=&section=
    Admin: view all submissions with filters.
    Faculty: view submissions strictly scoped to their authorized section(s).
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]
    serializer_class = AdminSubmissionSerializer

    def get_queryset(self):
        user = self.request.user
        qs = Submission.objects.select_related(
            "session__enrollment__student",
            "session__enrollment__student__academic_profile",
            "question",
        ).order_by("-submitted_at")

        exam_id = self.request.query_params.get("exam_id")

        if user.role == "admin":
            if exam_id:
                qs = qs.filter(session__enrollment__exam_id=exam_id)
        else:
            # Faculty
            from grading.authorization import can_faculty_access_exam, get_accessible_enrollments
            from exams.models import Exam
            from academic.models import FacultySubjectAssignment

            if exam_id:
                exam = generics.get_object_or_404(Exam, pk=exam_id)
                if not can_faculty_access_exam(user, exam):
                    return Submission.objects.none()
                accessible = get_accessible_enrollments(user, exam)
                qs = qs.filter(session__enrollment__in=accessible)
            else:
                assigned_subject_ids = FacultySubjectAssignment.objects.filter(
                    faculty=user, is_active=True
                ).values_list("subject_id", flat=True)
                exams = Exam.objects.filter(subject_id__in=assigned_subject_ids)
                accessible_enrollment_ids = []
                for exam in exams:
                    accessible_enrollment_ids.extend(
                        get_accessible_enrollments(user, exam).values_list("id", flat=True)
                    )
                qs = qs.filter(session__enrollment_id__in=accessible_enrollment_ids)

        student_id = self.request.query_params.get("student_id")
        if student_id:
            qs = qs.filter(session__enrollment__student_id=student_id)

        section = self.request.query_params.get("section")
        if section:
            qs = qs.filter(session__enrollment__student__academic_profile__section__iexact=section.strip())

        verdict = self.request.query_params.get("verdict")
        if verdict:
            qs = qs.filter(verdict=verdict)

        return qs


# ─── Student History View ──────────────────────────────────────────────────────

class StudentHistoryView(generics.ListAPIView):
    """
    GET /api/v1/submissions/history/

    Returns the authenticated student's complete submission history enriched
    with exam and question context.

    Security invariants:
      - IsAuthenticated + IsStudent only.
      - Ownership enforced via session__enrollment__student=request.user.
      - Client cannot inject a student_id — ownership is always server-derived.
      - answer_payload is NOT returned (it contains the student's raw answer code).
      - Hidden test-case stdout/stderr is already redacted in SubmissionSerializer.
      - Exam questions from unpublished exams are still visible here only if the
        student has a submission (they already saw the question during the exam).
        No additional question content (statements, test cases) is returned.

    Supports query filters (all optional):
      - exam_id: filter to a specific exam
      - verdict: filter by verdict string
      - question_type: filter by question type (coding, mcq_single, etc.)
    """
    permission_classes = [IsAuthenticated, IsStudent]
    serializer_class = SubmissionSerializer
    throttle_classes = [ResultsRetrievalRateThrottle]

    def get_queryset(self):
        student = self.request.user
        qs = (
            Submission.objects
            .filter(session__enrollment__student=student)
            .select_related(
                "session__enrollment__exam",
                "session__enrollment__exam__subject",
                "question",
            )
            .order_by("-submitted_at")
        )

        exam_id = self.request.query_params.get("exam_id")
        if exam_id:
            qs = qs.filter(session__enrollment__exam_id=exam_id)

        verdict = self.request.query_params.get("verdict")
        if verdict:
            v_lower = verdict.lower().strip()
            if v_lower in ("accepted", "correct"):
                qs = qs.filter(verdict__in=["accepted", "correct"])
            elif v_lower in ("wrong_answer", "incorrect"):
                qs = qs.filter(verdict__in=["wrong_answer", "incorrect"])
            else:
                qs = qs.filter(verdict=verdict)

        question_type = self.request.query_params.get("question_type")
        if question_type:
            qs = qs.filter(question__question_type=question_type)

        return qs

    def list(self, request, *args, **kwargs):
        qs = self.get_queryset()
        data = []
        for sub in qs:
            exam = sub.session.enrollment.exam
            question = sub.question
            data.append({
                # Submission identity
                "submission_id": sub.pk,
                # Exam context
                "exam_id": exam.pk,
                "exam_title": exam.title,
                "subject": exam.subject.name if exam.subject else None,
                "scheduled_start": exam.scheduled_start.isoformat(),
                # Question context
                "question_id": question.pk,
                "question_title": question.title,
                "question_type": question.question_type,
                "question_order": question.order,
                "marks": float(question.marks),
                # Submission result
                "language": sub.language,
                "verdict": sub.verdict,
                "score": float(sub.score) if sub.score is not None else None,
                "max_score": float(sub.max_score) if sub.max_score is not None else None,
                "passed_test_cases": sub.passed_test_cases,
                "total_test_cases": sub.total_test_cases,
                "status": sub.status,
                "submitted_at": sub.submitted_at.isoformat(),
                "judged_at": sub.judged_at.isoformat() if sub.judged_at else None,
            })
        return Response({"success": True, "count": len(data), "data": data})
