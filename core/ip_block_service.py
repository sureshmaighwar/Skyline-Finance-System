"""IP blocklist helpers (cache + DB)."""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone

from core.audit import write_audit
from core.models import IpBlock, SecurityAuditLog, User


def _cache_key(ip: str) -> str:
    return f"skyline_ip_blocked:{ip}"


def normalize_ip(ip: str | None) -> str | None:
    if not ip:
        return None
    return ip.strip() or None


def is_ip_blocked(ip: str | None) -> bool:
    ip_norm = normalize_ip(ip)
    if not ip_norm:
        return False
    if cache.get(_cache_key(ip_norm)):
        return True
    now = timezone.now()
    row = (
        IpBlock.objects.filter(ip_address=ip_norm)
        .filter(blocked_until__isnull=True)
        .first()
        or IpBlock.objects.filter(ip_address=ip_norm, blocked_until__gt=now).first()
    )
    if row:
        cache.set(_cache_key(ip_norm), True, 300)
        return True
    return False


def block_ip(
    ip: str,
    *,
    reason: str = "",
    hours: int | None = None,
    is_auto: bool = False,
    created_by: User | None = None,
    request=None,
) -> IpBlock:
    ip_norm = normalize_ip(ip)
    if not ip_norm:
        raise ValueError("IP address is required.")
    duration_hours = hours if hours is not None else int(getattr(settings, "IP_BLOCK_AUTO_DURATION_HOURS", 24))
    blocked_until = None if duration_hours <= 0 else timezone.now() + timedelta(hours=duration_hours)
    row, _created = IpBlock.objects.update_or_create(
        ip_address=ip_norm,
        defaults={
            "reason": (reason or "Blocked")[:255],
            "is_auto": is_auto,
            "blocked_until": blocked_until,
            "created_by": created_by,
        },
    )
    cache.set(_cache_key(ip_norm), True, max(duration_hours * 3600, 300) if duration_hours > 0 else 86400)
    write_audit(
        action="security.ip_block",
        request=request,
        user=created_by,
        resource_type="ip_block",
        resource_id=str(row.id),
        success=True,
        detail=f"blocked {ip_norm}: {reason[:200]}",
    )
    return row


def unblock_ip(ip: str, *, user: User | None = None, request=None) -> bool:
    ip_norm = normalize_ip(ip)
    if not ip_norm:
        return False
    deleted, _ = IpBlock.objects.filter(ip_address=ip_norm).delete()
    cache.delete(_cache_key(ip_norm))
    if deleted:
        write_audit(
            action="security.ip_unblock",
            request=request,
            user=user,
            resource_type="ip_block",
            resource_id=ip_norm,
            success=True,
            detail=f"unblocked {ip_norm}",
        )
    return deleted > 0


def record_ip_login_failure(ip: str | None, *, request=None) -> None:
    ip_norm = normalize_ip(ip)
    if not ip_norm or is_ip_blocked(ip_norm):
        return
    window = int(getattr(settings, "IP_BLOCK_FAIL_WINDOW_SECONDS", 900))
    threshold = int(getattr(settings, "IP_BLOCK_FAIL_THRESHOLD", 20))
    fail_key = f"skyline_ip_fails:{ip_norm}"
    fails = int(cache.get(fail_key, 0)) + 1
    cache.set(fail_key, fails, window)
    if fails >= threshold:
        block_ip(
            ip_norm,
            reason=f"auto: {fails} failed logins in {window // 60} min",
            is_auto=True,
            request=request,
        )
        write_audit(
            action=SecurityAuditLog.ACTION_AUTH_LOCKOUT,
            request=request,
            actor_label=ip_norm,
            success=False,
            detail=f"IP auto-block after {fails} failed logins",
        )


def list_active_ip_blocks() -> list[dict[str, Any]]:
    now = timezone.now()
    rows = IpBlock.objects.filter(Q(blocked_until__isnull=True) | Q(blocked_until__gt=now)).order_by("-created_at")
    return [
        {
            "id": row.id,
            "ip_address": row.ip_address,
            "reason": row.reason,
            "is_auto": row.is_auto,
            "blocked_until": row.blocked_until.isoformat() if row.blocked_until else None,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows.order_by("-created_at")
    ]