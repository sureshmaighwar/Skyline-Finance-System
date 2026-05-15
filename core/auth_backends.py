"""Email + password authentication against legacy `users.password_hash`."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.hashers import check_password
from django.db.models import Q

from core.models import User


class CustomUserBackend(BaseBackend):
    """Authenticate using email (case-insensitive) or username and password."""

    def authenticate(
        self,
        request: Any,
        username: str | None = None,
        password: str | None = None,
        email: str | None = None,
        **kwargs: Any,
    ) -> User | None:
        identifier = email or username
        if not identifier or not password:
            return None
        ident = identifier.strip()
        user = (
            User.objects.select_related("profile", "user_type")
            .filter(Q(email__iexact=ident) | Q(username__iexact=ident))
            .order_by("id")
            .first()
        )
        if user is None:
            return None
        if not user.is_active:
            return None
        hashed = user.password
        if not hashed:
            return None
        try:
            if check_password(password, hashed):
                return user
        except Exception:
            pass
        if hashed == password:
            return user
        return None

    def get_user(self, user_id: int) -> User | None:
        try:
            return User.objects.select_related("profile", "user_type").get(pk=user_id)
        except User.DoesNotExist:
            return None


def hash_password(plain: str) -> str:
    from django.contrib.auth.hashers import make_password

    return make_password(plain)


# Backwards compatibility for imports
EmailBackend = CustomUserBackend
