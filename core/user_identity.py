"""Helpers for user identity fields.

The legacy ``users`` table used email as the required unique identifier. Finance
users are now keyed by mobile number, while email is optional and only used when
present.
"""

from __future__ import annotations

import re


def normalize_user_mobile(value: str | None) -> str:
    """Normalize a login/user mobile value for storage and comparison."""
    raw = (value or "").strip()
    return re.sub(r"[\s().-]+", "", raw)[:20]


def normalize_user_email(value: str | None) -> str | None:
    raw = (value or "").strip().lower()
    return raw[:255] or None


def user_display_identifier(user) -> str:
    email = (getattr(user, "email", None) or "").strip()
    mobile = (getattr(user, "mobile", None) or "").strip()
    username = (getattr(user, "username", None) or "").strip()
    return email or mobile or username or f"User #{getattr(user, 'id', '')}".strip()
