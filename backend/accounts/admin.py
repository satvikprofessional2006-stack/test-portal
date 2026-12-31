from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User, UserRole, AuthAuditLog


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "full_name", "role", "internal_id", "enrollment_id", "is_active", "must_change_password")
    list_filter = ("role", "is_active", "must_change_password", "is_staff")
    search_fields = ("email", "full_name", "internal_id", "enrollment_id", "roll_number")
    ordering = ("email",)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Identity", {"fields": ("full_name", "internal_id", "enrollment_id", "roll_number", "institution", "department", "batch_year")}),
        ("Permissions & Lifecycle", {"fields": ("role", "is_active", "must_change_password", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("date_joined", "last_login")}),
    )
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "full_name", "role", "internal_id", "enrollment_id", "password1", "password2"),
        }),
    )
    readonly_fields = ("date_joined", "last_login")


@admin.register(AuthAuditLog)
class AuthAuditLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "event_type", "email", "success", "ip_address")
    list_filter = ("event_type", "success")
    search_fields = ("email", "ip_address")
    readonly_fields = ("timestamp", "user", "email", "event_type", "success", "ip_address", "user_agent", "details")
    ordering = ("-timestamp",)

