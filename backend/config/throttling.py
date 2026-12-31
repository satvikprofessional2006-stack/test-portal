"""
Production DRF Throttling & Rate Limiting System.
Protects authentication, execution, and student endpoints from brute-force and resource exhaustion.
"""

from rest_framework.throttling import SimpleRateThrottle
from accounts.services import get_client_ip


class LoginRateThrottle(SimpleRateThrottle):
    """
    Throttles POST /api/v1/auth/login/ attempts.
    Scopes by (IP + Email) to prevent brute force against specific user accounts
    without causing denial of service to other users sharing an institutional NAT/IP.
    """
    scope = "login"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        ip = get_client_ip(request) or "unknown"
        email = str(request.data.get("email", "")).lower().strip() if hasattr(request, "data") else ""
        ident = f"{ip}_{email}" if email else ip
        return self.cache_format % {
            "scope": self.scope,
            "ident": ident,
        }


class LoginIpRateThrottle(SimpleRateThrottle):
    """
    Broader IP-level throttle for login to prevent large-scale credential stuffing or dictionary attacks.
    """
    scope = "login_ip"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        ip = get_client_ip(request) or "unknown"
        return self.cache_format % {
            "scope": self.scope,
            "ident": ip,
        }


class PasswordResetRateThrottle(SimpleRateThrottle):
    """
    Throttles password reset requests and confirmations.
    """
    scope = "password_reset"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        ip = get_client_ip(request) or "unknown"
        email = str(request.data.get("email", "")).lower().strip() if hasattr(request, "data") else ""
        ident = f"{ip}_{email}" if email else ip
        return self.cache_format % {
            "scope": self.scope,
            "ident": ident,
        }


class OTPRequestRateThrottle(SimpleRateThrottle):
    """
    Throttles POST /api/v1/auth/password-reset/otp/request/
    Scoped by (IP + target email) to prevent mass requests against individual accounts or from specific IPs.
    """
    scope = "otp_request"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        ip = get_client_ip(request) or "unknown"
        email = str(request.data.get("email", "")).lower().strip() if hasattr(request, "data") else ""
        ident = f"{ip}_{email}" if email else ip
        return self.cache_format % {
            "scope": self.scope,
            "ident": ident,
        }


class OTPVerifyRateThrottle(SimpleRateThrottle):
    """
    Throttles POST /api/v1/auth/password-reset/otp/verify/
    Scoped by (IP + target email) to block online automated brute-force attempts.
    """
    scope = "otp_verify"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        ip = get_client_ip(request) or "unknown"
        email = str(request.data.get("email", "")).lower().strip() if hasattr(request, "data") else ""
        ident = f"{ip}_{email}" if email else ip
        return self.cache_format % {
            "scope": self.scope,
            "ident": ident,
        }


class CodeRunRateThrottle(SimpleRateThrottle):
    """
    Throttles code test runs (POST /api/v1/submissions/run/).
    Limits ephemeral container/process resource consumption.
    """
    scope = "code_run"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": str(request.user.pk),
        }


class SubmissionRateThrottle(SimpleRateThrottle):
    """
    Throttles graded exam submissions (POST /api/v1/submissions/submit/).
    """
    scope = "submission"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": str(request.user.pk),
        }


class PreviewLaunchRateThrottle(SimpleRateThrottle):
    """
    Throttles starting live preview containers (POST /api/v1/preview/start/).
    """
    scope = "preview_start"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": str(request.user.pk),
        }


class HeartbeatRateThrottle(SimpleRateThrottle):
    """
    Protective high-ceiling throttle for exam heartbeats.
    Ensures legitimate heartbeat pings (~2/min) are never blocked while capping malicious loops.
    """
    scope = "heartbeat"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": str(request.user.pk),
        }


class AutosaveRateThrottle(SimpleRateThrottle):
    """
    Protective high-ceiling throttle for draft autosaves.
    """
    scope = "autosave"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": str(request.user.pk),
        }


class ResultsRetrievalRateThrottle(SimpleRateThrottle):
    """
    Throttles bulk results/history retrieval.
    """
    scope = "results"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": str(request.user.pk),
        }


class DeviceEnrollmentRateThrottle(SimpleRateThrottle):
    """
    Throttles device registration and lockdown attestation challenge requests.
    """
    scope = "device_enrollment"

    def get_cache_key(self, request, view):
        ident = str(request.user.pk) if (request.user and request.user.is_authenticated) else (get_client_ip(request) or "unknown")
        return self.cache_format % {
            "scope": self.scope,
            "ident": ident,
        }
