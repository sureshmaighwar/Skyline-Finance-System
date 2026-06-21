"""Profit and loss report: income and expense movement for a period."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.balance_sheet import (
    _account_type_label,
    _quantize,
    _section_for_account_type,
    bulk_register_net_delta,
)
from core.financial_reports.hierarchy import HierarchyAccountLine, build_hierarchy_rows
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount

PL_SECTIONS = ("INCOME", "EXPENSE")


def _signed_period_amount(section: str, net_delta: Decimal) -> Decimal:
    """Convert register net (debit - credit) to P&L presentation amount."""
    if section == "INCOME":
        return _quantize(-net_delta)
    return _quantize(net_delta)


def run_profit_loss(params: BaseReportParams) -> dict[str, Any]:
    """Build hierarchical P&L for income/expense account types in the date range."""
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    accounts = list(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency")
        .order_by("account_type", "code")
    )
    account_ids = [account.id for account in accounts]
    deltas = bulk_register_net_delta(
        account_ids,
        from_date=params.from_date,
        to_date=params.to_date,
    )

    lines: list[HierarchyAccountLine] = []
    for account in accounts:
        section = _section_for_account_type(account.account_type)
        if section not in PL_SECTIONS:
            continue
        net_delta = deltas.get(account.id, Decimal("0"))
        amount = _signed_period_amount(section, net_delta)
        if amount == Decimal("0") and hide_zero:
            continue
        lines.append(
            HierarchyAccountLine(
                section=section,
                account_type=account.account_type,
                account_type_label=_account_type_label(account.account_type),
                account_code=account.code,
                account_name=account.name,
                account_id=account.id,
                value=amount,
            )
        )

    rows, section_totals = build_hierarchy_rows(
        lines,
        sections=PL_SECTIONS,
        value_key="amount",
        hide_zero=hide_zero,
    )

    total_income = section_totals["INCOME"]
    total_expense = section_totals["EXPENSE"]
    net_income = _quantize(total_income - total_expense)
    rows.append(
        {
            "row_type": "grand_total",
            "indent_level": 0,
            "label": "Net Income",
            "row_key": "grand:net_income",
            "amount": str(net_income),
        }
    )

    columns = resolve_columns("profit_loss", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    company_name = getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours")
    meta: dict[str, Any] = {
        "company_name": company_name,
        "title": REPORT_TITLES["profit_loss"],
        "report_id": "profit_loss",
        "from_date": params.from_date.isoformat(),
        "to_date": params.to_date.isoformat(),
        "render_mode": "hierarchy",
    }
    if total_income == Decimal("0") and total_expense == Decimal("0"):
        meta["zero_activity_note"] = (
            "No income or expense account activity in this period. "
            "Revenue on balance-sheet account types appears on the Balance Sheet, not P&L."
        )
    return {
        "meta": meta,
        "columns": columns,
        "rows": rows,
        "totals": {
            "total_income": str(total_income),
            "total_expense": str(total_expense),
            "net_income": str(net_income),
        },
    }
