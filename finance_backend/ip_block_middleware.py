"""Reject requests from blocked IP addresses."""

from __future__ import annotations

from django.http import HttpRequest, JsonResponse
from django.utils.deprecation import MiddlewareMixin

from core.audit_helpers import audit_ip_block_denied
from core.ip_block_service import is_ip_blocked, normalize_ip


class IpBlockMiddleware(MiddlewareMixin):
    def process_request(self, request: HttpRequest):
        if request.path.startswith("/static/") or request.path.startswith("/media/"):
            return None
        ip = normalize_ip(request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR"))
        if ip and is_ip_blocked(ip):
            audit_ip_block_denied(request, ip)
            return JsonResponse(
                {
                    "success": False,
                    "error": {
                        "code": "ip_blocked",
                        "message": "Access from this network is temporarily blocked.",
                        "details": {},
                    },
                },
                status=403,
            )
        return None
