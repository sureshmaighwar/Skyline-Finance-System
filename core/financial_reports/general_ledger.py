"""General ledger report: register entries and journal lines in a date range."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.ledger_rows import (
    apply_ledger_sort,
    collect_ledger_rows,
    strip_ledger_sort_keys,
)
from core.financial_reports.number_format import apply_number_format_to_rows, apply_number_format_to_totals
from core.financial_reports.account_scope import account_scope_meta
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns, validate_sort
from core.models import BankAccount

TWO = Decimal("0.01")
EXPORT_ALL_LIMIT = 500_000


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_general_ledger(params: BaseReportParams) -> dict[str, Any]:
    """Paginated general ledger for the requested period."""
    sort_by, sort_dir = validate_sort("general_ledger", params.sort_by, params.sort_dir)
    all_rows = apply_ledger_sort(collect_ledger_rows(params), sort_by, sort_dir)
    strip_ledger_sort_keys(all_rows)

    total_count = len(all_rows)
    page = max(params.page, 1)
    limit = EXPORT_ALL_LIMIT if params.export_all else min(max(params.limit, 1), 100)
    start = (page - 1) * limit
    page_rows = all_rows[start : start + limit]
    total_pages = max((total_count + limit - 1) // limit, 1) if limit else 1

    # ``sum`` defaults to the integer 0 for an empty iterable. Keep these
    # totals as Decimal so an empty reporting period can still be quantized.
    total_debit = sum((Decimal(row["debit"]) for row in all_rows), Decimal("0"))
    total_credit = sum((Decimal(row["credit"]) for row in all_rows), Decimal("0"))

    columns = resolve_columns("general_ledger", params.columns)
    page_rows = apply_number_format_to_rows(page_rows, columns, params.number_format)

    company_name = getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours")
    account_label = None
    if params.account_id:
        account = BankAccount.objects.filter(pk=params.account_id).only("code", "name").first()
        if account:
            account_label = f"{account.code} {account.name}"

    meta: dict[str, Any] = {
        "company_name": company_name,
        **account_scope_meta(params),
        "title": REPORT_TITLES["general_ledger"],
        "report_id": "general_ledger",
        "from_date": params.from_date.isoformat(),
        "to_date": params.to_date.isoformat(),
        "render_mode": "table",
    }
    if account_label:
        meta["account"] = account_label

    totals_raw = {
        "total_debit": str(_quantize(total_debit)),
        "total_credit": str(_quantize(total_credit)),
    }
    totals = apply_number_format_to_totals(totals_raw, params.number_format)

    return {
        "meta": meta,
        "columns": columns,
        "rows": page_rows,
        "count": total_count,
        "page": page,
        "total_pages": total_pages,
        "totals": totals,
    }
