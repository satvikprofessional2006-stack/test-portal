"""
Serializers for Academic hierarchy entities.
"""

from django.db import models
from rest_framework import serializers
from accounts.models import User, UserRole
from academic.models import (
    Department,
    Program,
    Subject,
    FacultySubjectAssignment,
    StudentAcademicEnrollment,
    EnrollmentProgramMapping,
    StudentAcademicMapping,
)


class DepartmentSerializer(serializers.ModelSerializer):
    program_count = serializers.IntegerField(source="programs.count", read_only=True)
    subject_count = serializers.IntegerField(source="subjects.count", read_only=True)

    class Meta:
        model = Department
        fields = [
            "id", "code", "name", "description", "is_active",
            "program_count", "subject_count", "created_at", "updated_at",
        ]

    def validate_code(self, value):
        cleaned = value.strip().upper()
        if not cleaned:
            raise serializers.ValidationError("Department code cannot be blank.")
        return cleaned

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Department name cannot be blank.")
        return cleaned


class ProgramSerializer(serializers.ModelSerializer):
    department_code = serializers.CharField(source="department.code", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    is_active = serializers.BooleanField(default=True, required=False)

    class Meta:
        model = Program
        fields = [
            "id", "department", "department_code", "department_name",
            "code", "university_enrollment_program_code", "name", "degree_type", "total_semesters", "is_active",
            "created_at", "updated_at",
        ]

    def validate_code(self, value):
        cleaned = value.strip().upper()
        if not cleaned:
            raise serializers.ValidationError("Program code cannot be blank.")
        return cleaned

    def validate_university_enrollment_program_code(self, value):
        if value is None or not str(value).strip():
            raise serializers.ValidationError("University enrollment program code is required.")
        cleaned = str(value).strip()
        import re
        if not re.match(r"^\d{3}$", cleaned):
            raise serializers.ValidationError(
                "University enrollment program code must be exactly 3 numeric digits."
            )
        qs = Program.objects.filter(university_enrollment_program_code=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            existing = qs.first()
            raise serializers.ValidationError(
                f"University enrollment program code '{cleaned}' is already in use by '{existing.name}' ({existing.code})."
            )
        return cleaned

    def validate(self, attrs):
        if not self.instance:
            enrollment_code = attrs.get("university_enrollment_program_code")
            if not enrollment_code or not str(enrollment_code).strip():
                raise serializers.ValidationError({
                    "university_enrollment_program_code": "University enrollment program code is required."
                })
        return super().validate(attrs)

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Program name cannot be blank.")
        return cleaned

    def validate_total_semesters(self, value):
        if value < 1 or value > 12:
            raise serializers.ValidationError("Total semesters must be between 1 and 12.")
        if self.instance:
            max_subj_sem = self.instance.subjects.aggregate(models.Max("semester"))["semester__max"]
            if max_subj_sem and value < max_subj_sem:
                raise serializers.ValidationError(
                    f"Cannot reduce total semesters to {value} because subject(s) are configured for semester {max_subj_sem}."
                )
            max_enroll_sem = self.instance.enrolled_students.aggregate(models.Max("current_semester"))["current_semester__max"]
            if max_enroll_sem and value < max_enroll_sem:
                raise serializers.ValidationError(
                    f"Cannot reduce total semesters to {value} because student(s) are enrolled in semester {max_enroll_sem}."
                )
        return value


class SubjectSerializer(serializers.ModelSerializer):
    department_code = serializers.CharField(source="department.code", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    program_code = serializers.CharField(source="program.code", read_only=True, default="")
    program_name = serializers.CharField(source="program.name", read_only=True, default="")

    class Meta:
        model = Subject
        fields = [
            "id", "department", "department_code", "department_name",
            "program", "program_code", "program_name",
            "code", "name", "description", "semester", "credits", "is_active",
            "created_at", "updated_at",
        ]

    def validate_code(self, value):
        cleaned = value.strip().upper()
        if not cleaned:
            raise serializers.ValidationError("Subject code cannot be blank.")
        return cleaned

    def validate_name(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError("Subject name cannot be blank.")
        return cleaned

    def validate(self, attrs):
        department = attrs.get("department") or (self.instance.department if self.instance else None)
        program = attrs.get("program") or (self.instance.program if self.instance else None)
        semester = attrs.get("semester") if "semester" in attrs else (self.instance.semester if self.instance else 1)
        credits_val = attrs.get("credits") if "credits" in attrs else (self.instance.credits if self.instance else 4)

        if semester < 1 or semester > 12:
            raise serializers.ValidationError({"semester": "Semester must be between 1 and 12."})

        if credits_val < 1 or credits_val > 10:
            raise serializers.ValidationError({"credits": "Credits must be between 1 and 10."})

        if program:
            if department and program.department_id != department.id:
                raise serializers.ValidationError({"program": f"Program {program.code} does not belong to Department {department.code}."})
            if semester > program.total_semesters:
                raise serializers.ValidationError({
                    "semester": f"Semester {semester} exceeds program {program.code}'s total semesters ({program.total_semesters})."
                })

        return attrs


class FacultySubjectAssignmentSerializer(serializers.ModelSerializer):
    faculty_name = serializers.CharField(source="faculty.full_name", read_only=True)
    faculty_email = serializers.CharField(source="faculty.email", read_only=True)
    subject_code = serializers.CharField(source="subject.code", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)
    program_code = serializers.CharField(source="program.code", read_only=True, default="")
    section = serializers.CharField(
        max_length=10,
        required=False,
        allow_blank=True,
        default="",
    )
    is_active = serializers.BooleanField(default=True, required=False)

    class Meta:
        model = FacultySubjectAssignment
        fields = [
            "id", "faculty", "faculty_name", "faculty_email",
            "department", "department_code",
            "program", "program_code",
            "subject", "subject_code", "subject_name",
            "semester", "section", "academic_year", "is_active",
            "created_at", "updated_at",
        ]

    def validate_section(self, value):
        if value is None:
            return ""
        cleaned = str(value).strip().upper()
        if not cleaned:
            return ""
        if "," in cleaned:
            raise serializers.ValidationError(
                "Multiple sections must be created as separate assignment records. Comma-separated section lists are not permitted."
            )
        if len(cleaned) > 10:
            raise serializers.ValidationError("Section cannot exceed 10 characters.")
        import re
        if not re.match(r"^[A-Z0-9_-]+$", cleaned):
            raise serializers.ValidationError("Section may only contain letters, numbers, hyphens, and underscores.")
        return cleaned

    def validate(self, attrs):
        department = attrs.get("department") or (self.instance.department if self.instance else None)
        program = attrs.get("program") or (self.instance.program if self.instance else None)
        subject = attrs.get("subject") or (self.instance.subject if self.instance else None)
        faculty = attrs.get("faculty") or (self.instance.faculty if self.instance else None)
        semester = attrs.get("semester") if "semester" in attrs else (self.instance.semester if self.instance else None)
        academic_year = attrs.get("academic_year") or (self.instance.academic_year if self.instance else "2026-27")

        raw_section = attrs.get("section")
        if raw_section is None:
            raw_section = self.instance.section if self.instance else ""
        cleaned_section = str(raw_section).strip().upper() if raw_section else ""
        attrs["section"] = cleaned_section

        if faculty:
            if faculty.role not in [UserRole.FACULTY, UserRole.ADMIN]:
                raise serializers.ValidationError({"faculty": f"User {faculty.email} does not have faculty or administrator privileges."})
            if not faculty.is_active:
                raise serializers.ValidationError({"faculty": f"User {faculty.email} is inactive."})

        if program and department and program.department_id != department.id:
            raise serializers.ValidationError({"program": f"Program {program.code} does not belong to Department {department.code}."})

        if subject and department and subject.department_id != department.id:
            raise serializers.ValidationError({"subject": f"Subject {subject.code} does not belong to Department {department.code}."})

        if subject and program and subject.program_id and subject.program_id != program.id:
            raise serializers.ValidationError({"subject": f"Subject {subject.code} is bound to program {subject.program.code}, not {program.code}."})

        if semester is not None:
            if semester < 1:
                raise serializers.ValidationError({"semester": "Semester must be a positive integer."})
            if program and semester > program.total_semesters:
                raise serializers.ValidationError({"semester": f"Semester {semester} exceeds program total semesters ({program.total_semesters})."})
            if subject and subject.semester and semester != subject.semester:
                raise serializers.ValidationError({"semester": f"Assignment semester ({semester}) does not match subject semester ({subject.semester})."})
        elif subject and subject.semester:
            semester = subject.semester
            attrs["semester"] = semester

        # Duplicate assignment check (section-aware)
        if faculty and subject and academic_year:
            dup_qs = FacultySubjectAssignment.objects.filter(
                faculty=faculty,
                subject=subject,
                academic_year=academic_year,
                section=cleaned_section,
                is_active=True,
            )
            if program:
                dup_qs = dup_qs.filter(program=program)
            if semester is not None:
                dup_qs = dup_qs.filter(semester=semester)
            if self.instance:
                dup_qs = dup_qs.exclude(id=self.instance.id)
            if dup_qs.exists():
                sec_str = f" in section '{cleaned_section}'" if cleaned_section else ""
                raise serializers.ValidationError({
                    "faculty": f"{faculty.full_name} is already actively assigned to {subject.code}{sec_str} for academic year {academic_year}."
                })

        return attrs


class StudentAcademicEnrollmentSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.full_name", read_only=True)
    student_email = serializers.CharField(source="student.email", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True)
    program_code = serializers.CharField(source="program.code", read_only=True)
    program_name = serializers.CharField(source="program.name", read_only=True)

    class Meta:
        model = StudentAcademicEnrollment
        fields = [
            "id", "student", "student_name", "student_email",
            "department", "department_code", "department_name",
            "program", "program_code", "program_name",
            "current_semester", "section", "batch_year", "roll_number",
            "academic_year", "is_active", "created_at", "updated_at",
        ]

    def validate(self, attrs):
        department = attrs.get("department") or (self.instance.department if self.instance else None)
        program = attrs.get("program") or (self.instance.program if self.instance else None)
        student = attrs.get("student") or (self.instance.student if self.instance else None)
        semester = attrs.get("current_semester") if "current_semester" in attrs else (self.instance.current_semester if self.instance else 1)

        if student and student.role != UserRole.STUDENT:
            raise serializers.ValidationError({"student": f"User {student.email} does not have the 'student' role."})

        if program and department and program.department_id != department.id:
            raise serializers.ValidationError({"program": f"Program {program.code} does not belong to Department {department.code}."})

        if semester < 1:
            raise serializers.ValidationError({"current_semester": "Semester must be at least 1."})

        if program and semester > program.total_semesters:
            raise serializers.ValidationError({
                "current_semester": f"Semester {semester} exceeds program {program.code}'s total semesters ({program.total_semesters})."
            })

        return attrs


class EnrollmentProgramMappingSerializer(serializers.ModelSerializer):
    program_code = serializers.CharField(source="program.code", read_only=True)
    program_name = serializers.CharField(source="program.name", read_only=True)
    department_code = serializers.CharField(source="department.code", read_only=True)

    class Meta:
        model = EnrollmentProgramMapping
        fields = [
            "id", "enrollment_code", "program", "program_code", "program_name",
            "department", "department_code", "description", "is_active",
            "created_at", "updated_at",
        ]


class StudentAcademicMappingSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source="student.full_name", read_only=True)
    student_email = serializers.CharField(source="student.email", read_only=True)
    student_internal_id = serializers.CharField(source="student.internal_id", read_only=True)

    class Meta:
        model = StudentAcademicMapping
        fields = [
            "id", "student", "student_name", "student_email", "student_internal_id",
            "enrollment_id", "raw_enrollment_id", "parsed_data",
            "year_code", "program_code", "student_serial", "department_code", "status",
            "unresolved_entity_type", "academic_enrollment",
            "conflict_reason", "resolution_source",
            "created_at", "last_attempted_at", "resolved_at",
        ]
        read_only_fields = [
            "id", "student", "student_name", "student_email", "student_internal_id",
            "raw_enrollment_id", "parsed_data", "created_at", "last_attempted_at",
            "year_code", "program_code", "student_serial",
        ]
