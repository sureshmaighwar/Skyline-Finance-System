"""Vendor balances report using open AP balances."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.accounting_docs_services import calc_supplier_open_balance
from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_bill_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns, validate_sort
from core.models import Bill, Supplier

TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_vendor_balances(params: BaseReportParams) -> dict[str, Any]:
    """List active suppliers with computed open balance."""
    search = (params.filters.get("search") or "").strip().lower()
    sort_by, sort_dir = validate_sort("vendor_balances", params.sort_by, params.sort_dir)
    qs = Supplier.objects.filter(is_active=True).select_related("currency").order_by("display_name")
    has_scope = bool(account_scope_codes(params))
    scoped_bills = scoped_bill_ids(params) if has_scope else set()
    if has_scope:
        qs = qs.filter(bills__id__in=scoped_bills).distinct() if scoped_bills else qs.none()

    rows: list[dict[str, Any]] = []
    total_balance = Decimal("0")

    for supplier in qs:
        if search and search not in supplier.display_name.lower():
            continue
        if has_scope:
            balance = _quantize(
                sum(
                    (
                        Decimal(str(value or "0"))
                        for value in Bill.objects.filter(
                            id__in=scoped_bills,
                            supplier_id=supplier.id,
                            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                            balance_due__gt=0,
                        ).values_list("balance_due", flat=True)
                    ),
                    Decimal("0"),
                )
            )
        else:
            balance = calc_supplier_open_balance(supplier.id)
        if balance == Decimal("0") and params.filters.get("hide_zero_balances"):
            continue
        total_balance = _quantize(total_balance + balance)
        rows.append(
            {
                "supplier_name": supplier.display_name,
                "currency_code": supplier.currency.code if supplier.currency_id else "EGP",
                "open_balance": str(balance),
            }
        )

    if sort_by:
        reverse = sort_dir == "desc"

        def sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
            if sort_by == "open_balance":
                return (Decimal(row.get("open_balance") or "0"), row.get("supplier_name", ""))
            return (str(row.get(sort_by, "")).lower(), row.get("supplier_name", ""))

        rows.sort(key=sort_key, reverse=reverse)

    columns = resolve_columns("vendor_balances", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    company_name = getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours")
    return {
        "meta": {
            "company_name": company_name,
            **account_scope_meta(params),
            "title": REPORT_TITLES["vendor_balances"],
            "report_id": "vendor_balances",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "totals": {"total_open_balance": str(total_balance)},
    }
