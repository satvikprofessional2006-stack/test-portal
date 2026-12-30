"""
Content Security Policy (CSP) Middleware for ExamPortal.

Enforces production-safe, route-differentiated Content-Security-Policy headers:
1. Preview Proxy (/api/v1/preview/proxy/):
   - Restricts frame embedding to 'self' (`frame-ancestors 'self'`) to eliminate clickjacking
     from external origins.
   - Intentionally does NOT impose restrictive parent portal script-src or style-src policies,
     which would break student live-preview applications, Django admin templates, and external CDNs.
2. Django Administration (/admin/):
   - Enforces safe origin isolation (`default-src 'self'`).
   - Allows required Django admin inline scripts and styles (`'unsafe-inline'`).
   - Disallows dangerous plugins (`object-src 'none'`).
   - Restricts embedding to same-origin (`frame-ancestors 'self'`).
3. REST API Endpoints (/api/):
   - Disallows executable content and iframe framing (`default-src 'none'; frame-ancestors 'none'`).
"""

import logging
from django.conf import settings

logger = logging.getLogger(__name__)

# Default policies
DEFAULT_ADMIN_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "font-src 'self' data:; "
    "frame-ancestors 'self'; "
    "object-src 'none'; "
    "base-uri 'self';"
)

DEFAULT_API_CSP = "default-src 'none'; frame-ancestors 'none';"

DEFAULT_PREVIEW_PROXY_CSP = "frame-ancestors 'self';"


class ContentSecurityPolicyMiddleware:
    """
    Applies selective, production-safe Content-Security-Policy headers.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.enabled = getattr(settings, "ENABLE_CSP", True)
        self.admin_csp = getattr(settings, "CSP_ADMIN_POLICY", DEFAULT_ADMIN_CSP)
        self.api_csp = getattr(settings, "CSP_API_POLICY", DEFAULT_API_CSP)
        self.preview_proxy_csp = getattr(settings, "CSP_PREVIEW_PROXY_POLICY", DEFAULT_PREVIEW_PROXY_CSP)

    def __call__(self, request):
        response = self.get_response(request)

        if not self.enabled:
            return response

        # If a view or proxy forwarder already set a custom CSP, do not overwrite
        if "Content-Security-Policy" in response:
            return response

        path = request.path_info

        # 1. Preview proxy route: protect frame-ancestors while allowing internal app scripts
        if path.startswith("/api/v1/preview/proxy/"):
            response["Content-Security-Policy"] = self.preview_proxy_csp
        # 2. Django admin route: allow self + unsafe-inline for admin widgets
        elif path.startswith("/admin/") or path.startswith("/django-admin/"):
            response["Content-Security-Policy"] = self.admin_csp
        # 3. Standard JSON REST API endpoints
        elif path.startswith("/api/"):
            response["Content-Security-Policy"] = self.api_csp

        return response
