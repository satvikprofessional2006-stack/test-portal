"""accounts URL configuration."""

from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    LoginView,
    LogoutView,
    MeView,
    ChangePasswordView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    PasswordResetOTPRequestView,
    PasswordResetOTPVerifyView,
    AdminFacultyView,
    AdminStudentView,
    AdminStudentDetailView,
    AdminStudentSendSetupEmailView,
    AdminStudentSendResetEmailView,
    AdminStudentBulkEmailPreviewView,
    AdminStudentBulkEmailDispatchView,
    AccountSetupConfirmView,
    AdminUserListCreateView,
    AdminUserDetailView,
    AdminUserActivateView,
    AdminUserDeactivateView,
    AdminUserOffboardImpactView,
    AdminUserOffboardView,
    AdminUserForceResetView,
    AdminAuthAuditLogView,
    AdminBulkImportStudentsView,
    AdminStudentBulkImportValidateView,
    AdminLegacyUserImportWrapperView,
)

urlpatterns = [
    # ─── Auth & Session Control ───────────────────────────────────────────────
    path("login/", LoginView.as_view(), name="auth-login"),
    path("refresh/", TokenRefreshView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path("setup/confirm/", AccountSetupConfirmView.as_view(), name="auth-setup-confirm"),
    path("account-setup/confirm/", AccountSetupConfirmView.as_view(), name="auth-account-setup-confirm"),
    path("password-reset/request/", PasswordResetRequestView.as_view(), name="auth-password-reset-request"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="auth-password-reset-confirm"),
    path("password-reset/otp/request/", PasswordResetOTPRequestView.as_view(), name="auth-password-reset-otp-request"),
    path("password-reset/otp/verify/", PasswordResetOTPVerifyView.as_view(), name="auth-password-reset-otp-verify"),

    # ─── Institutional Provisioning (Chief Admin) ─────────────────────────────
    path("faculty/", AdminFacultyView.as_view(), name="admin-faculty"),
    path("students/", AdminStudentView.as_view(), name="admin-students"),
    path("students/<int:pk>/", AdminStudentDetailView.as_view(), name="admin-student-detail"),
    path("students/<int:pk>/send-setup-email/", AdminStudentSendSetupEmailView.as_view(), name="admin-student-send-setup-email"),
    path("students/<int:pk>/send-reset-email/", AdminStudentSendResetEmailView.as_view(), name="admin-student-send-reset-email"),
    path("students/bulk-email/preview/", AdminStudentBulkEmailPreviewView.as_view(), name="admin-students-bulk-email-preview"),
    path("students/bulk-email/", AdminStudentBulkEmailDispatchView.as_view(), name="admin-students-bulk-email"),
    path("students/bulk-import/", AdminBulkImportStudentsView.as_view(), name="admin-students-bulk-import"),
    path("students/bulk-import/validate/", AdminStudentBulkImportValidateView.as_view(), name="admin-students-bulk-import-validate"),

    # ─── User Management & Lifecycle ──────────────────────────────────────────
    path("users/", AdminUserListCreateView.as_view(), name="admin-users"),
    path("users/<int:pk>/", AdminUserDetailView.as_view(), name="admin-user-detail"),
    path("users/<int:pk>/activate/", AdminUserActivateView.as_view(), name="admin-user-activate"),
    path("users/<int:pk>/deactivate/", AdminUserDeactivateView.as_view(), name="admin-user-deactivate"),
    path("users/<int:pk>/offboard-impact/", AdminUserOffboardImpactView.as_view(), name="admin-user-offboard-impact"),
    path("users/<int:pk>/offboard/", AdminUserOffboardView.as_view(), name="admin-user-offboard"),
    path("users/<int:pk>/force-password-reset/", AdminUserForceResetView.as_view(), name="admin-user-force-reset"),
    path("users/import/", AdminLegacyUserImportWrapperView.as_view(), name="admin-users-import"),

    # ─── Audit Trail ──────────────────────────────────────────────────────────
    path("audit-logs/", AdminAuthAuditLogView.as_view(), name="admin-auth-audit-logs"),
]
