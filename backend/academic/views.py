"""
Academic views — Chief Admin management and Scoped Faculty views.
"""

import logging
from django.db import transaction
from django.db.models import ProtectedError, Q
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdmin, IsFaculty, IsFacultyOrAdmin
from academic.models import (
    Department,
    Program,
    Subject,
    FacultySubjectAssignment,
    StudentAcademicEnrollment,
    EnrollmentProgramMapping,
    StudentAcademicMapping,
    MappingStatus,
)
from academic.serializers import (
    DepartmentSerializer,
    ProgramSerializer,
    SubjectSerializer,
    FacultySubjectAssignmentSerializer,
    StudentAcademicEnrollmentSerializer,
    EnrollmentProgramMappingSerializer,
    StudentAcademicMappingSerializer,
)
from academic.mapping_service import reconcile_pending_academic_mappings

logger = logging.getLogger(__name__)


# ─── Chief Admin: Department Management ──────────────────────────────────────

class DepartmentListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/academic/departments/  — List all departments
    POST /api/v1/academic/departments/  — Create department (Chief Admin)
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]
    serializer_class = DepartmentSerializer
    queryset = Department.objects.all().order_by("code")

    def perform_create(self, serializer):
        if self.request.user.role != "admin":
            raise PermissionDenied("Only Chief Admin can create departments.")
        serializer.save()


class DepartmentDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    /api/v1/academic/departments/{id}/
    PUT    /api/v1/academic/departments/{id}/
    DELETE /api/v1/academic/departments/{id}/
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = DepartmentSerializer
    queryset = Department.objects.all()

    def perform_destroy(self, instance):
        if instance.enrolled_students.exists():
            raise ValidationError({
                "detail": f"Cannot delete department '{instance.name}' because {instance.enrolled_students.count()} student(s) are actively enrolled in it. Reassign or remove enrolled students first."
            })

        cascade = self.request.query_params.get("cascade") in ("true", "1", "True") or self.request.query_params.get("force") in ("true", "1", "True")

        # Check for linked question papers or exams within department
        has_linked_papers = False
        if hasattr(instance, "question_papers") and instance.question_papers.exists():
            has_linked_papers = True
        for s in instance.subjects.all():
            if (hasattr(s, "question_papers") and s.question_papers.exists()) or (hasattr(s, "exams") and s.exams.exists()):
                has_linked_papers = True
                break

        if has_linked_papers:
            raise ValidationError({
                "detail": f"Cannot delete department '{instance.name}' because active question papers or exams are linked to its subjects."
            })

        if not cascade:
            if instance.programs.exists():
                raise ValidationError({
                    "detail": f"Cannot delete department '{instance.name}' because it contains {instance.programs.count()} program(s). Delete or reassign programs first, or confirm cascade delete."
                })
            if instance.subjects.exists():
                raise ValidationError({
                    "detail": f"Cannot delete department '{instance.name}' because it contains {instance.subjects.count()} subject(s). Delete or reassign subjects first, or confirm cascade delete."
                })

        try:
            with transaction.atomic():
                if cascade:
                    FacultySubjectAssignment.objects.filter(
                        Q(department=instance) | Q(program__department=instance) | Q(subject__department=instance)
                    ).delete()
                    instance.subjects.all().delete()
                    instance.programs.all().delete()
                instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": f"Cannot delete department '{instance.name}' because it is referenced by protected academic records."
            })


# ─── Chief Admin: Program / Branch Management ────────────────────────────────

class ProgramListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/academic/programs/  — List programs
    POST /api/v1/academic/programs/  — Create program (Chief Admin)
    """
    serializer_class = ProgramSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), IsAdmin()]
        return [IsAuthenticated(), IsFacultyOrAdmin()]

    def get_queryset(self):
        dept_id = self.request.query_params.get("department")
        qs = Program.objects.all().select_related("department").order_by("code")
        if dept_id:
            qs = qs.filter(department_id=dept_id)
        return qs

    def perform_create(self, serializer):
        if self.request.user.role != "admin":
            raise PermissionDenied("Only Chief Admin can create academic programs.")
        serializer.save()


class ProgramDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = ProgramSerializer
    queryset = Program.objects.all()

    def perform_destroy(self, instance):
        if instance.enrolled_students.exists():
            raise ValidationError({
                "detail": f"Cannot delete program '{instance.name}' because {instance.enrolled_students.count()} student(s) are actively enrolled in it. Reassign or remove enrolled students first."
            })

        cascade = self.request.query_params.get("cascade") in ("true", "1", "True") or self.request.query_params.get("force") in ("true", "1", "True")

        # Check for linked question papers or exams within this program
        has_linked_papers = False
        for s in instance.subjects.all():
            if (hasattr(s, "question_papers") and s.question_papers.exists()) or (hasattr(s, "exams") and s.exams.exists()):
                has_linked_papers = True
                break

        if has_linked_papers:
            raise ValidationError({
                "detail": f"Cannot delete program '{instance.name}' because active question papers or exams are linked to its subjects."
            })

        if instance.subjects.exists() and not cascade:
            raise ValidationError({
                "detail": f"Cannot delete program '{instance.name}' because it contains {instance.subjects.count()} subject(s). Delete or reassign subjects first, or confirm cascade delete."
            })

        try:
            with transaction.atomic():
                if cascade:
                    FacultySubjectAssignment.objects.filter(
                        Q(program=instance) | Q(subject__program=instance)
                    ).delete()
                    instance.subjects.all().delete()
                instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": f"Cannot delete program '{instance.name}' because it is referenced by protected academic records."
            })


# ─── Chief Admin: Subject Management ─────────────────────────────────────────

class SubjectListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/academic/subjects/  — List subjects
    POST /api/v1/academic/subjects/  — Create subject (Chief Admin)
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]
    serializer_class = SubjectSerializer

    def get_queryset(self):
        qs = Subject.objects.all().select_related("department", "program").order_by("code")
        dept_id = self.request.query_params.get("department")
        program_id = self.request.query_params.get("program")
        semester = self.request.query_params.get("semester")

        # Strict parent-child relational check to prevent data leaks across departments
        if dept_id and program_id:
            if not Program.objects.filter(id=program_id, department_id=dept_id).exists():
                return qs.none()

        if program_id and semester:
            prog = Program.objects.filter(id=program_id).first()
            if prog and int(semester) > prog.total_semesters:
                return qs.none()

        if dept_id:
            qs = qs.filter(department_id=dept_id)
        if program_id:
            qs = qs.filter(program_id=program_id)
        if semester:
            qs = qs.filter(semester=semester)
        return qs

    def perform_create(self, serializer):
        if self.request.user.role != "admin":
            raise PermissionDenied("Only Chief Admin can create subjects.")
        serializer.save()


class SubjectDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = SubjectSerializer
    queryset = Subject.objects.all()

    def perform_destroy(self, instance):
        qp_count = instance.question_papers.count() if hasattr(instance, "question_papers") else 0
        exam_count = instance.exams.count() if hasattr(instance, "exams") else 0
        if qp_count > 0 or exam_count > 0:
            raise ValidationError({
                "detail": f"Cannot delete subject '{instance.name}' because {qp_count} question paper(s) and {exam_count} exam(s) are linked to it. Delete or reassign question papers and exams first."
            })

        has_active_assignments = instance.faculty_assignments.filter(is_active=True).exists()
        cascade = self.request.query_params.get("cascade") in ("true", "1", "True") or self.request.query_params.get("force") in ("true", "1", "True")

        if has_active_assignments and not cascade:
            raise ValidationError({
                "detail": f"Cannot delete subject '{instance.name}' because it has active faculty assignments. Reassign or revoke faculty assignments first, or confirm cascade delete."
            })

        try:
            with transaction.atomic():
                instance.faculty_assignments.all().delete()
                instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": f"Cannot delete subject '{instance.name}' because it is referenced by protected academic records."
            })


# ─── Chief Admin: Faculty Assignments ────────────────────────────────────────

class FacultySubjectAssignmentListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/academic/faculty-assignments/  — List assignments (filter by faculty or subject)
    POST /api/v1/academic/faculty-assignments/  — Assign faculty to subject (Chief Admin)
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = FacultySubjectAssignmentSerializer

    def get_queryset(self):
        qs = FacultySubjectAssignment.objects.all().select_related("faculty", "department", "program", "subject")
        faculty_id = self.request.query_params.get("faculty")
        subject_id = self.request.query_params.get("subject")
        dept_id = self.request.query_params.get("department")
        program_id = self.request.query_params.get("program")
        semester = self.request.query_params.get("semester")
        section = self.request.query_params.get("section")

        # Strict parent-child relational check
        if dept_id and program_id:
            if not Program.objects.filter(id=program_id, department_id=dept_id).exists():
                return qs.none()

        if dept_id:
            qs = qs.filter(department_id=dept_id)
        if program_id:
            qs = qs.filter(program_id=program_id)
        if semester:
            qs = qs.filter(semester=semester)
        if section:
            qs = qs.filter(section__iexact=section.strip())
        if faculty_id:
            qs = qs.filter(faculty_id=faculty_id)
        if subject_id:
            qs = qs.filter(subject_id=subject_id)
        return qs.order_by("-id")


class FacultySubjectAssignmentDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = FacultySubjectAssignmentSerializer
    queryset = FacultySubjectAssignment.objects.all()


# ─── Chief Admin: Student Enrollments ────────────────────────────────────────

class StudentAcademicEnrollmentListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/academic/student-enrollments/  — List student enrollments
    POST /api/v1/academic/student-enrollments/  — Enroll student into academic cohort (Chief Admin)
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = StudentAcademicEnrollmentSerializer

    def get_queryset(self):
        qs = StudentAcademicEnrollment.objects.all().select_related("student", "department", "program")
        dept_id = self.request.query_params.get("department")
        program_id = self.request.query_params.get("program")
        semester = self.request.query_params.get("semester") or self.request.query_params.get("current_semester")

        # Strict parent-child relational check
        if dept_id and program_id:
            if not Program.objects.filter(id=program_id, department_id=dept_id).exists():
                return qs.none()

        if dept_id:
            qs = qs.filter(department_id=dept_id)
        if program_id:
            qs = qs.filter(program_id=program_id)
        if semester:
            qs = qs.filter(current_semester=semester)
        return qs.order_by("roll_number")


class StudentAcademicEnrollmentDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = StudentAcademicEnrollmentSerializer
    queryset = StudentAcademicEnrollment.objects.all()

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({
                "detail": f"Cannot remove student '{instance.student.full_name}' from this cohort because active academic records depend on this enrollment."
            })


# ─── Scoped Faculty Endpoints ────────────────────────────────────────────────

class FacultyMySubjectsView(APIView):
    """
    GET /api/v1/academic/faculty/my-subjects/
    Returns the subjects actively assigned to the authenticated faculty member.
    """
    permission_classes = [IsAuthenticated, IsFacultyOrAdmin]

    def get(self, request):
        user = request.user
        if user.role == "admin":
            # Chief Admin sees all subjects
            subjects = Subject.objects.all().select_related("department", "program").order_by("code")
            serializer = SubjectSerializer(subjects, many=True)
            return Response({"success": True, "data": serializer.data})

        assignments = FacultySubjectAssignment.objects.filter(
            faculty=user,
            is_active=True,
        ).select_related("subject", "department", "program")

        subjects_data = []
        for a in assignments:
            subjects_data.append({
                "assignment_id": a.id,
                "subject_id": a.subject.id,
                "subject": a.subject.id,
                "id": a.subject.id,
                "code": a.subject.code,
                "name": a.subject.name,
                "subject_code": a.subject.code,
                "subject_name": a.subject.name,
                "department_id": a.department.id,
                "department": a.department.id,
                "department_code": a.department.code,
                "department_name": a.department.name,
                "program_id": a.program.id if a.program else None,
                "program": a.program.id if a.program else None,
                "program_code": a.program.code if a.program else None,
                "program_name": a.program.name if a.program else None,
                "semester": a.semester,
                "section": a.section,
                "academic_year": a.academic_year,
            })

        return Response({"success": True, "data": subjects_data})


# ─── Enrollment-ID Academic Mapping & Reconciliation ─────────────────────────

class EnrollmentProgramMappingListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/academic/enrollment-mappings/  — List all enrollment code mappings
    POST /api/v1/academic/enrollment-mappings/  — Create an enrollment code mapping (Admin only)
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = EnrollmentProgramMappingSerializer
    queryset = EnrollmentProgramMapping.objects.all().select_related("program", "department").order_by("enrollment_code")


class EnrollmentProgramMappingDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET/PUT/PATCH/DELETE /api/v1/academic/enrollment-mappings/<int:pk>/
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = EnrollmentProgramMappingSerializer
    queryset = EnrollmentProgramMapping.objects.all().select_related("program", "department")


class StudentAcademicMappingListView(generics.ListAPIView):
    """
    GET /api/v1/academic/student-mappings/
    Lists student academic mapping records with optional filters:
    - ?status=PENDING | RESOLVED | CONFLICT | INVALID
    - ?search=query (email, full_name, enrollment_id, program_code)
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = StudentAcademicMappingSerializer

    def get_queryset(self):
        qs = StudentAcademicMapping.objects.all().select_related("student", "academic_enrollment").order_by("-created_at")
        status_param = self.request.query_params.get("status")
        if status_param and status_param.upper() in MappingStatus.values:
            qs = qs.filter(status=status_param.upper())

        search = self.request.query_params.get("search")
        if search:
            query = search.strip()
            qs = qs.filter(
                Q(student__email__icontains=query)
                | Q(student__full_name__icontains=query)
                | Q(enrollment_id__icontains=query)
                | Q(program_code__icontains=query)
            )
        return qs


class StudentAcademicMappingDetailView(generics.RetrieveAPIView):
    """
    GET /api/v1/academic/student-mappings/<int:pk>/
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = StudentAcademicMappingSerializer
    queryset = StudentAcademicMapping.objects.all().select_related("student", "academic_enrollment")


class AcademicReconciliationTriggerView(APIView):
    """
    POST /api/v1/academic/student-mappings/reconcile/
    Trigger automatic reconciliation on pending student academic mappings.
    Optional JSON payload:
    - program_id: int
    - program_code: str
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        program_id = request.data.get("program_id")
        program_code = request.data.get("program_code")

        target_program = None
        if program_id:
            try:
                target_program = Program.objects.get(pk=program_id, is_active=True)
            except Program.DoesNotExist:
                raise ValidationError({"program_id": f"Program id {program_id} does not exist."})
        elif program_code:
            target_program = Program.objects.filter(code__iexact=program_code.strip(), is_active=True).first()

        result = reconcile_pending_academic_mappings(
            program=target_program,
            code=program_code if not target_program else None,
            actor_email=request.user.email,
        )

        return Response({
            "success": True,
            "data": result,
            "message": f"Reconciliation finished. {result['reconciled_count']} record(s) resolved, {result['still_pending_count']} pending, {result['conflict_count']} conflict(s).",
        })
