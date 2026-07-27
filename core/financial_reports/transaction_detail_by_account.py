"""Transaction detail by account report (account-scoped general ledger)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.ledger_rows import (
    apply_ledger_sort,
    collect_ledger_rows,
    strip_ledger_sort_keys,
)
from core.financial_reports.account_scope import account_scope_meta
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns, validate_sort
from core.models import BankAccount

EXPORT_ALL_LIMIT = 500_000
TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "align": "left"},
    {"id": "transaction_type", "label": "Transaction Type", "default_visible": True, "align": "left"},
    {"id": "reference", "label": "Reference", "default_visible": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _selected_columns(params: BaseReportParams) -> list[str] | None:
    if not params.columns:
        return None
    return ["transaction_type" if col_id == "source" else col_id for col_id in params.columns]


def _sort_by(params: BaseReportParams) -> str | None:
    return "transaction_type" if params.sort_by == "source" else params.sort_by


def run_transaction_detail_by_account(params: BaseReportParams) -> dict[str, Any]:
    """Build account-specific transaction details; account_id is required."""
    if not params.account_id:
        raise ValueError("account_id is required for transaction_detail_by_account.")
    sort_by, sort_dir = validate_sort("transaction_detail_by_account", _sort_by(params), params.sort_dir)
    all_rows = apply_ledger_sort(collect_ledger_rows(params), sort_by, sort_dir)
    strip_ledger_sort_keys(all_rows)

    total_count = len(all_rows)
    page = max(params.page, 1)
    limit = EXPORT_ALL_LIMIT if params.export_all else min(max(params.limit, 1), 100)
    start = (page - 1) * limit
    page_rows = all_rows[start : start + limit]
    total_pages = max((total_count + limit - 1) // limit, 1) if limit else 1

    total_debit = sum((Decimal(row["debit"]) for row in all_rows), Decimal("0"))
    total_credit = sum((Decimal(row["credit"]) for row in all_rows), Decimal("0"))
    columns = resolve_columns("transaction_detail_by_account", _selected_columns(params)) or DEFAULT_COLUMNS
    page_rows = apply_number_format_to_rows(page_rows, columns, params.number_format)

    account = BankAccount.objects.filter(pk=params.account_id).only("code", "name").first()
    account_label = f"{account.code} {account.name}" if account else str(params.account_id)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            **account_scope_meta(params),
            "title": "Transaction Detail by Account",
            "report_id": "transaction_detail_by_account",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "account": account_label,
            "render_mode": "table",
        },
        "columns": columns,
        "rows": page_rows,
        "count": total_count,
        "page": page,
        "total_pages": total_pages,
        "totals": {
            "total_debit": str(_quantize(total_debit)),
            "total_credit": str(_quantize(total_credit)),
        },
    }
