"""
Django Admin registration for Academic Hierarchy models.
"""

from django.contrib import admin
from academic.models import (
    Department,
    Program,
    Subject,
    FacultySubjectAssignment,
    StudentAcademicEnrollment,
    EnrollmentProgramMapping,
    StudentAcademicMapping,
)


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "created_at")
    search_fields = ("code", "name")
    list_filter = ("is_active",)


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = ("code", "university_enrollment_program_code", "name", "department", "degree_type", "total_semesters", "is_active")
    search_fields = ("code", "university_enrollment_program_code", "name", "department__code", "department__name")
    list_filter = ("degree_type", "is_active", "department")


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "department", "program", "semester", "credits", "is_active")
    search_fields = ("code", "name", "department__code", "program__code")
    list_filter = ("department", "semester", "is_active")


@admin.register(FacultySubjectAssignment)
class FacultySubjectAssignmentAdmin(admin.ModelAdmin):
    list_display = ("faculty", "subject", "department", "program", "semester", "section", "academic_year", "is_active")
    search_fields = ("faculty__email", "faculty__full_name", "subject__code", "subject__name")
    list_filter = ("department", "section", "academic_year", "is_active")


@admin.register(StudentAcademicEnrollment)
class StudentAcademicEnrollmentAdmin(admin.ModelAdmin):
    list_display = ("student", "roll_number", "department", "program", "current_semester", "academic_year", "is_active")
    search_fields = ("student__email", "student__full_name", "roll_number")
    list_filter = ("department", "program", "current_semester", "is_active")


@admin.register(EnrollmentProgramMapping)
class EnrollmentProgramMappingAdmin(admin.ModelAdmin):
    list_display = ("enrollment_code", "program", "department", "is_active", "created_at")
    search_fields = ("enrollment_code", "program__code", "program__name")
    list_filter = ("is_active", "department")


@admin.register(StudentAcademicMapping)
class StudentAcademicMappingAdmin(admin.ModelAdmin):
    list_display = (
        "student",
        "enrollment_id",
        "year_code",
        "program_code",
        "student_serial",
        "unresolved_entity_type",
        "status",
        "created_at",
        "last_attempted_at",
        "resolved_at",
    )
    search_fields = (
        "student__email",
        "student__full_name",
        "enrollment_id",
        "year_code",
        "program_code",
        "student_serial",
        "department_code",
    )
    list_filter = ("status", "unresolved_entity_type", "resolution_source")
    readonly_fields = (
        "student",
        "enrollment_id",
        "raw_enrollment_id",
        "parsed_data",
        "year_code",
        "program_code",
        "student_serial",
        "created_at",
        "last_attempted_at",
        "resolved_at",
        "conflict_reason",
    )
