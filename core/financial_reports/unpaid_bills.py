"""Unpaid bills report for AP balances still open or partial."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_bill_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import Bill

TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "bill_no", "label": "Bill No", "default_visible": True, "align": "left"},
    {"id": "supplier", "label": "Supplier", "default_visible": True, "align": "left"},
    {"id": "bill_date", "label": "Bill Date", "default_visible": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
    {"id": "status", "label": "Status", "default_visible": True, "align": "left"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_unpaid_bills(params: BaseReportParams) -> dict[str, Any]:
    """List unpaid bills where balance remains and bill status is open/partial."""
    qs = (
        Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
            bill_date__gte=params.from_date,
            bill_date__lte=params.to_date,
        )
        .select_related("supplier", "currency")
        .order_by("due_date", "bill_date", "id")
    )
    if account_scope_codes(params):
        qs = qs.filter(id__in=scoped_bill_ids(params))
    rows: list[dict[str, Any]] = []
    total_balance_due = Decimal("0")
    for bill in qs:
        balance_due = _quantize(Decimal(str(bill.balance_due or "0")))
        total_balance_due += balance_due
        rows.append(
            {
                "bill_no": bill.bill_no or f"BILL-{bill.id}",
                "supplier": bill.supplier.display_name if bill.supplier_id else "Unknown",
                "bill_date": bill.bill_date.isoformat() if bill.bill_date else None,
                "due_date": bill.due_date.isoformat() if bill.due_date else None,
                "balance_due": str(balance_due),
                "status": bill.status,
            }
        )

    columns = resolve_columns("unpaid_bills", params.columns) or DEFAULT_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            **account_scope_meta(params),
            "title": "Unpaid Bills",
            "report_id": "unpaid_bills",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {"total_balance_due": str(_quantize(total_balance_due))},
    }
