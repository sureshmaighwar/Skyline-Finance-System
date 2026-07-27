"""Transaction list filtered by supplier."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import (
    account_scope_codes,
    account_scope_meta,
    scoped_bill_ids,
    scoped_expense_ids,
    scoped_register_source_ids,
)
from core.financial_reports.ledger_rows import apply_ledger_sort, strip_ledger_sort_keys
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import Bill, BillPayment, Expense

TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "supplier", "label": "Supplier", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "source", "label": "Type", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "reference", "label": "Num", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Memo/Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _supplier_filter(params: BaseReportParams) -> tuple[int | None, str]:
    supplier_id = params.filters.get("supplier_id")
    if supplier_id not in (None, ""):
        return int(supplier_id), ""
    search = (params.filters.get("search") or "").strip()
    return None, search


def _collect_supplier_rows(params: BaseReportParams) -> list[dict[str, Any]]:
    supplier_id, search = _supplier_filter(params)
    rows: list[dict[str, Any]] = []
    has_scope = bool(account_scope_codes(params))

    bill_qs = Bill.objects.filter(
        bill_date__gte=params.from_date,
        bill_date__lte=params.to_date,
    ).select_related("supplier")
    if has_scope:
        bill_qs = bill_qs.filter(id__in=scoped_bill_ids(params))
    if supplier_id:
        bill_qs = bill_qs.filter(supplier_id=supplier_id)
    elif search:
        bill_qs = bill_qs.filter(supplier__display_name__icontains=search)

    for bill in bill_qs.order_by("bill_date", "id"):
        total = _quantize(Decimal(str(bill.total or "0")))
        rows.append(
            {
                "entry_date": bill.bill_date.isoformat(),
                "supplier": bill.supplier.display_name if bill.supplier_id else "",
                "source": "bill",
                "reference": bill.bill_no or str(bill.id),
                "account_code": "AP",
                "account_name": "Accounts Payable",
                "description": bill.memo or "Bill",
                "debit": str(total),
                "credit": str(Decimal("0")),
                "balance": "",
                "_sort_date": bill.bill_date,
                "_sort_id": bill.id,
                "_sort_source": 0,
            }
        )

    payment_qs = BillPayment.objects.filter(
        payment_date__gte=params.from_date,
        payment_date__lte=params.to_date,
    ).prefetch_related("lines__bill__supplier")
    if has_scope:
        payment_qs = payment_qs.filter(id__in=scoped_register_source_ids(params, source_type="bill_payment"))
    if supplier_id:
        payment_qs = payment_qs.filter(lines__bill__supplier_id=supplier_id).distinct()
    elif search:
        payment_qs = payment_qs.filter(lines__bill__supplier__display_name__icontains=search).distinct()

    for payment in payment_qs.order_by("payment_date", "id"):
        total = _quantize(Decimal(str(payment.total_amount or "0")))
        supplier_name = ""
        first_line = payment.lines.select_related("bill__supplier").first()
        if first_line and first_line.bill_id:
            supplier_name = first_line.bill.supplier.display_name if first_line.bill.supplier_id else ""
        rows.append(
            {
                "entry_date": payment.payment_date.isoformat(),
                "supplier": supplier_name,
                "source": "bill_payment",
                "reference": str(payment.id),
                "account_code": "AP",
                "account_name": "Accounts Payable",
                "description": payment.memo or "Bill payment",
                "debit": str(Decimal("0")),
                "credit": str(total),
                "balance": "",
                "_sort_date": payment.payment_date,
                "_sort_id": payment.id,
                "_sort_source": 1,
            }
        )

    expense_qs = Expense.objects.filter(
        payment_date__gte=params.from_date,
        payment_date__lte=params.to_date,
        supplier_id__isnull=False,
    ).select_related("supplier", "payment_account")
    if has_scope:
        expense_qs = expense_qs.filter(id__in=scoped_expense_ids(params))
    if supplier_id:
        expense_qs = expense_qs.filter(supplier_id=supplier_id)
    elif search:
        expense_qs = expense_qs.filter(supplier__display_name__icontains=search)

    for expense in expense_qs.order_by("payment_date", "id"):
        total = _quantize(Decimal(str(expense.total or "0")))
        rows.append(
            {
                "entry_date": expense.payment_date.isoformat(),
                "supplier": expense.supplier.display_name if expense.supplier_id else "",
                "source": "expense",
                "reference": str(expense.ref_no or expense.id),
                "account_code": expense.payment_account.code if expense.payment_account_id else "",
                "account_name": expense.payment_account.name if expense.payment_account_id else "",
                "description": expense.memo or "Expense",
                "debit": str(Decimal("0")),
                "credit": str(total),
                "balance": "",
                "_sort_date": expense.payment_date,
                "_sort_id": expense.id,
                "_sort_source": 2,
            }
        )

    return rows


def run_transaction_list_by_supplier(params: BaseReportParams) -> dict[str, Any]:
    """List supplier bills, payments, and expenses."""
    rows = _collect_supplier_rows(params)
    rows = apply_ledger_sort(rows, params.sort_by, params.sort_dir)

    total_debit = _quantize(sum((Decimal(row["debit"] or "0") for row in rows), Decimal("0")))
    total_credit = _quantize(sum((Decimal(row["credit"] or "0") for row in rows), Decimal("0")))

    if not params.export_all:
        start = (params.page - 1) * params.limit
        end = start + params.limit
        page_rows = rows[start:end]
    else:
        page_rows = rows

    strip_ledger_sort_keys(page_rows)
    columns = resolve_columns("transaction_list_by_supplier", params.columns) or DEFAULT_COLUMNS
    page_rows = apply_number_format_to_rows(page_rows, columns, params.number_format)
    total_pages = max((len(rows) + params.limit - 1) // params.limit, 1)

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["transaction_list_by_supplier"],
            "report_id": "transaction_list_by_supplier",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": page_rows,
        "count": len(rows),
        "page": params.page,
        "total_pages": total_pages,
        "totals": {"total_debit": str(total_debit), "total_credit": str(total_credit)},
    }
