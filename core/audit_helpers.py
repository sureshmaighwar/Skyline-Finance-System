"""Helpers for security audit logging on financial API paths."""

from __future__ import annotations

from django.http import HttpRequest

from core.audit import write_audit
from core.models import SecurityAuditLog, User

FINANCIAL_API_PREFIXES: tuple[str, ...] = (
    "/api/invoices/",
    "/api/receive-payments/",
    "/api/expenses/",
    "/api/transactions/",
    "/api/bank-accounts/",
    "/api/journal-entries/",
    "/api/bills/",
    "/api/pay-bills/",
    "/api/transfers/",
    "/api/reports/",
    "/api/suppliers/",
)


def is_financial_api_path(path: str) -> bool:
    return any(path.startswith(prefix) for prefix in FINANCIAL_API_PREFIXES)


def audit_financial_permission_denied(request: HttpRequest) -> None:
    """Log 403 on sensitive financial routes (forensics, not prevention)."""
    if not is_financial_api_path(request.path):
        return
    user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
    try:
        write_audit(
            action=SecurityAuditLog.ACTION_PERMISSION_DENIED,
            request=request,
            user=user if isinstance(user, User) else None,
            resource_type="api",
            resource_id=request.path[:64],
            success=False,
            detail=f"403 {request.method} {request.path}",
        )
    except Exception:
        # Audit must never mask the original 403 response.
        return


def audit_financial_export(request: HttpRequest, export_type: str) -> None:
    """Log CSV/PDF export downloads."""
    user = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
    write_audit(
        action=SecurityAuditLog.ACTION_FINANCIAL,
        request=request,
        user=user if isinstance(user, User) else None,
        resource_type="export",
        resource_id=export_type[:64],
        success=True,
        detail=f"export downloaded: {export_type}",
    )


def audit_ip_block_denied(request: HttpRequest, ip: str) -> None:
    write_audit(
        action="security.ip_block_denied",
        request=request,
        actor_label=ip[:254],
        resource_type="ip_block",
        resource_id=ip[:64],
        success=False,
        detail=f"blocked request to {request.path}",
    )
