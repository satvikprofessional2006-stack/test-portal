"""Grading app URL configuration."""
from django.urls import path
from .views import (
    FacultyExamListView,
    FacultyExamResultListView,
    FacultyExamSubmissionListView,
    FacultyStudentResultDetailView,
    ManualGradeView,
    ScoreAdjustmentView,
    GradingAuditHistoryView,
    ExamResultLockView,
    AdminOverrideGradeView,
    StudentResultListView,
    StudentResultDetailView,
)

urlpatterns = [
    # Faculty: list accessible exams with grading context
    path("exams/", FacultyExamListView.as_view(), name="grading-exam-list"),

    # Faculty: student result list for a specific exam
    path("exams/<int:exam_id>/results/", FacultyExamResultListView.as_view(), name="grading-exam-results"),

    # Faculty: submissions list for a specific exam (strictly section-scoped)
    path("exams/<int:exam_id>/submissions/", FacultyExamSubmissionListView.as_view(), name="grading-exam-submissions"),

    # Faculty: student result detail (question-by-question)
    path(
        "exams/<int:exam_id>/results/<int:enrollment_id>/",
        FacultyStudentResultDetailView.as_view(),
        name="grading-student-result-detail",
    ),

    # Faculty: manual grade (long-answer)
    path(
        "submissions/<int:submission_id>/grade/",
        ManualGradeView.as_view(),
        name="grading-manual-grade",
    ),

    # Faculty: score adjustment (auto-evaluated questions)
    path(
        "submissions/<int:submission_id>/adjust/",
        ScoreAdjustmentView.as_view(),
        name="grading-score-adjust",
    ),

    # Faculty/Admin: audit history for a submission
    path(
        "submissions/<int:submission_id>/audit/",
        GradingAuditHistoryView.as_view(),
        name="grading-audit-history",
    ),

    # Admin: result lock/publish management
    path("exams/<int:exam_id>/lock/", ExamResultLockView.as_view(), name="grading-result-lock"),

    # Admin: override grade on locked result
    path(
        "submissions/<int:submission_id>/override-grade/",
        AdminOverrideGradeView.as_view(),
        name="grading-admin-override",
    ),

    # Student: list own published results
    path(
        "student/results/",
        StudentResultListView.as_view(),
        name="grading-student-result-list",
    ),

    # Student: detail view for own published result on a specific exam
    path(
        "student/results/<int:exam_id>/",
        StudentResultDetailView.as_view(),
        name="grading-student-result-detail-self",
    ),
]
