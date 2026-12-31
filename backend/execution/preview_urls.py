"""
Preview URLs.

Routes:
  /api/v1/preview/proxy/<session_token>/
  /api/v1/preview/proxy/<session_token>/<path:subpath>
"""

from django.urls import path
from .preview_proxy_views import PreviewProxyView

urlpatterns = [
    # Support root path with trailing slash
    path("proxy/<str:session_token>/", PreviewProxyView.as_view(), {"subpath": ""}, name="preview-proxy-root"),
    # Support root path without trailing slash
    path("proxy/<str:session_token>", PreviewProxyView.as_view(), {"subpath": ""}, name="preview-proxy-root-noslash"),
    # Support subpaths
    path("proxy/<str:session_token>/<path:subpath>", PreviewProxyView.as_view(), name="preview-proxy"),
]
