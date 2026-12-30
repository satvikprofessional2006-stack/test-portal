"""
Accounts views — authentication, session control, password lifecycle, and institutional user provisioning.
"""

import csv
import io
import logging
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError, Q, Prefetch
from rest_framework import status, generics
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken

from config.throttling import (
    LoginRateThrottle,
    LoginIpRateThrottle,
    PasswordResetRateThrottle,
    OTPRequestRateThrottle,
    OTPVerifyRateThrottle,
)
from .models import UserRole, AuthAuditLog, AuthAuditEventType, OTPPurpose
from .serializers import (
    CustomTokenObtainPairSerializer,
    UserProfileSerializer,
    AdminUserCreateSerializer,
    ChangePasswordSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetOTPRequestSerializer,
    PasswordResetOTPVerifySerializer,
    FacultyCreateSerializer,
    StudentCreateSerializer,
    StudentUpdateSerializer,
    AccountSetupConfirmSerializer,
    BulkEmailRequestSerializer,
    AuthAuditLogSerializer,
)
from .permissions import IsAdmin
from .services import (
    get_client_ip,
    create_faculty_account,
    create_student_account,
    update_student_account,
    validate_student_bulk_csv,
    execute_student_bulk_import,
    StudentBulkImportError,
    activate_user_account,
    deactivate_user_account,
    force_user_password_reset,
    request_password_reset,
    confirm_password_reset,
    change_user_password,
    create_password_reset_otp,
    verify_password_reset_otp,
    hash_otp,
    OTPCooldownError,
    send_student_setup_email,
    send_student_reset_email,
    validate_bulk_email_filters,
    get_bulk_email_targets,
    dispatch_bulk_student_emails,
    confirm_account_setup,
)

User = get_user_model()
logger = logging.getLogger(__name__)


# ─── Authentication & Session Control ──────────────────────────────────────────

class LoginView(TokenObtainPairView):
    """
    POST /api/v1/auth/login/
    Authenticates user using institutional email and password.
    Returns JWT tokens plus role, full_name, and must_change_password flag.
    Generates structured audit logs without leaking account existence on failure.
    """
    serializer_class = CustomTokenObtainPairSerializer
    permission_classes = [AllowAny]
    throttle_classes = [LoginRateThrottle, LoginIpRateThrottle]

    def post(self, request, *args, **kwargs):
        email = str(request.data.get("email", "")).lower().strip()
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")
        serializer = self.get_serializer(data=request.data)
        try:
            # Explicitly check if user exists, password is correct, but account is deactivated
            user_candidate = User.objects.filter(email__iexact=email).first()
            if user_candidate and user_candidate.check_password(request.data.get("password", "")) and not user_candidate.is_active:
                AuthAuditLog.log(
                    event_type=AuthAuditEventType.LOGIN_FAILED,
                    email=email,
                    user=user_candidate,
                    success=False,
                    ip_address=ip,
                    user_agent=ua,
                    details={"reason": "Account is deactivated"},
                )
                return Response(
                    {"success": False, "errors": {"detail": "Account is inactive. Please contact your administrator."}},
                    status=status.HTTP_401_UNAUTHORIZED,
                )

            serializer.is_valid(raise_exception=True)
        except Exception:
            AuthAuditLog.log(
                event_type=AuthAuditEventType.LOGIN_FAILED,
                email=email,
                success=False,
                ip_address=ip,
                user_agent=ua,
                details={"reason": "Invalid credentials or account inactive"},
            )
            return Response(
                {"success": False, "errors": {"detail": "Invalid email or password."}},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        user = serializer.user
        if not user.is_active:
            AuthAuditLog.log(
                event_type=AuthAuditEventType.LOGIN_FAILED,
                email=email,
                user=user,
                success=False,
                ip_address=ip,
                user_agent=ua,
                details={"reason": "Account is deactivated"},
            )
            return Response(
                {"success": False, "errors": {"detail": "Account is inactive. Please contact your administrator."}},
                status=status.HTTP_403_FORBIDDEN,
            )

        AuthAuditLog.log(
            event_type=AuthAuditEventType.LOGIN_SUCCESS,
            email=user.email,
            user=user,
            success=True,
            ip_address=ip,
            user_agent=ua,
            details={"must_change_password": user.must_change_password, "role": user.role},
        )

        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class LogoutView(APIView):
    """
    POST /api/v1/auth/logout/
    Blacklists the refresh token and ends the active session.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")
        refresh_token = request.data.get("refresh")

        if not refresh_token:
            return Response(
                {"success": False, "errors": {"refresh": "Refresh token is required."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
            AuthAuditLog.log(
                event_type=AuthAuditEventType.LOGOUT,
                email=request.user.email,
                user=request.user,
                success=True,
                ip_address=ip,
                user_agent=ua,
            )
            return Response({"success": True, "message": "Successfully logged out."}, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.warning("Logout error for %s: %s", request.user.email, exc)
            return Response(
                {"success": False, "errors": {"detail": str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )


class MeView(APIView):
    """
    GET /api/v1/auth/me/
    Returns the authenticated user's profile and authoritative academic scope.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserProfileSerializer(request.user)
        return Response({"success": True, "data": serializer.data})


# ─── Password Lifecycle ────────────────────────────────────────────────────────

class ChangePasswordView(APIView):
    """
    POST /api/v1/auth/change-password/
    Allows authenticated users to change their password.
    Forces must_change_password to False upon completion.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"success": False, "errors": serializer.errors},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")
        current_pwd = serializer.validated_data["current_password"]
        new_pwd = serializer.validated_data["new_password"]

        try:
            change_user_password(
                user=request.user,
                current_password=current_pwd,
                new_password=new_pwd,
                ip_address=ip,
                user_agent=ua,
            )
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)

        # Issue fresh JWT tokens so user continues seamlessly with must_change_password=False
        refresh = RefreshToken.for_user(request.user)
        refresh["must_change_password"] = False
        refresh["role"] = request.user.role
        refresh["full_name"] = request.user.full_name
        refresh["email"] = request.user.email

        return Response({
            "success": True,
            "message": "Password changed successfully.",
            "data": {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "must_change_password": False,
            }
        }, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    """
    POST /api/v1/auth/password-reset/request/
    Initiates single-use password reset. Returns generic message to prevent account enumeration.
    """
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data["email"]
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        found, raw_token = request_password_reset(email, ip_address=ip, user_agent=ua)

        resp_data = {
            "success": True,
            "message": "If an account with that email exists, password reset instructions have been dispatched.",
        }
        return Response(resp_data, status=status.HTTP_200_OK)


class PasswordResetConfirmView(APIView):
    """
    POST /api/v1/auth/password-reset/confirm/
    Completes password reset with single-use cryptographic token.
    Token is invalidated immediately.
    """
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        token = serializer.validated_data["token"]
        new_pwd = serializer.validated_data["new_password"]
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            confirm_password_reset(token, new_pwd, ip_address=ip, user_agent=ua)
            return Response(
                {"success": True, "message": "Password has been successfully reset. You may now log in."},
                status=status.HTTP_200_OK,
            )
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)


class PasswordResetOTPRequestView(APIView):
    """
    POST /api/v1/auth/password-reset/otp/request/
    Initiates 6-digit OTP generation and email dispatch for password recovery.
    Always returns uniform generic response to prevent account enumeration.
    Enforces server-side 60-second cooldown and rate-limiting.
    """
    permission_classes = [AllowAny]
    throttle_classes = [OTPRequestRateThrottle]

    def post(self, request):
        serializer = PasswordResetOTPRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data["email"].lower().strip()
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        generic_message = "If an account with that email exists, a verification code has been sent."

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        # Per requirement: Only generate/send an OTP for a valid eligible student account internally.
        if not user or user.role != UserRole.STUDENT:
            hash_otp("000000", email=email)
            return Response(
                {
                    "success": True,
                    "message": generic_message,
                    "delivery_status": "unconfirmed",
                    "dispatched": False,
                },
                status=status.HTTP_200_OK,
            )

        try:
            create_password_reset_otp(
                user=user,
                purpose=OTPPurpose.RECOVERY,
                ip_address=ip,
                user_agent=ua,
            )
        except OTPCooldownError as exc:
            msg = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            return Response(
                {
                    "success": False,
                    "message": msg,
                    "retry_after": getattr(exc, "wait_seconds", 60),
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except Exception as exc:
            logger.error("Failed to generate OTP for student: %s", exc)
            return Response(
                {
                    "success": True,
                    "message": generic_message,
                    "delivery_status": "unconfirmed",
                    "dispatched": False,
                },
                status=status.HTTP_200_OK,
            )

        return Response(
            {
                "success": True,
                "message": generic_message,
                "delivery_status": "dispatched",
                "dispatched": True,
            },
            status=status.HTTP_200_OK,
        )


class PasswordResetOTPVerifyView(APIView):
    """
    POST /api/v1/auth/password-reset/otp/verify/
    Validates the 6-digit OTP and establishes a secure, short-lived reset authorization token.
    """
    permission_classes = [AllowAny]
    throttle_classes = [OTPVerifyRateThrottle]

    def post(self, request):
        serializer = PasswordResetOTPVerifySerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data["email"].lower().strip()
        code = serializer.validated_data["code"].strip()
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        success, reset_token, error_message = verify_password_reset_otp(
            email=email,
            code=code,
            purpose=OTPPurpose.RECOVERY,
            ip_address=ip,
            user_agent=ua,
        )

        if not success:
            return Response(
                {
                    "success": False,
                    "message": error_message or "Invalid or expired verification code.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "success": True,
                "message": "OTP verified successfully. You may now reset your password.",
                "reset_token": reset_token,
            },
            status=status.HTTP_200_OK,
        )


# ─── Institutional Provisioning (Chief Admin) ─────────────────────────────────

class AdminFacultyView(APIView):
    """
    GET  /api/v1/auth/faculty/ — list all faculty accounts with academic scoping
    POST /api/v1/auth/faculty/ — Chief Admin creates Faculty account with academic assignments
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        faculty_qs = User.objects.filter(role=UserRole.FACULTY).order_by("full_name")

        # ── Search (name, email, internal ID) ─────────────────────────────────
        search = request.query_params.get("search", "").strip()
        if search:
            faculty_qs = faculty_qs.filter(
                Q(full_name__icontains=search)
                | Q(email__icontains=search)
                | Q(internal_id__icontains=search)
            )

        # ── Status / is_active ────────────────────────────────────────────────
        status_param = request.query_params.get("status")
        is_active_param = request.query_params.get("is_active")
        if is_active_param is not None:
            if str(is_active_param).lower() in ("true", "1"):
                faculty_qs = faculty_qs.filter(is_active=True)
            elif str(is_active_param).lower() in ("false", "0"):
                faculty_qs = faculty_qs.filter(is_active=False)
        elif status_param == "active":
            faculty_qs = faculty_qs.filter(is_active=True)
        elif status_param == "inactive":
            faculty_qs = faculty_qs.filter(is_active=False)

        # ── Department filter ─────────────────────────────────────────────────
        dept_param = request.query_params.get("department_id") or request.query_params.get("department")
        if dept_param:
            if str(dept_param).isdigit():
                faculty_qs = faculty_qs.filter(
                    Q(subject_assignments__department_id=int(dept_param), subject_assignments__is_active=True)
                )
            else:
                faculty_qs = faculty_qs.filter(
                    Q(subject_assignments__department__code__iexact=dept_param, subject_assignments__is_active=True)
                    | Q(department__iexact=dept_param)
                )

        # ── Program / Branch filter ───────────────────────────────────────────
        prog_param = request.query_params.get("program_id") or request.query_params.get("program")
        if prog_param:
            if str(prog_param).isdigit():
                faculty_qs = faculty_qs.filter(
                    Q(subject_assignments__program_id=int(prog_param), subject_assignments__is_active=True)
                )
            else:
                faculty_qs = faculty_qs.filter(
                    Q(subject_assignments__program__code__iexact=prog_param, subject_assignments__is_active=True)
                )

        # ── Subject filter ────────────────────────────────────────────────────
        subj_param = request.query_params.get("subject_id") or request.query_params.get("subject")
        if subj_param:
            if str(subj_param).isdigit():
                faculty_qs = faculty_qs.filter(
                    Q(subject_assignments__subject_id=int(subj_param), subject_assignments__is_active=True)
                )
            else:
                faculty_qs = faculty_qs.filter(
                    Q(subject_assignments__subject__code__iexact=subj_param, subject_assignments__is_active=True)
                )

        faculty_qs = faculty_qs.distinct()

        # Prefetch active assignments with academic hierarchy to prevent N+1 queries
        from academic.models import FacultySubjectAssignment
        faculty_qs = faculty_qs.prefetch_related(
            Prefetch(
                "subject_assignments",
                queryset=FacultySubjectAssignment.objects.filter(is_active=True).select_related(
                    "department", "program", "subject"
                )
            )
        )

        serializer = UserProfileSerializer(faculty_qs, many=True)
        return Response({"success": True, "data": serializer.data})

    def post(self, request):
        serializer = FacultyCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")
        data = serializer.validated_data

        try:
            faculty_user, temp_pwd, assignments = create_faculty_account(
                admin_user=request.user,
                full_name=data["full_name"],
                email=data["email"],
                department_id=data["department_id"],
                program_id=data.get("program_id"),
                subject_ids=data.get("subject_ids"),
                semester=data.get("semester"),
                ip_address=ip,
                user_agent=ua,
            )
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)

        user_data = UserProfileSerializer(faculty_user).data
        return Response({
            "success": True,
            "message": "Faculty account created successfully.",
            "data": {
                "user": user_data,
                "user_name": faculty_user.full_name,
                "full_name": faculty_user.full_name,
                "email": faculty_user.email,
                "role": faculty_user.role,
                "internal_id": faculty_user.internal_id,
                "temporary_password": temp_pwd,
                "assignments_count": len(assignments),
            }
        }, status=status.HTTP_201_CREATED)


class AdminStudentView(APIView):
    """
    GET  /api/v1/auth/students/ — list student accounts with enrollment info
    POST /api/v1/auth/students/ — Chief Admin creates a Student account with enrollment
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request):
        students_qs = User.objects.filter(role=UserRole.STUDENT).select_related(
            "academic_profile__department", "academic_profile__program"
        ).order_by("-date_joined")

        search = (request.query_params.get("search") or "").strip()
        if search:
            students_qs = students_qs.filter(
                Q(email__icontains=search)
                | Q(full_name__icontains=search)
                | Q(internal_id__icontains=search)
                | Q(enrollment_id__icontains=search)
                | Q(roll_number__icontains=search)
            )

        status_param = request.query_params.get("status")
        is_active_param = request.query_params.get("is_active")
        if is_active_param is not None:
            if str(is_active_param).lower() in ("true", "1"):
                students_qs = students_qs.filter(is_active=True)
            elif str(is_active_param).lower() in ("false", "0"):
                students_qs = students_qs.filter(is_active=False)
        elif status_param == "active":
            students_qs = students_qs.filter(is_active=True)
        elif status_param == "inactive":
            students_qs = students_qs.filter(is_active=False)

        dept_param = request.query_params.get("department_id") or request.query_params.get("department")
        if dept_param:
            if str(dept_param).isdigit():
                students_qs = students_qs.filter(academic_profile__department_id=int(dept_param))
            else:
                students_qs = students_qs.filter(
                    Q(academic_profile__department__code__iexact=dept_param)
                    | Q(department__iexact=dept_param)
                )

        prog_param = request.query_params.get("program_id") or request.query_params.get("program")
        if prog_param:
            if str(prog_param).isdigit():
                students_qs = students_qs.filter(academic_profile__program_id=int(prog_param))
            else:
                students_qs = students_qs.filter(
                    Q(academic_profile__program__code__iexact=prog_param)
                )

        sem_param = request.query_params.get("semester")
        if sem_param and str(sem_param).isdigit():
            students_qs = students_qs.filter(academic_profile__current_semester=int(sem_param))

        serializer = UserProfileSerializer(students_qs, many=True)
        return Response({
            "success": True,
            "count": len(serializer.data),
            "data": serializer.data,
            "results": serializer.data,
        })

    def post(self, request):
        serializer = StudentCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")
        data = serializer.validated_data

        try:
            student_user, temp_pwd, profile = create_student_account(
                admin_user=request.user,
                full_name=data["full_name"],
                email=data["email"],
                enrollment_id=data["enrollment_id"],
                department_id=data["department_id"],
                program_id=data["program_id"],
                semester=data.get("semester", 1),
                section=data.get("section", "A"),
                batch_year=data.get("batch_year"),
                ip_address=ip,
                user_agent=ua,
            )
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)

        user_data = UserProfileSerializer(student_user).data
        return Response({
            "success": True,
            "message": "Student account created successfully.",
            "data": {
                "user": user_data,
                "user_name": student_user.full_name,
                "full_name": student_user.full_name,
                "email": student_user.email,
                "role": student_user.role,
                "internal_id": student_user.internal_id,
                "enrollment_id": student_user.enrollment_id,
                "temporary_password": temp_pwd,
            }
        }, status=status.HTTP_201_CREATED)


class AdminStudentDetailView(APIView):
    """
    GET   /api/v1/auth/students/<id>/ — Chief Admin retrieves student profile with academic scope.
    PATCH /api/v1/auth/students/<id>/ — Chief Admin partially updates student profile & academic enrollment.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get_object(self, pk):
        try:
            return User.objects.select_related(
                "academic_profile__department", "academic_profile__program"
            ).get(pk=pk)
        except User.DoesNotExist:
            return None

    def get(self, request, pk):
        student = self.get_object(pk)
        if not student:
            return Response({"success": False, "errors": {"detail": "Student not found."}}, status=status.HTTP_404_NOT_FOUND)
        if student.role != UserRole.STUDENT:
            return Response({"success": False, "errors": {"detail": "Target user is not a student account."}}, status=status.HTTP_400_BAD_REQUEST)

        serializer = UserProfileSerializer(student)
        return Response({"success": True, "data": serializer.data})

    def patch(self, request, pk):
        student = self.get_object(pk)
        if not student:
            return Response({"success": False, "errors": {"detail": "Student not found."}}, status=status.HTTP_404_NOT_FOUND)
        if student.role != UserRole.STUDENT:
            return Response({"success": False, "errors": {"detail": "Target user is not a student account."}}, status=status.HTTP_400_BAD_REQUEST)

        serializer = StudentUpdateSerializer(
            data=request.data,
            partial=True,
            context={"target_user_id": student.pk, "student": student},
        )
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            updated_student = update_student_account(
                admin_user=request.user,
                student_user=student,
                validated_data=serializer.validated_data,
                ip_address=ip,
                user_agent=ua,
            )
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.error(f"Error updating student {pk}: {exc}")
            return Response({"success": False, "errors": {"detail": str(exc)}}, status=status.HTTP_400_BAD_REQUEST)

        fresh_student = User.objects.select_related(
            "academic_profile__department", "academic_profile__program"
        ).get(pk=updated_student.pk)
        resp_serializer = UserProfileSerializer(fresh_student)
        return Response({
            "success": True,
            "message": "Student account updated successfully.",
            "data": resp_serializer.data,
        }, status=status.HTTP_200_OK)


class AdminUserDetailView(APIView):
    """
    GET    /api/v1/auth/users/<id>/ — Chief Admin retrieves complete profile of any user.
    DELETE /api/v1/auth/users/<id>/ — Chief Admin permanently deletes a user account,
                                      only if no authored academic data or active sessions exist.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request, pk):
        try:
            target_user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"success": False, "errors": {"detail": "User not found."}}, status=status.HTTP_404_NOT_FOUND)

        serializer = UserProfileSerializer(target_user)
        return Response({"success": True, "data": serializer.data})

    def delete(self, request, pk):
        try:
            target_user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"success": False, "errors": {"detail": "User not found."}}, status=status.HTTP_404_NOT_FOUND)

        # Cannot delete yourself
        if target_user.pk == request.user.pk:
            return Response(
                {"success": False, "errors": {"detail": "Administrators cannot delete their own account."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Cannot delete other admin accounts (hard rule)
        if target_user.role == "admin":
            return Response(
                {"success": False, "errors": {"detail": "Administrator accounts cannot be deleted. Deactivate the account instead."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Faculty accounts must NEVER be permanently deleted from the database
        if target_user.role == "faculty":
            return Response(
                {
                    "success": False,
                    "errors": {
                        "detail": "Faculty accounts cannot be permanently deleted. Use the Faculty Offboarding workflow to transfer or archive question papers, reassign or revoke teaching assignments, and deactivate portal access while preserving historical examination records and audit trails."
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Check for authored question papers
        try:
            from exams.models import QuestionPaper
            qp_count = QuestionPaper.objects.filter(created_by=target_user).count()
            if qp_count > 0:
                return Response(
                    {"success": False, "errors": {"detail": f"Cannot delete user '{target_user.email}': they have authored {qp_count} question paper(s). Delete or reassign the papers first."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception:
            pass

        # Check for active exam sessions
        try:
            from sessions.models import ExamSession
            active_sessions = ExamSession.objects.filter(enrollment__student=target_user, status="active").count()
            if active_sessions > 0:
                return Response(
                    {"success": False, "errors": {"detail": f"Cannot delete user '{target_user.email}': they have {active_sessions} active exam session(s) in progress."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception as e:
            logger.warning(f"Error checking active sessions for user {target_user.id}: {e}")

        # Check for submitted exam sessions (historical record)
        try:
            from sessions.models import ExamSession
            session_count = ExamSession.objects.filter(enrollment__student=target_user).count()
            if session_count > 0:
                return Response(
                    {"success": False, "errors": {"detail": f"Cannot delete user '{target_user.email}': they have {session_count} exam session record(s). Deactivate the account to revoke access while preserving the audit trail."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception as e:
            logger.warning(f"Error checking historical sessions for user {target_user.id}: {e}")

        # Check for student examination submissions
        try:
            from submissions.models import Submission
            sub_count = Submission.objects.filter(session__enrollment__student=target_user).count()
            if sub_count > 0:
                return Response(
                    {"success": False, "errors": {"detail": f"Cannot delete user '{target_user.email}': they have {sub_count} submitted examination answer(s). Deactivate the account to revoke access while preserving academic records."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        except Exception as e:
            logger.warning(f"Error checking submissions for user {target_user.id}: {e}")

        email = target_user.email
        full_name = target_user.full_name
        try:
            target_user.delete()
        except ProtectedError as exc:
            return Response(
                {
                    "success": False,
                    "errors": {
                        "detail": f"Cannot delete user '{email}': this account is referenced by protected historical records. Deactivate the account to revoke access while preserving audit integrity."
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        logger.info(f"[ADMIN DELETE] Admin {request.user.email} permanently deleted user {email} ({full_name})")
        AuthAuditLog.log(
            event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED,
            user=request.user,
            email=email,
            success=True,
            ip_address=get_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            details={"action": "permanent_delete", "deleted_user": email, "deleted_name": full_name},
        )

        return Response({"success": True, "message": f"User account for '{email}' has been permanently deleted."}, status=status.HTTP_200_OK)


# ─── Faculty / User Offboarding ───────────────────────────────────────────────

class AdminUserOffboardImpactView(APIView):
    """
    GET /api/v1/auth/users/<id>/offboard-impact/
    Returns a full pre-offboarding impact report: papers authored, active
    assignments, exam sessions, and actionable warnings for the admin.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def get(self, request, pk):
        try:
            target_user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"success": False, "errors": {"detail": "User not found."}}, status=status.HTTP_404_NOT_FOUND)

        if target_user.role == "admin":
            return Response({"success": False, "errors": {"detail": "Administrator accounts cannot be offboarded."}}, status=status.HTTP_400_BAD_REQUEST)

        impact = {}

        # ── Question Papers ──────────────────────────────────────────────────
        try:
            from exams.models import QuestionPaper
            papers = QuestionPaper.objects.filter(created_by=target_user).select_related("subject")
            papers_by_subject = {}
            for p in papers:
                sid = p.subject_id
                if sid not in papers_by_subject:
                    papers_by_subject[sid] = {
                        "subject_id": sid,
                        "subject_code": p.subject.code,
                        "subject_name": p.subject.name,
                        "papers": [],
                    }
                papers_by_subject[sid]["papers"].append({
                    "id": p.id,
                    "title": p.title,
                    "status": p.status,
                    "version": p.version,
                })
            by_status: dict = {}
            for p in papers:
                by_status[p.status] = by_status.get(p.status, 0) + 1
            impact["papers"] = {
                "total": papers.count(),
                "by_status": by_status,
                "by_subject": list(papers_by_subject.values()),
            }
        except Exception:
            impact["papers"] = {"total": 0, "by_status": {}, "by_subject": []}

        # ── Active Faculty Assignments ───────────────────────────────────────
        try:
            from academic.models import FacultySubjectAssignment
            assignments = FacultySubjectAssignment.objects.filter(
                faculty=target_user, is_active=True
            ).select_related("subject", "department", "program")
            impact["assignments"] = [
                {
                    "id": a.id,
                    "subject_id": a.subject_id,
                    "subject_code": a.subject.code,
                    "subject_name": a.subject.name,
                    "department_name": a.department.name if a.department else None,
                    "program_name": a.program.name if a.program else None,
                    "semester": a.semester,
                    "academic_year": a.academic_year,
                }
                for a in assignments
            ]
        except Exception:
            impact["assignments"] = []

        # ── Exam Sessions (student role) ─────────────────────────────────────
        try:
            from sessions.models import ExamSession
            impact["exam_sessions"] = {
                "total": ExamSession.objects.filter(student=target_user).count(),
                "active": ExamSession.objects.filter(student=target_user, status="active").count(),
            }
        except Exception:
            impact["exam_sessions"] = {"total": 0, "active": 0}

        # ── Warnings ────────────────────────────────────────────────────────
        warnings = []
        if not target_user.is_active:
            warnings.append("This user account is already deactivated/offboarded.")
        pending = impact["papers"]["by_status"].get("submitted", 0) + impact["papers"]["by_status"].get("under_review", 0)
        if pending:
            warnings.append(f"{pending} paper(s) are awaiting review. Consider approving or rejecting them before offboarding.")
        if impact["papers"]["by_status"].get("draft", 0):
            warnings.append(f"{impact['papers']['by_status']['draft']} draft paper(s) will remain archived under this account.")
        if impact["exam_sessions"]["active"]:
            warnings.append(f"This user has {impact['exam_sessions']['active']} active exam session(s) currently in progress.")

        impact["warnings"] = warnings
        impact["user"] = {"id": target_user.id, "email": target_user.email, "full_name": target_user.full_name, "role": target_user.role, "is_active": target_user.is_active}

        return Response({"success": True, "data": impact})


class AdminUserOffboardView(APIView):
    """
    POST /api/v1/auth/users/<id>/offboard/
    Atomically:
      1. Validates all transfer targets and assignments upfront
      2. Transfers specified question papers (per subject) to chosen faculty
      3. Transfers or revokes active teaching assignments
      4. Revokes all remaining active assignments
      5. Deactivates account and blacklists all tokens
      6. Records an audit log entry with mandatory admin note/reason
    The user DB row is preserved — no data is deleted.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        try:
            target_user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"success": False, "errors": {"detail": "User not found."}}, status=status.HTTP_404_NOT_FOUND)

        if target_user.pk == request.user.pk:
            return Response({"success": False, "errors": {"detail": "You cannot offboard your own account."}}, status=status.HTTP_400_BAD_REQUEST)

        if target_user.role == "admin":
            return Response({"success": False, "errors": {"detail": "Administrator accounts cannot be offboarded. Deactivate the account instead."}}, status=status.HTTP_400_BAD_REQUEST)

        if not target_user.is_active:
            return Response({"success": False, "errors": {"detail": "This user account is already deactivated/offboarded."}}, status=status.HTTP_400_BAD_REQUEST)

        reason = request.data.get("reason", "").strip()
        if not reason:
            return Response({"success": False, "errors": {"detail": "A reason/note is required for offboarding. Please document what happened."}}, status=status.HTTP_400_BAD_REQUEST)

        # paper_transfers: [{subject_id, to_faculty_id}]  — to_faculty_id null = keep archived under this user
        paper_transfers = request.data.get("paper_transfers", [])
        # assignment_transfers: [{assignment_id, to_faculty_id}]  — to_faculty_id null = revoke only
        assignment_transfers = request.data.get("assignment_transfers", [])

        from exams.models import QuestionPaper
        from academic.models import FacultySubjectAssignment

        # ── Pre-validate paper transfer targets ────────────────────────
        validated_paper_transfers = []
        for t in paper_transfers:
            subject_id = t.get("subject_id")
            to_faculty_id = t.get("to_faculty_id")
            if not subject_id:
                continue
            if to_faculty_id:
                try:
                    recipient = User.objects.get(pk=to_faculty_id, role__in=["faculty", "admin"], is_active=True)
                    if recipient.pk == target_user.pk:
                        return Response({"success": False, "errors": {"detail": "Cannot transfer question papers to the user being offboarded."}}, status=status.HTTP_400_BAD_REQUEST)
                except User.DoesNotExist:
                    return Response({"success": False, "errors": {"detail": f"Target faculty recipient (ID {to_faculty_id}) is invalid, inactive, or unauthorized."}}, status=status.HTTP_400_BAD_REQUEST)
                validated_paper_transfers.append((subject_id, recipient))

        # ── Pre-validate teaching assignment transfer targets ───────────
        validated_assignment_transfers = []
        for t in assignment_transfers:
            assignment_id = t.get("assignment_id")
            to_faculty_id = t.get("to_faculty_id")
            if not assignment_id:
                continue
            try:
                assignment = FacultySubjectAssignment.objects.get(pk=assignment_id, faculty=target_user)
            except FacultySubjectAssignment.DoesNotExist:
                return Response({"success": False, "errors": {"detail": f"Teaching assignment (ID {assignment_id}) not found for this user."}}, status=status.HTTP_400_BAD_REQUEST)

            recipient = None
            if to_faculty_id:
                try:
                    recipient = User.objects.get(pk=to_faculty_id, role__in=["faculty", "admin"], is_active=True)
                    if recipient.pk == target_user.pk:
                        return Response({"success": False, "errors": {"detail": "Cannot transfer teaching assignment to the user being offboarded."}}, status=status.HTTP_400_BAD_REQUEST)
                except User.DoesNotExist:
                    return Response({"success": False, "errors": {"detail": f"Target assignment recipient faculty (ID {to_faculty_id}) is invalid, inactive, or unauthorized."}}, status=status.HTTP_400_BAD_REQUEST)
            validated_assignment_transfers.append((assignment, recipient))

        from django.db import transaction
        transferred_papers = 0
        transferred_assignments = 0

        with transaction.atomic():
            # ── Transfer question paper ownership ──────────────────────────
            for subject_id, recipient in validated_paper_transfers:
                updated = QuestionPaper.objects.filter(
                    created_by=target_user, subject_id=subject_id
                ).update(created_by=recipient)
                transferred_papers += updated

            # ── Transfer / revoke teaching assignments ─────────────────────
            for assignment, recipient in validated_assignment_transfers:
                if recipient:
                    FacultySubjectAssignment.objects.get_or_create(
                        faculty=recipient,
                        subject=assignment.subject,
                        department=assignment.department,
                        program=assignment.program,
                        semester=assignment.semester,
                        section=assignment.section,
                        academic_year=assignment.academic_year,
                        defaults={"is_active": True},
                    )
                    transferred_assignments += 1
                assignment.delete()

            # Revoke any remaining active assignments not explicitly handled
            FacultySubjectAssignment.objects.filter(faculty=target_user, is_active=True).update(is_active=False)

            # ── Deactivate account ─────────────────────────────────────────
            target_user.is_active = False
            target_user.save(update_fields=["is_active"])

            # ── Blacklist all outstanding tokens ───────────────────────────
            try:
                from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
                from rest_framework_simplejwt.tokens import RefreshToken as RT
                for token in OutstandingToken.objects.filter(user=target_user):
                    try:
                        RT(token.token).blacklist()
                    except Exception:
                        pass
            except Exception:
                pass

        # ── Audit Log ──────────────────────────────────────────────────────
        AuthAuditLog.log(
            event_type=AuthAuditEventType.ACCOUNT_DEACTIVATED,
            user=request.user,
            email=target_user.email,
            success=True,
            ip_address=get_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            details={
                "action": "offboarded",
                "offboarded_user": target_user.email,
                "offboarded_name": target_user.full_name,
                "offboarded_role": target_user.role,
                "reason": reason,
                "papers_transferred": transferred_papers,
                "assignments_transferred": transferred_assignments,
                "paper_transfers": paper_transfers,
                "assignment_transfers": assignment_transfers,
            },
        )

        logger.info(
            f"[OFFBOARD] Admin {request.user.email} offboarded {target_user.email} ({target_user.role}). "
            f"Papers transferred: {transferred_papers}. Assignments transferred: {transferred_assignments}. "
            f"Reason: {reason}"
        )

        return Response({
            "success": True,
            "message": (
                f"'{target_user.full_name}' ({target_user.email}) has been successfully offboarded. "
                f"Access revoked, {transferred_papers} paper(s) and {transferred_assignments} assignment(s) transferred."
            ),
        })


class AdminUserActivateView(APIView):
    """
    POST /api/v1/auth/users/<id>/activate/ — Chief Admin activates account.
    """

    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        try:
            target_user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"success": False, "errors": {"detail": "User not found."}}, status=status.HTTP_404_NOT_FOUND)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")
        activate_user_account(request.user, target_user, ip_address=ip, user_agent=ua)
        return Response({"success": True, "message": f"User {target_user.email} activated."})


class AdminUserDeactivateView(APIView):
    """
    POST /api/v1/auth/users/<id>/deactivate/ — Chief Admin deactivates account.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        try:
            target_user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"success": False, "errors": {"detail": "User not found."}}, status=status.HTTP_404_NOT_FOUND)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            deactivate_user_account(request.user, target_user, ip_address=ip, user_agent=ua)
            return Response({"success": True, "message": f"User {target_user.email} deactivated."})
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)


class AdminUserForceResetView(APIView):
    """
    POST /api/v1/auth/users/<id>/force-password-reset/
    Chief Admin forces temporary password reset on a user.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        try:
            target_user = User.objects.get(pk=pk)
        except User.DoesNotExist:
            return Response({"success": False, "errors": {"detail": "User not found."}}, status=status.HTTP_404_NOT_FOUND)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")
        temp_pwd = force_user_password_reset(request.user, target_user, ip_address=ip, user_agent=ua)

        return Response({
            "success": True,
            "message": f"Password reset forced for {target_user.email}.",
            "data": {
                "user_name": target_user.full_name,
                "full_name": target_user.full_name,
                "email": target_user.email,
                "role": target_user.role,
                "internal_id": target_user.internal_id or "",
                "enrollment_id": target_user.enrollment_id or "",
                "temporary_password": temp_pwd,
                "must_change_password": True,
            }
        })


class AdminAuthAuditLogView(generics.ListAPIView):
    """
    GET /api/v1/auth/audit-logs/ — Chief Admin view for authentication audit trail.
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = AuthAuditLogSerializer

    def get_queryset(self):
        qs = AuthAuditLog.objects.all().select_related("user")
        event_type = self.request.query_params.get("event_type")
        if event_type:
            qs = qs.filter(event_type=event_type)
        email = self.request.query_params.get("email")
        if email:
            qs = qs.filter(email__icontains=email)
        return qs[:200]


# ─── General User Directory & Legacy Bulk Import ──────────────────────────────

class AdminUserPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 5000

    def paginate_queryset(self, queryset, request, view=None):
        if (
            request.query_params.get("pagination", "").lower() in ("false", "0", "none")
            or request.query_params.get("all", "").lower() in ("true", "1")
            or request.query_params.get("unpaginated", "").lower() in ("true", "1")
        ):
            return None
        return super().paginate_queryset(queryset, request, view=view)


class AdminUserListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/auth/users/ — list all users with filtering (admin only)
    POST /api/v1/auth/users/ — create user (admin only, backward-compatible)
    """
    permission_classes = [IsAuthenticated, IsAdmin]
    serializer_class = AdminUserCreateSerializer
    pagination_class = AdminUserPagination

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response({
            "count": len(serializer.data),
            "results": serializer.data,
            "data": serializer.data,
            "next": None,
            "previous": None,
        })

    def get_queryset(self):
        qs = User.objects.all().select_related(
            "academic_profile__department", "academic_profile__program"
        ).order_by("-date_joined")
        role = self.request.query_params.get("role")
        if role:
            qs = qs.filter(role=role)
        search = self.request.query_params.get("search")
        if search:
            from django.db.models import Q
            qs = qs.filter(
                Q(email__icontains=search)
                | Q(full_name__icontains=search)
                | Q(internal_id__icontains=search)
                | Q(enrollment_id__icontains=search)
            )
        status_filter = self.request.query_params.get("status")
        is_active_param = self.request.query_params.get("is_active")
        if is_active_param is not None:
            if str(is_active_param).lower() in ("true", "1"):
                qs = qs.filter(is_active=True)
            elif str(is_active_param).lower() in ("false", "0"):
                qs = qs.filter(is_active=False)
        elif status_filter == "active":
            qs = qs.filter(is_active=True)
        elif status_filter == "inactive":
            qs = qs.filter(is_active=False)
        elif status_filter == "must_change_password":
            qs = qs.filter(must_change_password=True)
        dept_param = self.request.query_params.get("department_id") or self.request.query_params.get("department")
        if dept_param:
            if str(dept_param).isdigit():
                qs = qs.filter(
                    Q(subject_assignments__department_id=int(dept_param), subject_assignments__is_active=True)
                    | Q(academic_profile__department_id=int(dept_param))
                )
            else:
                qs = qs.filter(
                    Q(subject_assignments__department__code__iexact=dept_param, subject_assignments__is_active=True)
                    | Q(academic_profile__department__code__iexact=dept_param)
                    | Q(department__iexact=dept_param)
                )

        prog_param = self.request.query_params.get("program_id") or self.request.query_params.get("program")
        if prog_param:
            if str(prog_param).isdigit():
                qs = qs.filter(
                    Q(subject_assignments__program_id=int(prog_param), subject_assignments__is_active=True)
                    | Q(academic_profile__program_id=int(prog_param))
                )
            else:
                qs = qs.filter(
                    Q(subject_assignments__program__code__iexact=prog_param, subject_assignments__is_active=True)
                    | Q(academic_profile__program__code__iexact=prog_param)
                )

        return qs.distinct()

    def get_serializer_class(self):
        if self.request.method == "GET":
            return UserProfileSerializer
        return AdminUserCreateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        user_data = UserProfileSerializer(user).data
        temp_pwd = getattr(user, "_temp_password", None)
        return Response({
            "success": True,
            "message": "User account created successfully.",
            "data": {
                "user": user_data,
                "user_name": user.full_name,
                "full_name": user.full_name,
                "email": user.email,
                "role": user.role,
                "internal_id": user.internal_id,
                "enrollment_id": user.enrollment_id,
                "temporary_password": temp_pwd,
                "must_change_password": user.must_change_password,
            }
        }, status=status.HTTP_201_CREATED)


class AdminStudentBulkImportValidateView(APIView):
    """
    POST /api/v1/auth/students/bulk-import/validate/
    Dry-run pre-validation of student CSV file without creating any accounts.
    Returns row-by-row validation status and preview data.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        csv_file = request.FILES.get("file")
        if not csv_file and "file" in request.data:
            csv_file = request.data.get("file")
        elif not csv_file and "csv_text" in request.data:
            csv_file = request.data.get("csv_text")

        if not csv_file:
            return Response(
                {"success": False, "errors": {"file": "A valid CSV file or csv_text is required."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        val_result = validate_student_bulk_csv(csv_file)
        if not val_result["is_valid"]:
            return Response({
                "success": False,
                "message": val_result.get("file_error") or "CSV validation failed. Please fix row errors before importing.",
                "errors": {
                    "detail": val_result.get("file_error") or "CSV validation failed.",
                    "row_errors": val_result["errors"],
                    "file_error": val_result.get("file_error"),
                },
                "data": {
                    "is_valid": False,
                    "total_rows": val_result["total_rows"],
                    "valid_rows_count": val_result["valid_count"],
                    "valid_count": val_result["valid_count"],
                    "error_rows_count": val_result["error_count"],
                    "error_count": val_result["error_count"],
                    "errors": val_result["errors"],
                    "row_errors": val_result["errors"],
                    "preview_rows": val_result["preview_rows"],
                    "valid_rows": val_result.get("valid_rows", []),
                }
            }, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            "success": True,
            "message": "CSV validation passed successfully.",
            "data": {
                "is_valid": True,
                "total_rows": val_result["total_rows"],
                "valid_rows_count": val_result["valid_count"],
                "valid_count": val_result["valid_count"],
                "error_rows_count": 0,
                "error_count": 0,
                "errors": [],
                "row_errors": [],
                "preview_rows": val_result["preview_rows"],
                "valid_rows": val_result.get("valid_rows", []),
            }
        }, status=status.HTTP_200_OK)


class AdminBulkImportStudentsView(APIView):
    """
    POST /api/v1/auth/students/bulk-import/
    POST /api/v1/auth/users/import/
    Atomic bulk ingestion of students from validated CSV file.
    Reuses canonical create_student_account(...) service, generating internal IDs and temporary passwords.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        dry_run = request.query_params.get("dry_run", "").lower() in ("true", "1") or \
                  request.query_params.get("validate_only", "").lower() in ("true", "1")

        csv_file = request.FILES.get("file")
        if not csv_file and "file" in request.data:
            csv_file = request.data.get("file")
        elif not csv_file and "csv_text" in request.data:
            csv_file = request.data.get("csv_text")

        if not csv_file:
            return Response(
                {"success": False, "errors": {"file": "A valid CSV file or csv_text is required."}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if dry_run:
            val_result = validate_student_bulk_csv(csv_file)
            if not val_result["is_valid"]:
                return Response({
                    "success": False,
                    "message": val_result.get("file_error") or "CSV validation failed.",
                    "errors": {
                        "detail": val_result.get("file_error") or "CSV validation failed.",
                        "row_errors": val_result["errors"],
                        "file_error": val_result.get("file_error"),
                    },
                    "data": {
                        "is_valid": False,
                        "total_rows": val_result["total_rows"],
                        "valid_rows_count": val_result["valid_count"],
                        "valid_count": val_result["valid_count"],
                        "error_rows_count": val_result["error_count"],
                        "error_count": val_result["error_count"],
                        "errors": val_result["errors"],
                        "row_errors": val_result["errors"],
                        "preview_rows": val_result["preview_rows"],
                        "valid_rows": val_result.get("valid_rows", []),
                    }
                }, status=status.HTTP_400_BAD_REQUEST)

            return Response({
                "success": True,
                "message": "CSV pre-validation successful.",
                "data": {
                    "is_valid": True,
                    "total_rows": val_result["total_rows"],
                    "valid_rows_count": val_result["valid_count"],
                    "valid_count": val_result["valid_count"],
                    "error_rows_count": 0,
                    "error_count": 0,
                    "errors": [],
                    "row_errors": [],
                    "preview_rows": val_result["preview_rows"],
                    "valid_rows": val_result.get("valid_rows", []),
                }
            }, status=status.HTTP_200_OK)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            result = execute_student_bulk_import(
                admin_user=request.user,
                file_or_content=csv_file,
                ip_address=ip,
                user_agent=ua,
            )
            if "data" in result:
                result["data"]["created_students"] = result["data"].get("students", [])
            return Response(result, status=status.HTTP_201_CREATED)
        except StudentBulkImportError as exc:
            return Response({
                "success": False,
                "message": exc.message,
                "errors": {
                    "detail": exc.message,
                    "row_errors": exc.row_errors,
                    "file_error": exc.val_result.get("file_error"),
                },
                "data": {
                    "total_rows": exc.val_result.get("total_rows", 0),
                    "valid_count": exc.val_result.get("valid_count", 0),
                    "error_count": exc.val_result.get("error_count", 0),
                    "errors": exc.row_errors,
                    "row_errors": exc.row_errors,
                    "preview_rows": exc.val_result.get("preview_rows", []),
                }
            }, status=status.HTTP_400_BAD_REQUEST)
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response({"success": False, "errors": {"detail": str(exc)}}, status=status.HTTP_400_BAD_REQUEST)


class AdminLegacyUserImportWrapperView(APIView):
    """
    POST /api/v1/auth/users/import/
    [DEPRECATED COMPATIBILITY WRAPPER]
    Canonical route is POST /api/v1/auth/students/bulk-import/.
    This endpoint is retained solely as a thin proxy for legacy callers.
    It executes the exact canonical student bulk-import pipeline, with zero separate creation logic,
    zero bypass of StudentAcademicEnrollment, and no acceptance of arbitrary plaintext passwords.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, *args, **kwargs):
        logger.warning(
            "[DEPRECATED] Admin %s accessed legacy endpoint POST /api/v1/auth/users/import/. "
            "Please migrate to canonical route POST /api/v1/auth/students/bulk-import/.",
            getattr(request.user, "email", "unknown"),
        )
        delegate_view = AdminBulkImportStudentsView.as_view()
        response = delegate_view(request._request, *args, **kwargs)
        response["Warning"] = '299 - "POST /api/v1/auth/users/import/ is deprecated. Use POST /api/v1/auth/students/bulk-import/."'
        response["Link"] = '</api/v1/auth/students/bulk-import/>; rel="canonical"'
        return response


# ─── Email-based Setup and Reset Views (Phase P6 Stage 4) ──────────────────────

class AdminStudentSendSetupEmailView(APIView):
    """
    POST /api/v1/auth/students/<id>/send-setup-email/
    Admin dispatches a single-use account setup invitation email to an individual student.
    Does NOT expose raw tokens, OTPs, or passwords.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        student = User.objects.filter(pk=pk).first()
        if not student:
            return Response({"detail": "Student not found."}, status=status.HTTP_404_NOT_FOUND)

        if student.role != UserRole.STUDENT:
            return Response({"detail": "Target user is not a student."}, status=status.HTTP_400_BAD_REQUEST)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            send_student_setup_email(admin_user=request.user, student_user=student, ip_address=ip, user_agent=ua)
            return Response({
                "message": "Account setup instructions have been sent to the student's registered email address."
            }, status=status.HTTP_200_OK)
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.error("Error sending setup email to student %s: %s", pk, exc)
            return Response({"detail": "Failed to send setup email."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class AdminStudentSendResetEmailView(APIView):
    """
    POST /api/v1/auth/students/<id>/send-reset-email/
    Admin dispatches a single-use password recovery email to an individual student.
    Does NOT expose raw tokens, OTPs, or passwords.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request, pk):
        student = User.objects.filter(pk=pk).first()
        if not student:
            return Response({"detail": "Student not found."}, status=status.HTTP_404_NOT_FOUND)

        if student.role != UserRole.STUDENT:
            return Response({"detail": "Target user is not a student."}, status=status.HTTP_400_BAD_REQUEST)

        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            send_student_reset_email(admin_user=request.user, student_user=student, ip_address=ip, user_agent=ua)
            return Response({
                "message": "Password reset instructions have been sent to the student's registered email address."
            }, status=status.HTTP_200_OK)
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.error("Error sending reset email to student %s: %s", pk, exc)
            return Response({"detail": "Failed to send reset email."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class AdminStudentBulkEmailPreviewView(APIView):
    """
    POST /api/v1/auth/students/bulk-email/preview/
    Admin previews candidate student count matching academic targeting filters.
    Returns recipient count and filters safely without sending any emails.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        serializer = BulkEmailRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        email_type = serializer.validated_data["email_type"]
        filters = serializer.validated_data.get("filters", {})

        try:
            validated_filters = validate_bulk_email_filters(filters)
            requested_count, eligible_students = get_bulk_email_targets(validated_filters)
            return Response({
                "count": len(eligible_students),
                "matching_count": len(eligible_students),
                "eligible": len(eligible_students),
                "requested": requested_count,
                "email_type": email_type,
                "filters": validated_filters,
            }, status=status.HTTP_200_OK)
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)


class AdminStudentBulkEmailDispatchView(APIView):
    """
    POST /api/v1/auth/students/bulk-email/
    Admin dispatches individual setup or reset emails to all students matching targeting filters.
    Each student receives an independent, single-use token.
    """
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request):
        serializer = BulkEmailRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        email_type = serializer.validated_data["email_type"]
        filters = serializer.validated_data.get("filters", {})
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            stats = dispatch_bulk_student_emails(
                admin_user=request.user,
                email_type=email_type,
                filters=filters,
                ip_address=ip,
                user_agent=ua,
            )
            return Response(stats, status=status.HTTP_200_OK)
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)


class AccountSetupConfirmView(APIView):
    """
    POST /api/v1/auth/setup/confirm/
    Completes initial student account setup with single-use cryptographic token.
    Token is burned immediately upon completion.
    """
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetRateThrottle]

    def post(self, request):
        serializer = AccountSetupConfirmSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({"success": False, "errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        token = serializer.validated_data["token"]
        new_pwd = serializer.validated_data["new_password"]
        ip = get_client_ip(request)
        ua = request.META.get("HTTP_USER_AGENT", "")

        try:
            confirm_account_setup(token, new_pwd, ip_address=ip, user_agent=ua)
            return Response(
                {"success": True, "message": "Account setup completed successfully. You may now log in."},
                status=status.HTTP_200_OK,
            )
        except DjangoValidationError as exc:
            msg = exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            return Response({"success": False, "errors": msg}, status=status.HTTP_400_BAD_REQUEST)

