"""Password authentication against legacy `users.password_hash`."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.hashers import check_password
from django.db.models import Q

from core.models import User
from core.user_identity import normalize_user_mobile


class CustomUserBackend(BaseBackend):
    """Authenticate using mobile number, email, or username and password."""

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
        mobile_ident = normalize_user_mobile(ident)
        users = (
            User.objects.select_related("profile", "user_type")
            .filter(Q(mobile=mobile_ident) | Q(mobile__iexact=ident) | Q(email__iexact=ident) | Q(username__iexact=ident))
            .filter(is_active=True)
            .order_by("id")
        )
        for user in users:
            hashed = user.password
            if not hashed:
                continue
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
