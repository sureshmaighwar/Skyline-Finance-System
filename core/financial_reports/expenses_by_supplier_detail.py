"""Expenses by supplier detail — bill and expense line level."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import (
    account_scope_codes,
    account_scope_meta,
    scoped_bill_ids,
    scoped_expense_ids,
)
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import BillCategoryLine, ExpenseLine

TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "supplier", "label": "Supplier", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "doc_type", "label": "Type", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "doc_no", "label": "Num", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "doc_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "amount", "label": "Amount", "default_visible": True, "sortable": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_expenses_by_supplier_detail(params: BaseReportParams) -> dict[str, Any]:
    """Bill category lines and expense lines grouped by supplier."""
    search = (params.filters.get("search") or "").strip()
    rows: list[dict[str, Any]] = []
    total_amount = Decimal("0")
    has_scope = bool(account_scope_codes(params))

    bill_lines = (
        BillCategoryLine.objects.filter(
            bill__bill_date__gte=params.from_date,
            bill__bill_date__lte=params.to_date,
        )
        .select_related("bill__supplier", "chart_account")
        .order_by("bill__supplier__display_name", "bill__bill_date", "id")
    )
    if has_scope:
        bill_lines = bill_lines.filter(bill_id__in=scoped_bill_ids(params))
    if search:
        bill_lines = bill_lines.filter(bill__supplier__display_name__icontains=search)

    for line in bill_lines:
        amount = _quantize(Decimal(str(line.amount or "0")))
        total_amount += amount
        bill = line.bill
        rows.append(
            {
                "supplier": bill.supplier.display_name if bill.supplier_id else "",
                "doc_type": "Bill",
                "doc_no": bill.bill_no or str(bill.id),
                "doc_date": bill.bill_date.isoformat(),
                "account": line.chart_account.name if line.chart_account_id else "",
                "description": line.description or bill.memo or "",
                "amount": str(amount),
            }
        )

    expense_lines = (
        ExpenseLine.objects.filter(
            expense__payment_date__gte=params.from_date,
            expense__payment_date__lte=params.to_date,
            expense__supplier_id__isnull=False,
        )
        .select_related("expense__supplier", "chart_account")
        .order_by("expense__supplier__display_name", "expense__payment_date", "id")
    )
    if has_scope:
        expense_lines = expense_lines.filter(expense_id__in=scoped_expense_ids(params))
    if search:
        expense_lines = expense_lines.filter(expense__supplier__display_name__icontains=search)

    for line in expense_lines:
        amount = _quantize(Decimal(str(line.amount or "0")))
        total_amount += amount
        expense = line.expense
        rows.append(
            {
                "supplier": expense.supplier.display_name if expense.supplier_id else "",
                "doc_type": "Expense",
                "doc_no": str(expense.ref_no or expense.id),
                "doc_date": expense.payment_date.isoformat(),
                "account": line.chart_account.name if line.chart_account_id else "",
                "description": line.description or expense.memo or "",
                "amount": str(amount),
            }
        )

    rows.sort(key=lambda item: (item["supplier"].lower(), item["doc_date"], item["doc_no"]))

    columns = resolve_columns("expenses_by_supplier_detail", params.columns) or DEFAULT_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": "Expenses by Supplier Detail",
            "report_id": "expenses_by_supplier_detail",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {"total_amount": str(_quantize(total_amount))},
    }
