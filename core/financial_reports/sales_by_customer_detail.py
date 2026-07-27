"""Sales by customer detail — invoice line level."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_invoice_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import InvoiceLine

TWO = Decimal("0.01")
DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "customer", "label": "Customer", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "invoice_no", "label": "Invoice No.", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "invoice_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "product_service", "label": "Product/Service", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "quantity", "label": "Qty", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "rate", "label": "Rate", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "amount", "label": "Amount", "default_visible": True, "sortable": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_sales_by_customer_detail(params: BaseReportParams) -> dict[str, Any]:
    """Invoice line detail grouped by customer."""
    qs = (
        InvoiceLine.objects.filter(
            invoice__invoice_date__gte=params.from_date,
            invoice__invoice_date__lte=params.to_date,
        )
        .select_related("invoice", "product_service")
        .order_by("invoice__customer_unit_label", "invoice__invoice_date", "id")
    )
    search = (params.filters.get("search") or "").strip()
    if account_scope_codes(params):
        qs = qs.filter(invoice_id__in=scoped_invoice_ids(params))
    if search:
        qs = qs.filter(invoice__customer_unit_label__icontains=search)

    total_amount = Decimal("0")
    rows: list[dict[str, Any]] = []
    for line in qs:
        amount = _quantize(Decimal(str(line.amount or "0")))
        total_amount += amount
        product = ""
        if line.product_service_id:
            product = line.product_service.name
        rows.append(
            {
                "customer": line.invoice.customer_unit_label or "Unknown customer",
                "invoice_no": line.invoice.invoice_no or str(line.invoice_id),
                "invoice_date": line.invoice.invoice_date.isoformat(),
                "product_service": product,
                "description": line.description or "",
                "quantity": str(line.qty or "0"),
                "rate": str(_quantize(Decimal(str(line.rate or "0")))),
                "amount": str(amount),
            }
        )

    columns = resolve_columns("sales_by_customer_detail", params.columns) or DEFAULT_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": "Sales by Customer Detail",
            "report_id": "sales_by_customer_detail",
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
