"""DRF exception handler for consistent API envelopes."""

from __future__ import annotations

from typing import Any

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from core.audit_helpers import audit_financial_permission_denied


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    response = drf_exception_handler(exc, context)
    if response is None:
        return Response(
            {
                "success": False,
                "data": {"code": "server_error", "details": {}},
                "error": "Internal server error",
                "message": "Internal server error",
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    details: dict[str, Any] | list[Any]
    if isinstance(response.data, dict):
        details = response.data
    else:
        details = {"detail": response.data}

    code = "request_error"
    if response.status_code == 400:
        code = "validation_error"
    elif response.status_code == 401:
        code = "unauthorized"
    elif response.status_code == 403:
        code = "forbidden"
    elif response.status_code == 404:
        code = "not_found"
    elif response.status_code == 429:
        code = "rate_limited"

    human = "Request failed"
    if response.status_code == 401:
        human = "Authentication required"
    elif response.status_code == 403:
        human = "Permission denied"
    elif response.status_code == 404:
        human = "Not found"
    elif response.status_code == 429:
        human = "Too many requests"

    request = context.get("request")
    if request is not None and response.status_code == 403:
        audit_financial_permission_denied(request)

    response.data = {
        "success": False,
        "data": {"code": code, "details": details},
        "error": human,
        "message": human,
    }
    return response
