"""Exams URL configuration."""

from django.urls import path
from .views import (
    StudentExamListView,
    StudentExamDetailView,
    AdminExamListCreateView,
    AdminExamDetailView,
    AdminQuestionListCreateView,
    AdminQuestionDetailView,
    AdminTestCaseListCreateView,
    AdminTestCaseDetailView,
    AdminEnrollStudentsView,
    AdminEnrollmentListView,
    AdminExamResultsView,
    ExamSubmissionListView,
    QuestionPaperListCreateView,
    QuestionPaperDetailView,
    QuestionPaperSubmitView,
    QuestionPaperApproveView,
    QuestionPaperRejectView,
    QuestionPaperArchiveView,
    QuestionPaperRestoreView,
    QuestionPaperNewVersionView,
    QuestionPaperVersionsListView,
    QuestionPaperQuestionsListCreateView,
    QuestionPaperQuestionDetailView,
    QuestionPaperTestCaseListCreateView,
    QuestionPaperTestCaseDetailView,
    AdminExamArchiveView,
    AdminExamRestoreView,
    ExamAssignmentListCreateView,
    ExamAssignmentDetailView,
    ReviewQueueListView,
    PaperReviewDetailView,
    FeedbackReceivedListView,
    PaperFeedbackDetailView,
)

urlpatterns = [
    # Student
    path("my/", StudentExamListView.as_view(), name="student-exam-list"),
    path("<int:pk>/detail/", StudentExamDetailView.as_view(), name="student-exam-detail"),

    # Question Papers Review & Feedback (Must be before <int:pk>/)
    path("papers/review-queue/", ReviewQueueListView.as_view(), name="paper-review-queue"),
    path("papers/feedback-received/", FeedbackReceivedListView.as_view(), name="paper-feedback-received"),
    path("papers/<int:paper_id>/review/", PaperReviewDetailView.as_view(), name="paper-review-detail"),
    path("papers/<int:paper_id>/feedback/", PaperFeedbackDetailView.as_view(), name="paper-feedback-detail"),

    # Question Papers (Faculty & Admin)
    path("papers/", QuestionPaperListCreateView.as_view(), name="paper-list-create"),
    path("papers/<int:pk>/", QuestionPaperDetailView.as_view(), name="paper-detail"),
    path("papers/<int:pk>/submit/", QuestionPaperSubmitView.as_view(), name="paper-submit"),
    path("papers/<int:pk>/approve/", QuestionPaperApproveView.as_view(), name="paper-approve"),
    path("papers/<int:pk>/reject/", QuestionPaperRejectView.as_view(), name="paper-reject"),
    path("papers/<int:pk>/archive/", QuestionPaperArchiveView.as_view(), name="paper-archive"),
    path("papers/<int:pk>/restore/", QuestionPaperRestoreView.as_view(), name="paper-restore"),
    path("papers/<int:pk>/new-version/", QuestionPaperNewVersionView.as_view(), name="paper-new-version"),
    path("papers/<int:pk>/versions/", QuestionPaperVersionsListView.as_view(), name="paper-versions"),
    path("papers/<int:paper_id>/questions/", QuestionPaperQuestionsListCreateView.as_view(), name="paper-question-list-create"),
    path("papers/<int:paper_id>/questions/<int:pk>/", QuestionPaperQuestionDetailView.as_view(), name="paper-question-detail"),
    path("papers/<int:paper_id>/questions/<int:question_id>/testcases/", QuestionPaperTestCaseListCreateView.as_view(), name="paper-tc-list-create"),
    path("papers/<int:paper_id>/questions/<int:question_id>/testcases/<int:pk>/", QuestionPaperTestCaseDetailView.as_view(), name="paper-tc-detail"),

    # Admin — exam CRUD
    path("", AdminExamListCreateView.as_view(), name="admin-exam-list-create"),
    path("<int:pk>/", AdminExamDetailView.as_view(), name="admin-exam-detail"),
    path("<int:pk>/archive/", AdminExamArchiveView.as_view(), name="admin-exam-archive"),
    path("<int:pk>/restore/", AdminExamRestoreView.as_view(), name="admin-exam-restore"),

    # Admin — Exam Academic Cohort Assignments
    path("<int:exam_id>/assignments/", ExamAssignmentListCreateView.as_view(), name="exam-assignment-list-create"),
    path("assignments/<int:pk>/", ExamAssignmentDetailView.as_view(), name="exam-assignment-detail"),

    # Admin — questions
    path("<int:exam_id>/questions/", AdminQuestionListCreateView.as_view(), name="admin-question-list-create"),
    path("<int:exam_id>/questions/<int:pk>/", AdminQuestionDetailView.as_view(), name="admin-question-detail"),

    # Admin — test cases
    path("<int:exam_id>/questions/<int:question_id>/testcases/", AdminTestCaseListCreateView.as_view(), name="admin-tc-list-create"),
    path("<int:exam_id>/questions/<int:question_id>/testcases/<int:pk>/", AdminTestCaseDetailView.as_view(), name="admin-tc-detail"),

    # Admin & Faculty — enrollment, submissions & results
    path("<int:exam_id>/enroll/", AdminEnrollStudentsView.as_view(), name="admin-enroll"),
    path("<int:exam_id>/enrollments/", AdminEnrollmentListView.as_view(), name="admin-enrollments"),
    path("<int:exam_id>/submissions/", ExamSubmissionListView.as_view(), name="exam-submissions"),
    path("<int:exam_id>/results/", AdminExamResultsView.as_view(), name="admin-results"),
]
