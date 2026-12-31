"""
Custom exception handler for DRF.
Returns consistent JSON error shapes across all endpoints.
"""

import logging
from django.db.models import ProtectedError
from rest_framework import status
from rest_framework.views import exception_handler
from rest_framework.response import Response

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)

    if response is None and isinstance(exc, ProtectedError):
        # Extract friendly protected error message
        protected_objects = exc.protected_objects
        count = len(protected_objects) if protected_objects else 0
        names = set()
        if protected_objects:
            for obj in protected_objects:
                verbose_name = getattr(getattr(obj, "_meta", None), "verbose_name", None)
                if verbose_name:
                    names.add(str(verbose_name).title())
                else:
                    names.add(obj.__class__.__name__)
        if names:
            types_str = ", ".join(sorted(names))
            detail = f"Cannot delete this record because it is referenced by existing {types_str} record(s)."
        elif count > 0:
            detail = f"Cannot delete this record because it is referenced by {count} protected record(s) in the system."
        else:
            detail = "Cannot delete this record because it is referenced by other protected records in the system."
        response = Response(
            {"detail": detail},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if response is not None:
        # Wrap DRF errors in a consistent envelope
        error_data = {
            "success": False,
            "errors": response.data,
        }
        response.data = error_data
        request = context.get("request")
        path = getattr(request, "path", "unknown") if request else "unknown"
        logger.warning(
            "API error %s on %s: %s",
            response.status_code,
            path,
            exc,
        )

    return response
