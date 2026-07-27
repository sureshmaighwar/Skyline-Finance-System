"""Expenses by supplier summary report."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings
from django.db.models import Count, Sum

from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_bill_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import Bill

TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "supplier", "label": "Supplier", "default_visible": True, "align": "left"},
    {"id": "bill_count", "label": "Bills", "default_visible": True, "align": "right"},
    {"id": "total_expenses", "label": "Total Expenses", "default_visible": True, "align": "right"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_expenses_by_supplier_summary(params: BaseReportParams) -> dict[str, Any]:
    """Aggregate bill totals by supplier over the selected period."""
    qs = Bill.objects.filter(bill_date__gte=params.from_date, bill_date__lte=params.to_date)
    if account_scope_codes(params):
        qs = qs.filter(id__in=scoped_bill_ids(params))
    grouped = (
        qs.values("supplier__display_name")
        .annotate(bill_count=Count("id"), total_expenses=Sum("total"), balance_due=Sum("balance_due"))
        .order_by("supplier__display_name")
    )

    total_expenses = Decimal("0")
    total_balance_due = Decimal("0")
    rows: list[dict[str, Any]] = []
    for row in grouped:
        expenses = _quantize(Decimal(str(row["total_expenses"] or "0")))
        due = _quantize(Decimal(str(row["balance_due"] or "0")))
        total_expenses += expenses
        total_balance_due += due
        rows.append(
            {
                "supplier": row["supplier__display_name"] or "Unknown supplier",
                "bill_count": int(row["bill_count"] or 0),
                "total_expenses": str(expenses),
                "balance_due": str(due),
            }
        )

    columns = resolve_columns("expenses_by_supplier_summary", params.columns) or DEFAULT_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            **account_scope_meta(params),
            "title": "Expenses by Supplier Summary",
            "report_id": "expenses_by_supplier_summary",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {
            "total_expenses": str(_quantize(total_expenses)),
            "total_balance_due": str(_quantize(total_balance_due)),
        },
    }
