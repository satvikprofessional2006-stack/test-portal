"""
Custom DRF permission classes for role-based access control.
"""

from rest_framework.permissions import BasePermission
from .models import UserRole


class IsAdmin(BasePermission):
    """Allow access only to users with role=admin."""
    message = "Administrator access required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.ADMIN
        )


class IsStudent(BasePermission):
    """Allow access only to users with role=student."""
    message = "Student access required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.STUDENT
        )


class IsFaculty(BasePermission):
    """Allow access only to users with role=faculty."""
    message = "Faculty access required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.FACULTY
        )


class IsFacultyOrAdmin(BasePermission):
    """Allow access to faculty or chief admin."""
    message = "Faculty or Administrator access required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role in (UserRole.FACULTY, UserRole.ADMIN)
        )


class IsProctor(BasePermission):
    """Allow access only to users with role=proctor."""
    message = "Proctor access required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.PROCTOR
        )


class IsProctorOrAdmin(BasePermission):
    """Allow access to proctor or chief admin."""
    message = "Proctor or Administrator access required."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role in (UserRole.PROCTOR, UserRole.ADMIN)
        )


class IsAdminOrReadOnly(BasePermission):
    """Allow read for authenticated users; write only for admins."""

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        return request.user.role == UserRole.ADMIN
