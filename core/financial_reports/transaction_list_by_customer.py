"""Transaction list filtered by customer."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.ledger_rows import apply_ledger_sort, strip_ledger_sort_keys
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import Customer, ExpenseLine, Invoice, JournalEntryLine

TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "customer", "label": "Customer", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "source", "label": "Type", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "reference", "label": "Num", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Memo/Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _customer_filter(params: BaseReportParams) -> tuple[int | None, str]:
    customer_id = params.filters.get("customer_id")
    if customer_id not in (None, ""):
        return int(customer_id), ""
    search = (params.filters.get("search") or "").strip()
    return None, search


def _resolve_customer_label(customer_id: int | None, fallback: str = "") -> str:
    if not customer_id:
        return fallback or "Unknown customer"
    row = Customer.objects.filter(pk=customer_id).values_list("display_name", flat=True).first()
    return row or fallback or f"Customer {customer_id}"


def _collect_customer_rows(params: BaseReportParams) -> list[dict[str, Any]]:
    customer_id, search = _customer_filter(params)
    rows: list[dict[str, Any]] = []

    invoice_qs = Invoice.objects.filter(
        invoice_date__gte=params.from_date,
        invoice_date__lte=params.to_date,
    )
    if customer_id:
        label = _resolve_customer_label(customer_id)
        invoice_qs = invoice_qs.filter(customer_unit_label__iexact=label)
    elif search:
        invoice_qs = invoice_qs.filter(customer_unit_label__icontains=search)

    for invoice in invoice_qs.order_by("invoice_date", "id"):
        customer_label = invoice.customer_unit_label or "Unknown customer"
        total = _quantize(Decimal(str(invoice.total or "0")))
        rows.append(
            {
                "entry_date": invoice.invoice_date.isoformat(),
                "customer": customer_label,
                "source": "invoice",
                "reference": invoice.invoice_no or str(invoice.id),
                "account_code": "AR",
                "account_name": "Accounts Receivable",
                "description": invoice.memo or invoice.statement_memo or "Invoice",
                "debit": str(total),
                "credit": str(Decimal("0")),
                "balance": "",
                "_sort_date": invoice.invoice_date,
                "_sort_id": invoice.id,
                "_sort_source": 0,
            }
        )

    journal_qs = JournalEntryLine.objects.filter(
        journal_entry__journal_date__gte=params.from_date,
        journal_entry__journal_date__lte=params.to_date,
        journal_entry__voided_at__isnull=True,
        customer_id__isnull=False,
    ).select_related("journal_entry", "bank_account", "customer")
    if customer_id:
        journal_qs = journal_qs.filter(customer_id=customer_id)
    elif search:
        journal_qs = journal_qs.filter(customer__display_name__icontains=search)

    for line in journal_qs.order_by("journal_entry__journal_date", "line_no", "id"):
        je = line.journal_entry
        debit = _quantize(Decimal(str(line.debit or "0")))
        credit = _quantize(Decimal(str(line.credit or "0")))
        rows.append(
            {
                "entry_date": je.journal_date.isoformat(),
                "customer": line.customer.display_name if line.customer_id else "",
                "source": "journal",
                "reference": f"JE-{je.journal_no}",
                "account_code": line.bank_account.code if line.bank_account_id else "",
                "account_name": line.bank_account.name if line.bank_account_id else "",
                "description": line.description or je.memo or "",
                "debit": str(debit),
                "credit": str(credit),
                "balance": "",
                "_sort_date": je.journal_date,
                "_sort_id": line.id,
                "_sort_source": 1,
            }
        )

    expense_line_qs = ExpenseLine.objects.filter(
        expense__payment_date__gte=params.from_date,
        expense__payment_date__lte=params.to_date,
        customer_id__isnull=False,
    ).select_related("expense", "chart_account", "customer")
    if customer_id:
        expense_line_qs = expense_line_qs.filter(customer_id=customer_id)
    elif search:
        expense_line_qs = expense_line_qs.filter(customer__display_name__icontains=search)

    for line in expense_line_qs.order_by("expense__payment_date", "id"):
        expense = line.expense
        amount = _quantize(Decimal(str(line.amount or "0")))
        rows.append(
            {
                "entry_date": expense.payment_date.isoformat(),
                "customer": line.customer.display_name if line.customer_id else "",
                "source": "expense",
                "reference": str(expense.ref_no or expense.id),
                "account_code": line.chart_account.code if line.chart_account_id else "",
                "account_name": line.chart_account.name if line.chart_account_id else "",
                "description": line.description or expense.memo or "",
                "debit": str(amount),
                "credit": str(Decimal("0")),
                "balance": "",
                "_sort_date": expense.payment_date,
                "_sort_id": line.id,
                "_sort_source": 2,
            }
        )

    return rows


def run_transaction_list_by_customer(params: BaseReportParams) -> dict[str, Any]:
    """List customer-linked invoices, journal lines, and expense lines."""
    rows = _collect_customer_rows(params)
    rows = apply_ledger_sort(rows, params.sort_by, params.sort_dir)

    total_debit = _quantize(sum(Decimal(row["debit"] or "0") for row in rows))
    total_credit = _quantize(sum(Decimal(row["credit"] or "0") for row in rows))

    if not params.export_all:
        start = (params.page - 1) * params.limit
        end = start + params.limit
        page_rows = rows[start:end]
    else:
        page_rows = rows

    strip_ledger_sort_keys(page_rows)
    columns = resolve_columns("transaction_list_by_customer", params.columns) or DEFAULT_COLUMNS
    page_rows = apply_number_format_to_rows(page_rows, columns, params.number_format)
    total_pages = max((len(rows) + params.limit - 1) // params.limit, 1)

    return {
        "meta": {
            **letterhead_meta_dict(),
            "title": REPORT_TITLES["transaction_list_by_customer"],
            "report_id": "transaction_list_by_customer",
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
