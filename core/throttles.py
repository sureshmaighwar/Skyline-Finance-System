"""Scoped API throttles (see REST_FRAMEWORK DEFAULT_THROTTLE_RATES)."""

from rest_framework.throttling import UserRateThrottle


class FinancialWritesThrottle(UserRateThrottle):
    scope = "financial_writes"
