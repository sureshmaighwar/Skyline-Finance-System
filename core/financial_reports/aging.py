"""AR/AP aging summary and detail reports."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_bill_ids, scoped_invoice_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import Bill, Invoice

TWO = Decimal("0.01")
AR_BUCKET_KEYS = ("current", "days_1_30", "days_31_60", "days_61_90", "days_91_plus")
SUMMARY_COLUMNS: list[dict[str, Any]] = [
    {"id": "party", "label": "Party", "default_visible": True, "align": "left"},
    {"id": "current", "label": "Current", "default_visible": True, "align": "right"},
    {"id": "days_1_30", "label": "1-30", "default_visible": True, "align": "right"},
    {"id": "days_31_60", "label": "31-60", "default_visible": True, "align": "right"},
    {"id": "days_61_90", "label": "61-90", "default_visible": True, "align": "right"},
    {"id": "days_91_plus", "label": "91+", "default_visible": True, "align": "right"},
    {"id": "total", "label": "Total", "default_visible": True, "align": "right"},
]
AR_DETAIL_COLUMNS: list[dict[str, Any]] = SUMMARY_COLUMNS[:1] + [
    {"id": "invoice_no", "label": "Invoice No", "default_visible": True, "align": "left"},
    {"id": "invoice_date", "label": "Invoice Date", "default_visible": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "align": "left"},
    {"id": "days_past_due", "label": "Days Past Due", "default_visible": True, "align": "right"},
    {"id": "bucket", "label": "Bucket", "default_visible": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
]
AP_DETAIL_COLUMNS: list[dict[str, Any]] = SUMMARY_COLUMNS[:1] + [
    {"id": "bill_no", "label": "Bill No", "default_visible": True, "align": "left"},
    {"id": "bill_date", "label": "Bill Date", "default_visible": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "align": "left"},
    {"id": "days_past_due", "label": "Days Past Due", "default_visible": True, "align": "right"},
    {"id": "bucket", "label": "Bucket", "default_visible": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
]


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _bucket(days_past_due: int) -> str:
    if days_past_due <= 0:
        return "current"
    if days_past_due <= 30:
        return "days_1_30"
    if days_past_due <= 60:
        return "days_31_60"
    if days_past_due <= 90:
        return "days_61_90"
    return "days_91_plus"


def _empty_bucket_row(party: str) -> dict[str, Any]:
    base = {"party": party}
    for key in AR_BUCKET_KEYS:
        base[key] = str(Decimal("0"))
    base["total"] = str(Decimal("0"))
    return base


def _meta(params: BaseReportParams, title: str, report_id: str) -> dict[str, Any]:
    return {
        "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
        "title": title,
        "report_id": report_id,
        "from_date": params.from_date.isoformat(),
        "to_date": params.to_date.isoformat(),
        "render_mode": "table",
        **account_scope_meta(params),
    }


def run_ar_aging_summary(params: BaseReportParams) -> dict[str, Any]:
    rows_by_party: dict[str, dict[str, Any]] = {}
    qs = Invoice.objects.filter(status__in=[Invoice.STATUS_OPEN, Invoice.STATUS_PARTIAL], balance_due__gt=0)
    if account_scope_codes(params):
        qs = qs.filter(id__in=scoped_invoice_ids(params))
    for inv in qs.select_related("customer_room"):
        party = inv.customer_unit_label or inv.customer_email or "Unknown customer"
        days = (params.to_date - inv.due_date).days if inv.due_date else 0
        bucket = _bucket(days)
        amount = _quantize(Decimal(str(inv.balance_due or "0")))
        row = rows_by_party.setdefault(party, _empty_bucket_row(party))
        row[bucket] = str(_quantize(Decimal(row[bucket]) + amount))
        row["total"] = str(_quantize(Decimal(row["total"]) + amount))
    rows = sorted(rows_by_party.values(), key=lambda row: str(row["party"]).lower())
    columns = resolve_columns("ar_aging_summary", params.columns) or SUMMARY_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {"meta": _meta(params, "AR Aging Summary", "ar_aging_summary"), "columns": columns, "rows": rows, "totals": {}}


def run_ar_aging_detail(params: BaseReportParams) -> dict[str, Any]:
    qs = Invoice.objects.filter(status__in=[Invoice.STATUS_OPEN, Invoice.STATUS_PARTIAL], balance_due__gt=0).order_by("due_date", "invoice_date", "id")
    if account_scope_codes(params):
        qs = qs.filter(id__in=scoped_invoice_ids(params))
    rows = []
    for inv in qs:
        days = (params.to_date - inv.due_date).days if inv.due_date else 0
        rows.append(
            {
                "party": inv.customer_unit_label or inv.customer_email or "Unknown customer",
                "invoice_no": inv.invoice_no or f"INV-{inv.id}",
                "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date else None,
                "due_date": inv.due_date.isoformat() if inv.due_date else None,
                "days_past_due": max(days, 0),
                "bucket": _bucket(days),
                "balance_due": str(_quantize(Decimal(str(inv.balance_due or "0")))),
            }
        )
    columns = resolve_columns("ar_aging_detail", params.columns) or AR_DETAIL_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {"meta": _meta(params, "AR Aging Detail", "ar_aging_detail"), "columns": columns, "rows": rows, "totals": {}}


def run_ap_aging_summary(params: BaseReportParams) -> dict[str, Any]:
    rows_by_party: dict[str, dict[str, Any]] = {}
    qs = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL], balance_due__gt=0)
    if account_scope_codes(params):
        qs = qs.filter(id__in=scoped_bill_ids(params))
    for bill in qs.select_related("supplier"):
        party = bill.supplier.display_name if bill.supplier_id else "Unknown supplier"
        days = (params.to_date - bill.due_date).days if bill.due_date else 0
        bucket = _bucket(days)
        amount = _quantize(Decimal(str(bill.balance_due or "0")))
        row = rows_by_party.setdefault(party, _empty_bucket_row(party))
        row[bucket] = str(_quantize(Decimal(row[bucket]) + amount))
        row["total"] = str(_quantize(Decimal(row["total"]) + amount))
    rows = sorted(rows_by_party.values(), key=lambda row: str(row["party"]).lower())
    columns = resolve_columns("ap_aging_summary", params.columns) or SUMMARY_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {"meta": _meta(params, "AP Aging Summary", "ap_aging_summary"), "columns": columns, "rows": rows, "totals": {}}


def run_ap_aging_detail(params: BaseReportParams) -> dict[str, Any]:
    qs = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL], balance_due__gt=0).select_related("supplier").order_by("due_date", "bill_date", "id")
    if account_scope_codes(params):
        qs = qs.filter(id__in=scoped_bill_ids(params))
    rows = []
    for bill in qs:
        days = (params.to_date - bill.due_date).days if bill.due_date else 0
        rows.append(
            {
                "party": bill.supplier.display_name if bill.supplier_id else "Unknown supplier",
                "bill_no": bill.bill_no or f"BILL-{bill.id}",
                "bill_date": bill.bill_date.isoformat() if bill.bill_date else None,
                "due_date": bill.due_date.isoformat() if bill.due_date else None,
                "days_past_due": max(days, 0),
                "bucket": _bucket(days),
                "balance_due": str(_quantize(Decimal(str(bill.balance_due or "0")))),
            }
        )
    columns = resolve_columns("ap_aging_detail", params.columns) or AP_DETAIL_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {"meta": _meta(params, "AP Aging Detail", "ap_aging_detail"), "columns": columns, "rows": rows, "totals": {}}
