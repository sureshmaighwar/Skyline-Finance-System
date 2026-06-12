"""Scoped API throttles (see REST_FRAMEWORK DEFAULT_THROTTLE_RATES)."""

from __future__ import annotations

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class FinancialWritesThrottle(UserRateThrottle):
    scope = "financial_writes"


class SearchThrottle(UserRateThrottle):
    scope = "search"


class ExportThrottle(UserRateThrottle):
    scope = "exports"


class AuthRefreshThrottle(AnonRateThrottle):
    scope = "auth_refresh"


class FinancialWriteMixin:
    """Apply financial_writes throttle only on mutating HTTP methods."""

    throttle_classes = [FinancialWritesThrottle]

    def get_throttles(self):  # type: ignore[no-untyped-def]
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return []
        return super().get_throttles()


class SearchReadMixin:
    """Apply search throttle on GET list/dropdown endpoints."""

    def get_throttles(self):  # type: ignore[no-untyped-def]
        if self.request.method in ("GET", "HEAD"):
            return [SearchThrottle()]
        return super().get_throttles() if hasattr(super(), "get_throttles") else []
