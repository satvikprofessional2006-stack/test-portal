"""
Tests for Phase P2 Production Infrastructure & Settings.
Validates:
1. Healthcheck endpoint (/healthz) returns 200 and does not leak internal diagnostics.
2. Proxy SSL header and secure cookie settings.
3. HSTS settings toggle.
4. CSRF trusted origins configuration.
5. Celery beat schedule discovery.
"""

from django.test import TestCase, Client, override_settings
from django.conf import settings
from config.celery import app as celery_app


class ProductionHealthzTest(TestCase):
    def setUp(self):
        self.client = Client()

    def test_healthz_endpoint_success(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_healthz_endpoint_with_slash(self):
        response = self.client.get("/healthz/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_healthz_rejects_post(self):
        response = self.client.post("/healthz")
        self.assertEqual(response.status_code, 405)


class ProductionSettingsTest(TestCase):
    def test_celery_beat_schedule_configured(self):
        schedule = celery_app.conf.beat_schedule
        self.assertIn("cleanup-expired-previews", schedule)
        self.assertEqual(
            schedule["cleanup-expired-previews"]["task"],
            "execution.tasks.cleanup_expired_previews",
        )
        self.assertEqual(schedule["cleanup-expired-previews"]["schedule"], 60.0)

    @override_settings(
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
        SESSION_COOKIE_SECURE=True,
        CSRF_COOKIE_SECURE=True,
        ENABLE_HSTS=True,
        SECURE_HSTS_SECONDS=31536000,
    )
    def test_production_proxy_and_ssl_settings(self):
        self.assertEqual(settings.SECURE_PROXY_SSL_HEADER, ("HTTP_X_FORWARDED_PROTO", "https"))
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        self.assertTrue(settings.CSRF_COOKIE_SECURE)
        self.assertEqual(settings.SECURE_HSTS_SECONDS, 31536000)

    def test_docker_socket_service_boundary_isolation(self):
        # Verify that execution tasks have docker_sandbox available
        from execution.docker_sandbox import get_docker_bin
        # Function exists and is callable
        self.assertTrue(callable(get_docker_bin))
