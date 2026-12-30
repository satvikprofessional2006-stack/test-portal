"""Sessions URL configuration."""

from django.urls import path
from .views import (
    EnterExamView,
    LockdownChallengeView,
    LaunchTicketView,
    LaunchExchangeView,
    ClientInfoView,
    ClientDownloadView,
    TimerView,
    HeartbeatView,
    AutosaveView,
    DraftRetrieveView,
    UniversalAnswerDraftView,
    UniversalAnswerDraftListView,
    UniversalAnswerSubmitView,
    CompleteExamView,
    AdminActiveSessionsView,
    AdminTerminateSessionView,
    AdminExtendSessionView,
    AdminResetSessionView,
    AdminReopenSessionView,
)

urlpatterns = [
    # Student
    path("launch-ticket/", LaunchTicketView.as_view(), name="session-launch-ticket"),
    path("launch-exchange/", LaunchExchangeView.as_view(), name="session-launch-exchange"),
    path("client/info/", ClientInfoView.as_view(), name="session-client-info"),
    path("client/download/", ClientDownloadView.as_view(), name="session-client-download"),
    path("lockdown-challenge/<int:exam_id>/", LockdownChallengeView.as_view(), name="session-lockdown-challenge"),
    path("enter/<int:exam_id>/", EnterExamView.as_view(), name="session-enter"),
    path("timer/", TimerView.as_view(), name="session-timer"),
    path("heartbeat/", HeartbeatView.as_view(), name="session-heartbeat"),
    path("autosave/", AutosaveView.as_view(), name="session-autosave"),
    path("drafts/<int:question_id>/", DraftRetrieveView.as_view(), name="session-drafts"),
    path("<int:session_id>/answers/draft/", UniversalAnswerDraftView.as_view(), name="session-answer-draft-save"),
    path("<int:session_id>/answers/drafts/", UniversalAnswerDraftListView.as_view(), name="session-answer-drafts-list"),
    path("<int:session_id>/answers/submit/", UniversalAnswerSubmitView.as_view(), name="session-answer-submit"),
    path("complete/", CompleteExamView.as_view(), name="session-complete"),

    # Admin
    path("active/", AdminActiveSessionsView.as_view(), name="admin-active-sessions"),
    path("<int:session_id>/terminate/", AdminTerminateSessionView.as_view(), name="admin-terminate-session"),
    path("<int:session_id>/extend/", AdminExtendSessionView.as_view(), name="admin-extend-session"),
    path("<int:session_id>/reset/", AdminResetSessionView.as_view(), name="admin-reset-session"),
    path("<int:session_id>/reopen/", AdminReopenSessionView.as_view(), name="admin-reopen-session"),
    path("enrollment/<int:enrollment_id>/reopen/", AdminReopenSessionView.as_view(), name="admin-reopen-enrollment"),
]
