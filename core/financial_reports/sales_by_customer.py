"""Sales by customer summary report."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings
from django.db.models import Count, Sum

from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_invoice_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import Invoice

TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "customer", "label": "Customer", "default_visible": True, "align": "left"},
    {"id": "invoice_count", "label": "Invoices", "default_visible": True, "align": "right"},
    {"id": "total_sales", "label": "Total Sales", "default_visible": True, "align": "right"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_sales_by_customer_summary(params: BaseReportParams) -> dict[str, Any]:
    """Aggregate invoice totals by customer label over the selected period."""
    qs = Invoice.objects.filter(invoice_date__gte=params.from_date, invoice_date__lte=params.to_date)
    if account_scope_codes(params):
        qs = qs.filter(id__in=scoped_invoice_ids(params))
    grouped = (
        qs.values("customer_unit_label")
        .annotate(invoice_count=Count("id"), total_sales=Sum("total"), balance_due=Sum("balance_due"))
        .order_by("customer_unit_label")
    )

    total_sales = Decimal("0")
    total_balance_due = Decimal("0")
    rows: list[dict[str, Any]] = []
    for row in grouped:
        sales = _quantize(Decimal(str(row["total_sales"] or "0")))
        due = _quantize(Decimal(str(row["balance_due"] or "0")))
        total_sales += sales
        total_balance_due += due
        rows.append(
            {
                "customer": row["customer_unit_label"] or "Unknown customer",
                "invoice_count": int(row["invoice_count"] or 0),
                "total_sales": str(sales),
                "balance_due": str(due),
            }
        )

    columns = resolve_columns("sales_by_customer_summary", params.columns) or DEFAULT_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            **account_scope_meta(params),
            "title": "Sales by Customer Summary",
            "report_id": "sales_by_customer_summary",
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
            "total_sales": str(_quantize(total_sales)),
            "total_balance_due": str(_quantize(total_balance_due)),
        },
    }
