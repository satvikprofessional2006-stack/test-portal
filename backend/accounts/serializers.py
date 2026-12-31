"""
Accounts serializers — login, registration, user profile, password management, and faculty/student provisioning.
"""

from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from django.contrib.auth import authenticate
from .models import User, UserRole, AuthAuditLog
from academic.models import Department, Program, Subject, FacultySubjectAssignment, StudentAcademicEnrollment


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    JWT login serializer.
    Adds role, full_name, email, must_change_password, internal_id, and enrollment_id
    as custom claims and response fields.
    """

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        token["full_name"] = user.full_name
        token["email"] = user.email
        token["must_change_password"] = user.must_change_password
        token["internal_id"] = user.internal_id
        token["enrollment_id"] = user.enrollment_id
        return token

    def validate(self, attrs):
        # Normalise email to lowercase before auth
        attrs[self.username_field] = attrs[self.username_field].lower().strip()
        data = super().validate(attrs)
        # Add user details to response body
        data["role"] = self.user.role
        data["full_name"] = self.user.full_name
        data["email"] = self.user.email
        data["user_id"] = self.user.pk
        data["must_change_password"] = self.user.must_change_password
        data["internal_id"] = self.user.internal_id
        data["enrollment_id"] = self.user.enrollment_id
        data["is_active"] = self.user.is_active
        return data


class UserProfileSerializer(serializers.ModelSerializer):
    """Read-only user profile returned after login, on /me, or in user directory."""

    academic_scope = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id", "email", "full_name", "role",
            "internal_id", "enrollment_id", "roll_number",
            "institution", "department", "batch_year",
            "is_active", "must_change_password", "date_joined", "last_login",
            "academic_scope",
        )
        read_only_fields = fields

    def get_academic_scope(self, obj):
        if obj.role == UserRole.FACULTY:
            if hasattr(obj, "_prefetched_objects_cache") and "subject_assignments" in obj._prefetched_objects_cache:
                assignments = [a for a in obj.subject_assignments.all() if a.is_active]
            else:
                assignments = FacultySubjectAssignment.objects.filter(faculty=obj, is_active=True).select_related(
                    "department", "program", "subject"
                )
            count = len(assignments) if isinstance(assignments, list) else assignments.count()
            return {
                "assignments_count": count,
                "assignments": [
                    {
                        "id": a.id,
                        "department_id": a.department_id,
                        "department": a.department.code if a.department else None,
                        "department_name": a.department.name if a.department else None,
                        "program_id": a.program_id,
                        "program": a.program.code if a.program else None,
                        "program_name": a.program.name if a.program else None,
                        "subject_id": a.subject_id,
                        "subject": a.subject.code if a.subject else None,
                        "subject_name": a.subject.name if a.subject else None,
                        "semester": a.semester,
                        "section": a.section,
                        "academic_year": a.academic_year,
                        "is_active": a.is_active,
                    }
                    for a in assignments
                ],
            }
        elif obj.role == UserRole.STUDENT:
            enrollment = getattr(obj, "academic_profile", None)
            if enrollment is None:
                enrollment = StudentAcademicEnrollment.objects.filter(student=obj).select_related("department", "program").first()
            if enrollment:
                return {
                    "department": enrollment.department.code if enrollment.department else None,
                    "department_name": enrollment.department.name if enrollment.department else None,
                    "program": enrollment.program.code if enrollment.program else None,
                    "program_name": enrollment.program.name if enrollment.program else None,
                    "current_semester": enrollment.current_semester,
                    "section": enrollment.section,
                    "roll_number": enrollment.roll_number,
                    "academic_year": enrollment.academic_year,
                    "batch_year": enrollment.batch_year,
                }
        return None


class ChangePasswordSerializer(serializers.Serializer):
    """Authenticated user password change."""
    current_password = serializers.CharField(required=True, write_only=True)
    new_password = serializers.CharField(required=True, write_only=True, min_length=8)
    confirm_password = serializers.CharField(required=False, write_only=True)

    def validate(self, attrs):
        if attrs.get("confirm_password") and attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "New passwords do not match."})
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    """User requests password reset token via email."""
    email = serializers.EmailField(required=True)


class PasswordResetOTPRequestSerializer(serializers.Serializer):
    """User requests 6-digit OTP for password recovery."""
    email = serializers.EmailField(required=True)


class PasswordResetOTPVerifySerializer(serializers.Serializer):
    """User submits 6-digit OTP to verify and receive short-lived reset authorization token."""
    email = serializers.EmailField(required=True)
    code = serializers.CharField(required=True, min_length=6, max_length=6)


class PasswordResetConfirmSerializer(serializers.Serializer):
    """User confirms password reset with token."""
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, min_length=8)
    confirm_password = serializers.CharField(required=False)

    def validate(self, attrs):
        if attrs.get("confirm_password") and attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return attrs


class AccountSetupConfirmSerializer(serializers.Serializer):
    """Student completes initial account setup with secure token."""
    token = serializers.CharField(required=True)
    new_password = serializers.CharField(required=True, min_length=8)
    confirm_password = serializers.CharField(required=False)

    def validate(self, attrs):
        if attrs.get("confirm_password") and attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        return attrs


class BulkEmailRequestSerializer(serializers.Serializer):
    """Admin requests bulk email dispatch or preview with targeting filters."""
    email_type = serializers.ChoiceField(choices=["setup", "reset"], required=True)
    filters = serializers.DictField(required=False, default=dict)


class FacultyCreateSerializer(serializers.Serializer):
    """Chief Admin creates a new Faculty account with academic assignments."""
    full_name = serializers.CharField(required=True, max_length=255)
    email = serializers.EmailField(required=True)
    department_id = serializers.IntegerField(required=True)
    program_id = serializers.IntegerField(required=False, allow_null=True)
    subject_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_empty=True,
        default=list,
    )
    semester = serializers.IntegerField(required=False, allow_null=True)


class StudentCreateSerializer(serializers.Serializer):
    """Chief Admin creates a new Student account with academic enrollment."""
    full_name = serializers.CharField(required=True, max_length=255)
    email = serializers.EmailField(required=True)
    enrollment_id = serializers.CharField(required=True, max_length=50)
    department_id = serializers.IntegerField(required=True)
    program_id = serializers.IntegerField(required=True)
    semester = serializers.IntegerField(default=1, min_value=1, max_value=12)
    section = serializers.CharField(default="A", max_length=10)
    batch_year = serializers.IntegerField(required=False, allow_null=True)


class StudentUpdateSerializer(serializers.Serializer):
    """
    Chief Admin updates an existing Student account and academic enrollment.
    Explicit whitelist of editable fields prevents mass-assignment of sensitive attributes.
    """
    full_name = serializers.CharField(required=False, max_length=255)
    email = serializers.EmailField(required=False)
    department_id = serializers.IntegerField(required=False)
    program_id = serializers.IntegerField(required=False)
    semester = serializers.IntegerField(required=False, min_value=1, max_value=12)
    section = serializers.CharField(required=False, max_length=10)
    batch_year = serializers.IntegerField(required=False, min_value=1900, max_value=2100, allow_null=True)
    is_active = serializers.BooleanField(required=False)

    def validate_full_name(self, value):
        if value is not None:
            cleaned = value.strip()
            if not cleaned:
                raise serializers.ValidationError("Full name cannot be blank.")
            return cleaned
        return value

    def validate_email(self, value):
        if value is not None:
            cleaned = value.lower().strip()
            if not cleaned:
                raise serializers.ValidationError("Email cannot be blank.")
            target_user_id = self.context.get("target_user_id")
            qs = User.objects.filter(email=cleaned)
            if target_user_id:
                qs = qs.exclude(pk=target_user_id)
            if qs.exists():
                raise serializers.ValidationError("An account with this email address already exists.")
            return cleaned
        return value

    def validate_department_id(self, value):
        if value is not None:
            if not Department.objects.filter(pk=value, is_active=True).exists():
                raise serializers.ValidationError("Specified academic department does not exist or is inactive.")
        return value

    def validate_program_id(self, value):
        if value is not None:
            if not Program.objects.filter(pk=value, is_active=True).exists():
                raise serializers.ValidationError("Specified academic program does not exist or is inactive.")
        return value

    def validate_section(self, value):
        if value is not None:
            cleaned = value.strip().upper()
            if not cleaned:
                raise serializers.ValidationError("Section cannot be blank.")
            return cleaned
        return value

    def validate(self, attrs):
        dept_id = attrs.get("department_id")
        prog_id = attrs.get("program_id")
        student = self.context.get("student")

        curr_dept_id = None
        curr_prog_id = None
        if student and hasattr(student, "academic_profile") and student.academic_profile:
            curr_dept_id = student.academic_profile.department_id
            curr_prog_id = student.academic_profile.program_id

        check_dept_id = dept_id if dept_id is not None else curr_dept_id
        check_prog_id = prog_id if prog_id is not None else curr_prog_id

        if check_prog_id is not None and check_dept_id is not None:
            prog = Program.objects.filter(pk=check_prog_id, is_active=True).first()
            if prog and prog.department_id != check_dept_id:
                dept = Department.objects.filter(pk=check_dept_id).first()
                dept_code = dept.code if dept else str(check_dept_id)
                raise serializers.ValidationError({
                    "program_id": f"Program '{prog.code}' does not belong to department '{dept_code}'."
                })

        sem = attrs.get("semester")
        if sem is not None and check_prog_id is not None:
            prog = Program.objects.filter(pk=check_prog_id, is_active=True).first()
            if prog and sem > prog.total_semesters:
                raise serializers.ValidationError({
                    "semester": f"Semester {sem} exceeds program maximum of {prog.total_semesters}."
                })

        return attrs


class AdminUserCreateSerializer(serializers.ModelSerializer):
    """Admin-only: create a general account (retained for backward compatibility)."""
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    internal_id = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id", "email", "full_name", "password", "role",
            "internal_id", "enrollment_id", "roll_number", "institution", "department", "batch_year",
            "must_change_password", "is_active",
        )
        read_only_fields = ("id", "internal_id", "must_change_password", "is_active")

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        from .services import generate_internal_id, generate_temporary_password
        role = validated_data.get("role", UserRole.STUDENT)
        internal_id = generate_internal_id(role)
        temp_pwd = None
        if not password:
            temp_pwd = generate_temporary_password(12)
            password = temp_pwd
            must_change = True
        else:
            must_change = False

        user = User(internal_id=internal_id, must_change_password=must_change, **validated_data)
        user.set_password(password)
        user.save()
        user._temp_password = temp_pwd

        if user.role == UserRole.STUDENT and user.enrollment_id:
            try:
                from academic.mapping_service import resolve_enrollment_academic_mapping
                resolve_enrollment_academic_mapping(
                    student=user,
                    resolution_source="admin_provisioning",
                    actor_email="system",
                )
            except Exception:
                pass

        return user


class BulkStudentImportSerializer(serializers.Serializer):
    """Accepts a list of student records for bulk import."""
    students = serializers.ListField(
        child=serializers.DictField(),
        min_length=1,
        max_length=500,
    )


class AuthAuditLogSerializer(serializers.ModelSerializer):
    """Chief Admin view for authentication audit logs."""
    user_email = serializers.CharField(source="email", read_only=True)
    user_name = serializers.SerializerMethodField()

    class Meta:
        model = AuthAuditLog
        fields = (
            "id", "user", "user_email", "user_name", "event_type",
            "success", "ip_address", "user_agent", "details", "timestamp",
        )
        read_only_fields = fields

    def get_user_name(self, obj):
        return obj.user.full_name if obj.user else None
