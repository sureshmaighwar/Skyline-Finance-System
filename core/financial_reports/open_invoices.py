"""Open invoices report built on invoice_services.list_open_invoices."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_invoice_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.invoice_services import list_open_invoices
from core.models import Invoice

TWO = Decimal("0.01")
EXPORT_ALL_LIMIT = 500_000
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "invoice_no", "label": "Invoice No", "default_visible": True, "align": "left"},
    {"id": "customer", "label": "Customer", "default_visible": True, "align": "left"},
    {"id": "invoice_date", "label": "Invoice Date", "default_visible": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
    {"id": "status", "label": "Status", "default_visible": True, "align": "left"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _collect_pages(params: BaseReportParams, filters: dict[str, Any]) -> tuple[list[dict[str, Any]], int, int, int]:
    page = max(params.page, 1)
    limit = EXPORT_ALL_LIMIT if params.export_all else min(max(params.limit, 1), 100)
    first = list_open_invoices(filters=filters, page=page, limit=limit)
    rows = list(first.get("results") or [])
    total_count = int(first.get("count") or len(rows))
    total_pages = int(first.get("total_pages") or 1)
    if not params.export_all:
        return rows, total_count, page, total_pages
    for next_page in range(page + 1, total_pages + 1):
        chunk = list_open_invoices(filters=filters, page=next_page, limit=limit)
        rows.extend(chunk.get("results") or [])
    return rows, len(rows), 1, 1


def run_open_invoices(params: BaseReportParams) -> dict[str, Any]:
    """Return open invoice rows with balance due and due-date status."""
    filters = dict(params.filters)
    filters.setdefault("date_from", params.from_date)
    filters.setdefault("date_to", params.to_date)
    if account_scope_codes(params):
        filters["ids"] = scoped_invoice_ids(params)
    service_rows, total_count, page, total_pages = _collect_pages(params, filters)

    invoice_ids = [int(row["id"]) for row in service_rows if row.get("id")]
    invoice_map = {
        inv.id: inv
        for inv in Invoice.objects.filter(id__in=invoice_ids).only(
            "id",
            "invoice_date",
            "customer_unit_label",
            "customer_email",
        )
    }

    rows: list[dict[str, Any]] = []
    total_balance = Decimal("0")
    for row in service_rows:
        invoice = invoice_map.get(int(row["id"]))
        balance_due = _quantize(Decimal(str(row.get("open_balance") or "0")))
        total_balance += balance_due
        rows.append(
            {
                "invoice_no": row.get("invoice_no") or f"INV-{row.get('id')}",
                "customer": (
                    (invoice.customer_unit_label if invoice else "")
                    or (invoice.customer_email if invoice else "")
                    or "Unknown"
                ),
                "invoice_date": invoice.invoice_date.isoformat() if invoice and invoice.invoice_date else None,
                "due_date": row.get("due_date"),
                "balance_due": str(balance_due),
                "status": row.get("status") or "open",
            }
        )

    columns = resolve_columns("open_invoices", params.columns) or DEFAULT_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            **account_scope_meta(params),
            "title": "Open Invoices",
            "report_id": "open_invoices",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": total_count,
        "page": page,
        "total_pages": total_pages,
        "totals": {"total_balance_due": str(_quantize(total_balance))},
    }
