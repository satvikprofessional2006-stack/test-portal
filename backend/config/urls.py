"""
Root URL configuration.
Each app owns its own urls.py and is included here under a versioned prefix.
"""

from django.conf import settings
from django.contrib import admin
from django.urls import path, include
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)
from config.views import healthz
from sessions import views as sessions_views

urlpatterns = [
    # Health probe
    path("healthz", healthz, name="healthz"),
    path("healthz/", healthz, name="healthz-slash"),

    # Django admin
    path("django-admin/", admin.site.urls),
    path("admin/", admin.site.urls),

    # API v1
    path("api/v1/auth/", include("accounts.urls")),
    path("api/v1/academic/", include("academic.urls")),
    path("api/v1/exams/", include("exams.urls")),
    path("api/v1/sessions/", include("sessions.urls")),
    path("api/v1/submissions/", include("submissions.urls")),
    path("api/v1/execution/", include("execution.urls")),
    path("api/v1/preview/", include("execution.preview_urls")),
    path("api/v1/security/", include("security.urls")),
    path("api/v1/grading/", include("grading.urls")),
    path("api/v1/client/", include([
        path("info/", sessions_views.ClientInfoView.as_view(), name="client-info-top"),
        path("download/", sessions_views.ClientDownloadView.as_view(), name="client-download-top"),
    ])),

]

# API schema / docs (exposed in DEBUG/development only)
if settings.DEBUG:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
        path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
    ]
