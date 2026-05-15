"""Role-based DRF permission classes."""

from __future__ import annotations

from typing import Any

from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from core.models import User


def _role(user: User) -> str:
    return user.effective_role


class IsReceptionistOrAbove(BasePermission):
    """Receptionist, accounting_team, accounting_head, or admin."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        return _role(user) in (
            "receptionist",
            "accounting_team",
            "accounting_head",
            "admin",
        )


class IsAccountingTeamOrAbove(BasePermission):
    """accounting_team, accounting_head, or admin."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        return _role(user) in ("accounting_team", "accounting_head", "admin")


class IsAccountingHeadOrAbove(BasePermission):
    """accounting_head or admin."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        return _role(user) in ("accounting_head", "admin")


class IsAdmin(BasePermission):
    """admin only."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        return _role(user) == "admin"


class IsCEO(BasePermission):
    """CEO only (users_profile.role == ceo)."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        return _role(user) == "ceo"


class IsCEOOrAdmin(BasePermission):
    """CEO or admin."""

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        if not user.is_authenticated:
            return False
        return _role(user) in ("ceo", "admin")
