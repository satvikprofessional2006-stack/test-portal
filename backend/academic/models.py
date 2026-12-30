"""
Academic hierarchy models.

University
  └── Department
        └── Program / Branch
              └── Semester / Section
                    └── Subject / Course
                          ├── FacultySubjectAssignment
                          └── StudentAcademicEnrollment
"""

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models


enrollment_program_code_validator = RegexValidator(
    regex=r"^\d{3}$",
    message="University enrollment program code must be exactly 3 numeric digits (e.g. 101, 214, 305).",
    code="invalid_enrollment_program_code",
)


class Department(models.Model):
    """
    Academic Department (e.g. Computer Science and Engineering, Electronics).
    Chief Admin manages all departments.
    """
    code = models.CharField(max_length=20, unique=True, db_index=True, help_text="e.g. CSE, ECE, MECH")
    name = models.CharField(max_length=255, help_text="Full department name")
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academic_department"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Program(models.Model):
    """
    Academic Program / Branch (e.g. B.Tech CSE, B.Tech IT, M.Tech Data Science).
    Belongs to a Department.
    """
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="programs")
    code = models.CharField(max_length=30, unique=True, db_index=True, help_text="Internal identifier e.g. BTECH_CSE, BTECH_IT")
    university_enrollment_program_code = models.CharField(
        max_length=3,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        validators=[enrollment_program_code_validator],
        help_text="Exactly 3 numeric digits university enrollment program code (e.g. 101, 214, 305)",
    )
    name = models.CharField(max_length=255, help_text="Full branch/program name")
    degree_type = models.CharField(max_length=50, default="B.Tech")
    total_semesters = models.PositiveSmallIntegerField(default=8)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academic_program"
        ordering = ["department", "code"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class Subject(models.Model):
    """
    Subject / Course (e.g. DBMS, Operating Systems, Data Structures).
    Belongs to a Department, optionally associated with a specific Program and Semester.
    """
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="subjects")
    program = models.ForeignKey(Program, on_delete=models.SET_NULL, null=True, blank=True, related_name="subjects")
    code = models.CharField(max_length=30, unique=True, db_index=True, help_text="e.g. CS301, CS302")
    name = models.CharField(max_length=255, help_text="Full course name")
    description = models.TextField(blank=True)
    semester = models.PositiveSmallIntegerField(default=1, help_text="Recommended semester")
    credits = models.PositiveSmallIntegerField(default=4)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academic_subject"
        ordering = ["department", "code"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class FacultySubjectAssignment(models.Model):
    """
    Explicit assignment of a Faculty member to a Subject within an academic scope.
    Faculty can ONLY create/edit question papers for subjects they are actively assigned to.
    """
    faculty = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subject_assignments",
        limit_choices_to={"role__in": ["faculty", "admin"]},
    )
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="faculty_assignments")
    program = models.ForeignKey(Program, on_delete=models.SET_NULL, null=True, blank=True, related_name="faculty_assignments")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="faculty_assignments")
    semester = models.PositiveSmallIntegerField(null=True, blank=True)
    section = models.CharField(
        max_length=10,
        blank=True,
        default="",
        help_text="Specific section (e.g. 'A'). Empty = all sections or unassigned",
    )
    academic_year = models.CharField(max_length=20, default="2026-27")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academic_faculty_assignment"
        unique_together = [("faculty", "subject", "program", "semester", "section", "academic_year")]
        indexes = [
            models.Index(fields=["faculty", "is_active"]),
            models.Index(fields=["subject", "is_active"]),
        ]

    def __str__(self):
        sec_str = f" [Sec {self.section}]" if self.section else ""
        return f"{self.faculty.full_name} → {self.subject.code}{sec_str} ({self.academic_year})"


class StudentAcademicEnrollment(models.Model):
    """
    Server-authoritative academic identity for students.
    Students can NEVER alter or spoof their department, branch, or semester to gain access to other papers.
    """
    student = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="academic_profile",
        limit_choices_to={"role": "student"},
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="enrolled_students")
    program = models.ForeignKey(Program, on_delete=models.PROTECT, related_name="enrolled_students")
    current_semester = models.PositiveSmallIntegerField(default=1)
    section = models.CharField(max_length=10, blank=True, default="A")
    batch_year = models.PositiveSmallIntegerField(null=True, blank=True)
    roll_number = models.CharField(max_length=50, blank=True, db_index=True)
    academic_year = models.CharField(max_length=20, default="2026-27")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academic_student_enrollment"
        indexes = [
            models.Index(fields=["department", "program", "current_semester"]),
            models.Index(fields=["roll_number"]),
        ]

    def __str__(self):
        return f"{self.student.full_name} [{self.program.code} Sem {self.current_semester} Sec {self.section}]"


class EnrollmentProgramMapping(models.Model):
    """
    Configurable mapping between enrollment ID codes (e.g. '214', '101', 'BTECH_CSE')
    and Academic Programs. Allows institutional code changes without codebase edits.
    """
    enrollment_code = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        help_text="Extracted code from enrollment ID, e.g. 214 or CSE",
    )
    program = models.ForeignKey(
        Program,
        on_delete=models.CASCADE,
        related_name="enrollment_mappings",
        help_text="Target academic program",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="enrollment_mappings",
        help_text="Optional explicit department link",
    )
    description = models.TextField(blank=True, help_text="Notes on this mapping rule")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "academic_enrollment_program_mapping"
        ordering = ["enrollment_code"]

    def __str__(self):
        return f"{self.enrollment_code} → {self.program.code}"

    def save(self, *args, **kwargs):
        if self.program and not self.department:
            self.department = self.program.department
        super().save(*args, **kwargs)


class MappingStatus(models.TextChoices):
    PENDING = "PENDING", "Pending Master Data"
    RESOLVED = "RESOLVED", "Resolved"
    CONFLICT = "CONFLICT", "Conflict Detected"
    INVALID = "INVALID", "Invalid Enrollment ID"


class StudentAcademicMapping(models.Model):
    """
    Server-authoritative mapping record linking a student's university enrollment ID
    to academic structure with automatic reconciliation tracking.
    """
    student = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="academic_mapping",
        limit_choices_to={"role": "student"},
    )
    enrollment_id = models.CharField(
        max_length=100,
        db_index=True,
        help_text="Preserved university enrollment ID string",
    )
    raw_enrollment_id = models.CharField(
        max_length=100,
        help_text="Original untouched enrollment ID provided by institution",
    )
    parsed_data = models.JSONField(
        default=dict,
        blank=True,
        help_text="Structured output from canonical enrollment-ID parser",
    )
    year_code = models.CharField(
        max_length=10,
        blank=True,
        db_index=True,
        help_text="Extracted 3-digit enrollment-year code",
    )
    program_code = models.CharField(
        max_length=50,
        blank=True,
        db_index=True,
        help_text="Extracted program identifier or code",
    )
    student_serial = models.CharField(
        max_length=20,
        blank=True,
        db_index=True,
        help_text="Preserved student serial number string with leading zeroes",
    )
    department_code = models.CharField(
        max_length=50,
        blank=True,
        db_index=True,
        help_text="Extracted department identifier or code",
    )
    status = models.CharField(
        max_length=20,
        choices=MappingStatus.choices,
        default=MappingStatus.PENDING,
        db_index=True,
    )
    unresolved_entity_type = models.CharField(
        max_length=50,
        blank=True,
        help_text="Name of missing master data entity (e.g. Program, Department)",
    )
    academic_enrollment = models.ForeignKey(
        StudentAcademicEnrollment,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mapping_records",
    )
    conflict_reason = models.TextField(blank=True)
    resolution_source = models.CharField(
        max_length=50,
        default="auto",
        blank=True,
        help_text="Source of resolution: auto, csv_import, manual, reconciliation",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    last_attempted_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "academic_student_mapping"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "program_code"]),
            models.Index(fields=["enrollment_id", "status"]),
        ]

    def __str__(self):
        return f"{self.student.full_name} ({self.enrollment_id}) → {self.status}"
