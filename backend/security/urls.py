from django.urls import path
from .views import (
    LogSecurityEventView,
    AdminSecurityEventListView,
    ProctorOverrideView,
    ProctorOverrideTokenGenerateView,
    ProctorDirectAuthorizeView,
    DeviceEnrollmentView,
    DeviceListView,
    DeviceRevocationView,
)

urlpatterns = [
    path("events/", LogSecurityEventView.as_view(), name="security-events-log"),
    path("events/admin/", AdminSecurityEventListView.as_view(), name="security-events-admin"),
    path("proctor-override/", ProctorOverrideView.as_view(), name="security-proctor-override"),
    path("proctor-override/token/", ProctorOverrideTokenGenerateView.as_view(), name="security-proctor-override-token"),
    path("proctor-override/authorize-session/", ProctorDirectAuthorizeView.as_view(), name="security-proctor-direct-authorize"),
    path("devices/", DeviceListView.as_view(), name="security-devices-list"),
    path("devices/enroll/", DeviceEnrollmentView.as_view(), name="security-devices-enroll"),
    path("devices/revoke/", DeviceRevocationView.as_view(), name="security-devices-revoke"),
    path("devices/<int:pk>/revoke/", DeviceRevocationView.as_view(), name="security-devices-revoke-pk"),
]
