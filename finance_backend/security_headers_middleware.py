"""Additional security-related HTTP response headers."""

from __future__ import annotations

from django.conf import settings
from django.http import HttpRequest, HttpResponse


class SecurityHeadersMiddleware:
    """Set Referrer-Policy, Permissions-Policy, and Content-Security-Policy (baseline)."""

    def __init__(self, get_response):  # type: ignore[no-untyped-def]
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "accelerometer=(), camera=(), geolocation=(), microphone=()")
        if not getattr(settings, "DEBUG", True):
            # Strict CSP for API + Django-served SPA; adjust if hosting third-party scripts.
            csp = (
                "default-src 'self'; "
                "base-uri 'self'; "
                "frame-ancestors 'none'; "
                "form-action 'self'; "
                "script-src 'self' blob:; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https:; "
                "connect-src 'self'; "
                "font-src 'self' data: https://fonts.gstatic.com; "
            )
            response.headers.setdefault("Content-Security-Policy", csp)
        return response
