"""Security audit logging to core_securityauditlog."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from core.models import ModelHistory, SecurityAuditLog, User


def _client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return (xff.split(",")[0] or "").strip() or None
    return request.META.get("REMOTE_ADDR")


def _ua(request: HttpRequest | None) -> str:
    if request is None:
        return ""
    return (request.META.get("HTTP_USER_AGENT") or "")[:500]


def write_audit(
    *,
    action: str,
    request: HttpRequest | None = None,
    user: User | None = None,
    actor_label: str = "",
    resource_type: str = "",
    resource_id: str = "",
    success: bool = True,
    detail: str = "",
    before_snapshot: str = "",
    after_snapshot: str = "",
    history_entry: ModelHistory | None = None,
) -> SecurityAuditLog:
    return SecurityAuditLog.objects.create(
        user=user if user and getattr(user, "pk", None) else None,
        actor_label=actor_label[:254],
        ip_address=_client_ip(request),
        user_agent=_ua(request),
        action=action,
        resource_type=resource_type[:80],
        resource_id=str(resource_id)[:64] if resource_id is not None else "",
        success=success,
        detail=detail[:4000] if detail else "",
        before_snapshot=(before_snapshot or "")[:8000],
        after_snapshot=(after_snapshot or "")[:8000],
        history_entry=history_entry,
    )


def mask_email(email: str | None) -> str:
    if not email or "@" not in email:
        return ""
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        return f"{local[0]}***@{domain}"
    return f"{local[0]}***{local[-1]}@{domain}"
