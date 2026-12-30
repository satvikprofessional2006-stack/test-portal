"""
Production Health & Status Endpoints.
Lightweight probes for Docker, reverse proxies, and uptime monitors.
"""

from django.db import connection
from django.http import JsonResponse


def healthz(request):
    """
    Lightweight healthcheck endpoint.
    Performs basic database connectivity check.
    Returns:
      200 {"status": "ok"} if system is operational.
      503 {"status": "unhealthy"} if database connectivity fails.
    Does not expose sensitive internal diagnostics or credentials.
    """
    if request.method != "GET":
        return JsonResponse({"status": "method_not_allowed"}, status=405)

    try:
        connection.ensure_connection()
        return JsonResponse({"status": "ok"}, status=200)
    except Exception:
        return JsonResponse({"status": "unhealthy"}, status=503)
