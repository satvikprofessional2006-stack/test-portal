"""
URLs for academic hierarchy management and scoped faculty views.
"""

from django.urls import path
from academic.views import (
    DepartmentListCreateView,
    DepartmentDetailView,
    ProgramListCreateView,
    ProgramDetailView,
    SubjectListCreateView,
    SubjectDetailView,
    FacultySubjectAssignmentListCreateView,
    FacultySubjectAssignmentDetailView,
    StudentAcademicEnrollmentListCreateView,
    StudentAcademicEnrollmentDetailView,
    FacultyMySubjectsView,
    EnrollmentProgramMappingListCreateView,
    EnrollmentProgramMappingDetailView,
    StudentAcademicMappingListView,
    StudentAcademicMappingDetailView,
    AcademicReconciliationTriggerView,
)

urlpatterns = [
    path("departments/", DepartmentListCreateView.as_view(), name="academic-department-list"),
    path("departments/<int:pk>/", DepartmentDetailView.as_view(), name="academic-department-detail"),

    path("programs/", ProgramListCreateView.as_view(), name="academic-program-list"),
    path("programs/<int:pk>/", ProgramDetailView.as_view(), name="academic-program-detail"),

    path("subjects/", SubjectListCreateView.as_view(), name="academic-subject-list"),
    path("subjects/<int:pk>/", SubjectDetailView.as_view(), name="academic-subject-detail"),

    path("faculty-assignments/", FacultySubjectAssignmentListCreateView.as_view(), name="academic-faculty-assignment-list"),
    path("faculty-assignments/<int:pk>/", FacultySubjectAssignmentDetailView.as_view(), name="academic-faculty-assignment-detail"),

    path("student-enrollments/", StudentAcademicEnrollmentListCreateView.as_view(), name="academic-student-enrollment-list"),
    path("student-enrollments/<int:pk>/", StudentAcademicEnrollmentDetailView.as_view(), name="academic-student-enrollment-detail"),

    # University Enrollment-ID Academic Mapping & Reconciliation routes
    path("enrollment-mappings/", EnrollmentProgramMappingListCreateView.as_view(), name="academic-enrollment-mapping-list"),
    path("enrollment-mappings/<int:pk>/", EnrollmentProgramMappingDetailView.as_view(), name="academic-enrollment-mapping-detail"),
    path("student-mappings/", StudentAcademicMappingListView.as_view(), name="academic-student-mapping-list"),
    path("student-mappings/<int:pk>/", StudentAcademicMappingDetailView.as_view(), name="academic-student-mapping-detail"),
    path("student-mappings/reconcile/", AcademicReconciliationTriggerView.as_view(), name="academic-student-mapping-reconcile"),

    # Faculty scoped routes
    path("faculty/my-subjects/", FacultyMySubjectsView.as_view(), name="academic-faculty-my-subjects"),
]
