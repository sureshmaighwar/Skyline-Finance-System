"""JWT authentication from Authorization header or httpOnly access cookie."""

from __future__ import annotations

from typing import Any, Optional, Tuple

from django.conf import settings
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication


class JWTCookieAuthentication(JWTAuthentication):
    """Prefer Bearer header; fall back to signed access token in HTTP-only cookie."""

    def authenticate(self, request: Request) -> Optional[Tuple[Any, Any]]:
        header = self.get_header(request)
        raw_token = None
        if header is not None:
            raw_token = self.get_raw_token(header)
        if raw_token is None:
            cookie_name = getattr(settings, "JWT_ACCESS_COOKIE_NAME", "skyline_access")
            raw_cookie = request.COOKIES.get(cookie_name)
            if raw_cookie:
                raw_token = raw_cookie.encode("utf-8") if isinstance(raw_cookie, str) else raw_cookie
        if raw_token is None:
            return None
        validated_token = self.get_validated_token(raw_token)
        return self.get_user(validated_token), validated_token
