"""
Execution URL configuration.

Preview lifecycle endpoints (student-facing, auth required):
  POST /api/v1/execution/preview/start/    — start a Django preview container
  GET  /api/v1/execution/preview/status/   — poll container readiness
  POST /api/v1/execution/preview/ping/     — heartbeat to keep container alive
  POST /api/v1/execution/preview/stop/     — stop and remove the container
  POST /api/v1/execution/preview/sync/     — sync changed files into running container (Stage 6)
"""

from django.urls import path
from .preview_views import (
    PreviewStartView,
    PreviewStatusView,
    PreviewPingView,
    PreviewStopView,
    PreviewMonitoringStatsView,
)
from .preview_sync import PreviewSyncView
from .preview_proxy_views import PreviewProxyView
from .vscode_views import (
    VSCodeStartView,
    VSCodeStatusView,
    VSCodeFilesView,
    VSCodeStopView,
    VSCodeAuthCheckView,
    VSCodeAuthorStartView,
    VSCodeAuthorStatusView,
    VSCodeAuthorSyncView,
    VSCodeAuthorStopView,
    VSCodeAuthorTestView,
)
from .vscode_proxy import VSCodeProxyView

urlpatterns = [
    path("preview/start/",  PreviewStartView.as_view(),  name="preview-start"),
    path("preview/status/", PreviewStatusView.as_view(), name="preview-status"),
    path("preview/ping/",   PreviewPingView.as_view(),   name="preview-ping"),
    path("preview/stop/",   PreviewStopView.as_view(),   name="preview-stop"),
    path("preview/sync/",   PreviewSyncView.as_view(),   name="preview-sync"),
    path("preview/admin/stats/", PreviewMonitoringStatsView.as_view(), name="preview-admin-stats"),
    path("preview/proxy/<str:session_token>/", PreviewProxyView.as_view(), {"subpath": ""}, name="exec-preview-proxy-root"),
    path("preview/proxy/<str:session_token>", PreviewProxyView.as_view(), {"subpath": ""}, name="exec-preview-proxy-root-noslash"),
    path("preview/proxy/<str:session_token>/<path:subpath>", PreviewProxyView.as_view(), name="exec-preview-proxy"),

    # VS Code Workspace endpoints
    path("vscode/start/",   VSCodeStartView.as_view(),   name="vscode-start"),
    path("vscode/status/",  VSCodeStatusView.as_view(),  name="vscode-status"),
    path("vscode/files/",   VSCodeFilesView.as_view(),   name="vscode-files"),
    path("vscode/stop/",       VSCodeStopView.as_view(),      name="vscode-stop"),
    path("vscode/auth-check/", VSCodeAuthCheckView.as_view(), name="vscode-auth-check"),
    # Faculty Authoring VS Code endpoints (full VS Code features)
    path("vscode/author/start/",  VSCodeAuthorStartView.as_view(),  name="vscode-author-start"),
    path("vscode/author/status/", VSCodeAuthorStatusView.as_view(), name="vscode-author-status"),
    path("vscode/author/sync/",   VSCodeAuthorSyncView.as_view(),   name="vscode-author-sync"),
    path("vscode/author/stop/",   VSCodeAuthorStopView.as_view(),   name="vscode-author-stop"),
    path("vscode/author/test/",   VSCodeAuthorTestView.as_view(),   name="vscode-author-test"),
    path("vscode/proxy/<str:session_token>/", VSCodeProxyView.as_view(), {"subpath": ""}, name="exec-vscode-proxy-root"),
    path("vscode/proxy/<str:session_token>", VSCodeProxyView.as_view(), {"subpath": ""}, name="exec-vscode-proxy-root-noslash"),
    path("vscode/proxy/<str:session_token>/<path:subpath>", VSCodeProxyView.as_view(), name="exec-vscode-proxy"),
]

