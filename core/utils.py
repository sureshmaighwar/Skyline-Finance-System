"""Shared helpers and standardized API JSON envelopes."""

from __future__ import annotations

from typing import Any

from rest_framework.response import Response


def standard_response(
    success: bool,
    *,
    data: Any = None,
    error: str | None = None,
    message: str = "",
    status: int = 200,
) -> Response:
    """Return DRF Response with `{ success, data, error, message }`."""
    msg = message or ("OK" if success else (error or "Request failed"))
    return Response(
        {
            "success": success,
            "data": data,
            "error": None if success else (error or msg),
            "message": msg,
        },
        status=status,
    )


def ok(data: Any = None, message: str = "OK", status: int = 200) -> Response:
    return standard_response(True, data=data, error=None, message=message, status=status)


def fail(code: str, message: str, *, status: int, details: dict[str, Any] | None = None) -> Response:
    """Error response: `error` and `message` are the human string; `data` holds machine metadata."""
    return Response(
        {
            "success": False,
            "data": {"code": code, "details": details or {}},
            "error": message,
            "message": message,
        },
        status=status,
    )
