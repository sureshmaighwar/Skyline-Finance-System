"""Attach JWT access/refresh cookies and clear them (httpOnly, Secure in production)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpResponse
from rest_framework.response import Response


def _secure() -> bool:
    return not getattr(settings, "DEBUG", True)


def _samesite() -> str:
    return getattr(settings, "JWT_COOKIE_SAMESITE", "Lax") or "Lax"


def attach_jwt_cookies(response: HttpResponse | Response, access: str, refresh: str | None = None) -> None:
    access_name = getattr(settings, "JWT_ACCESS_COOKIE_NAME", "skyline_access")
    refresh_name = getattr(settings, "JWT_REFRESH_COOKIE_NAME", "skyline_refresh")
    access_max = int(settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds())
    path = getattr(settings, "JWT_COOKIE_PATH", "/")
    ss = _samesite()
    response.set_cookie(
        access_name,
        access,
        max_age=access_max,
        httponly=True,
        secure=_secure(),
        samesite=ss,
        path=path,
    )
    if refresh:
        refresh_max = int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds())
        response.set_cookie(
            refresh_name,
            refresh,
            max_age=refresh_max,
            httponly=True,
            secure=_secure(),
            samesite=ss,
            path=path,
        )


def clear_jwt_cookies(response: HttpResponse | Response) -> None:
    access_name = getattr(settings, "JWT_ACCESS_COOKIE_NAME", "skyline_access")
    refresh_name = getattr(settings, "JWT_REFRESH_COOKIE_NAME", "skyline_refresh")
    path = getattr(settings, "JWT_COOKIE_PATH", "/")
    ss = _samesite()
    response.delete_cookie(access_name, path=path, samesite=ss)
    response.delete_cookie(refresh_name, path=path, samesite=ss)
