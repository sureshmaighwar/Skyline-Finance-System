"""Login brute-force lockout using Django cache (no Redis required)."""

from __future__ import annotations

import time
from typing import Tuple

from django.core.cache import cache


def _norm_email(email: str) -> str:
    return (email or "").strip().lower()


def is_account_locked(email: str) -> Tuple[bool, str | None]:
    """Return (locked, human message)."""
    key = _norm_email(email)
    if not key:
        return False, None
    until = cache.get(f"skyline_lock_until:{key}")
    if not until:
        return False, None
    if time.time() >= float(until):
        cache.delete(f"skyline_lock_until:{key}")
        cache.delete(f"skyline_fails:{key}")
        return False, None
    remaining = int(float(until) - time.time())
    return True, f"Too many failed attempts. Try again in {max(remaining // 60, 1)} minute(s)."


def record_login_failure(email: str) -> None:
    key = _norm_email(email)
    if not key:
        return
    fails = int(cache.get(f"skyline_fails:{key}", 0)) + 1
    cache.set(f"skyline_fails:{key}", fails, 3600)
    now = time.time()
    ttl = 3600
    until: float | None = None
    if fails >= 15:
        until = now + 7 * 86400
        ttl = 7 * 86400
    elif fails >= 10:
        until = now + 3600
        ttl = 3600
    elif fails >= 5:
        until = now + 900
        ttl = 900
    if until is not None:
        cache.set(f"skyline_lock_until:{key}", until, ttl)


def clear_login_failures(email: str) -> None:
    key = _norm_email(email)
    cache.delete(f"skyline_fails:{key}")
    cache.delete(f"skyline_lock_until:{key}")
