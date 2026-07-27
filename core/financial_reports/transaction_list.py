"""Transaction list by date report based on merged ledger rows."""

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

EXPORT_ALL_LIMIT = 500_000
TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "align": "left"},
    {"id": "source", "label": "Source", "default_visible": True, "align": "left"},
    {"id": "reference", "label": "Reference", "default_visible": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_transaction_list_by_date(params: BaseReportParams) -> dict[str, Any]:
    """Paginated ledger activity report for transaction list by date."""
    sort_by, sort_dir = validate_sort("transaction_list_by_date", params.sort_by, params.sort_dir)
    all_rows = apply_ledger_sort(collect_ledger_rows(params), sort_by, sort_dir)
    strip_ledger_sort_keys(all_rows)

    total_count = len(all_rows)
    page = max(params.page, 1)
    limit = EXPORT_ALL_LIMIT if params.export_all else min(max(params.limit, 1), 100)
    start = (page - 1) * limit
    page_rows = all_rows[start : start + limit]
    total_pages = max((total_count + limit - 1) // limit, 1) if limit else 1

    total_debit = sum(Decimal(row["debit"]) for row in all_rows)
    total_credit = sum(Decimal(row["credit"]) for row in all_rows)

    columns = resolve_columns("transaction_list_by_date", params.columns) or DEFAULT_COLUMNS
    page_rows = apply_number_format_to_rows(page_rows, columns, params.number_format)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            **account_scope_meta(params),
            "title": "Transaction List by Date",
            "report_id": "transaction_list_by_date",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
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
