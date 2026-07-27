"""Account list report for active chart of accounts rows."""

from __future__ import annotations

from typing import Any

from django.conf import settings

from core.financial_reports.account_scope import account_scope_meta, filter_account_queryset
from core.financial_reports.balance_sheet import _account_type_label, _section_for_account_type
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import BankAccount

DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "code", "label": "Code", "default_visible": True, "align": "left"},
    {"id": "name", "label": "Name", "default_visible": True, "align": "left"},
    {"id": "section", "label": "Section", "default_visible": True, "align": "left"},
    {"id": "account_type", "label": "Account Type", "default_visible": True, "align": "left"},
    {"id": "currency", "label": "Currency", "default_visible": True, "align": "left"},
    {"id": "is_active", "label": "Active", "default_visible": True, "align": "left"},
]


def run_account_list(params: BaseReportParams) -> dict[str, Any]:
    """Return active bank accounts with key identity and classification fields."""
    accounts = filter_account_queryset(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency")
        .order_by("account_type", "code"),
        params,
    )
    rows = [
        {
            "account_id": account.id,
            "code": account.code,
            "name": account.name,
            "section": _section_for_account_type(account.account_type) or "",
            "account_type": _account_type_label(account.account_type),
            "currency": account.currency.code if account.currency_id else "EGP",
            "is_active": bool(account.is_active),
        }
        for account in accounts
    ]
    columns = resolve_columns("account_list", params.columns) or DEFAULT_COLUMNS
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            **account_scope_meta(params),
            "title": "Account List",
            "report_id": "account_list",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {},
    }
