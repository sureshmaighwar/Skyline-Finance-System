"""Profit and loss report: income and expense movement for a period."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.company_profile import letterhead_meta_dict
from core.financial_reports.balance_sheet import _account_type_label, _quantize, _section_for_account_type
from core.financial_reports.hierarchy import HierarchyAccountLine
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.report_balance_engine import bulk_register_deltas
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount

COGS_ACCOUNT_TYPE = "cost_of_goods_sold"
PL_INCOME_SECTION = "INCOME"
PL_COGS_SECTION = "COGS"
PL_EXPENSE_SECTION = "EXPENSE"
PL_DISPLAY_SECTIONS = (PL_INCOME_SECTION, PL_COGS_SECTION, PL_EXPENSE_SECTION)
# Backward-compatible alias for detail/comparison runners.
PL_SECTIONS = PL_DISPLAY_SECTIONS
SECTION_LABELS = {
    PL_INCOME_SECTION: "Income",
    PL_COGS_SECTION: "Cost of Sales",
    PL_EXPENSE_SECTION: "Expenses",
}


def _pl_bucket(account_type: str) -> str | None:
    section = _section_for_account_type(account_type)
    if section == PL_INCOME_SECTION:
        return PL_INCOME_SECTION
    if section == PL_EXPENSE_SECTION:
        if account_type == COGS_ACCOUNT_TYPE:
            return PL_COGS_SECTION
        return PL_EXPENSE_SECTION
    return None


def _signed_period_amount(bucket: str, net_delta: Decimal) -> Decimal:
    """Convert signed register delta to P&L presentation amount.

    In this dataset the GL import stores each account's QuickBooks-natural signed
    amount as the debit-signed register delta: revenue increases land as positive
    (debit-side) deltas, matching how QuickBooks reports income (e.g. account 41000
    register delta +14,866,839 == QB +14,870,439). So the period amount is the raw
    signed delta for every bucket; Gross Profit (income - cogs) and Net Income
    (gross - expense) then match QuickBooks sign and magnitude. Do NOT negate income
    here -- negating it produced Net Income -66.1M instead of QB's -32.1M.
    """
    return _quantize(net_delta)


def run_profit_loss(params: BaseReportParams) -> dict[str, Any]:
    """Build QuickBooks-style P&L with Income, COGS, Gross Profit, Expenses, Net Income."""
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    accounts = list(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency", "parent")
        .order_by("account_type", "code")
    )
    account_ids = [account.id for account in accounts]
    deltas = bulk_register_deltas(
        account_ids,
        from_date=params.from_date,
        to_date=params.to_date,
    )
    bucket_lines: dict[str, list[HierarchyAccountLine]] = {key: [] for key in PL_DISPLAY_SECTIONS}
    bucket_totals: dict[str, Decimal] = {key: Decimal("0") for key in PL_DISPLAY_SECTIONS}

    for account in accounts:
        bucket = _pl_bucket(account.account_type)
        if bucket is None:
            continue
        amount = _signed_period_amount(bucket, deltas.get(account.id, Decimal("0")))
        if amount == Decimal("0") and hide_zero:
            continue
        bucket_totals[bucket] = _quantize(bucket_totals[bucket] + amount)
        bucket_lines[bucket].append(
            HierarchyAccountLine(
                section=bucket,
                account_type=account.account_type,
                account_type_label=_account_type_label(account.account_type),
                account_code=account.code,
                account_name=account.name,
                account_id=account.id,
                value=amount,
                parent_id=account.parent_id,
            )
        )

    rows: list[dict[str, Any]] = []
    for bucket in PL_DISPLAY_SECTIONS:
        lines = bucket_lines[bucket]
        if not lines and hide_zero:
            continue
        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": SECTION_LABELS[bucket],
                "section": bucket,
                "row_key": f"section:{bucket}",
                "amount": "",
            }
        )
        for line in sorted(lines, key=lambda item: item.account_code):
            label = (
                f"{line.account_code} {line.account_name}".strip()
                if line.account_code
                else line.account_name
            )
            rows.append(
                {
                    "row_type": "detail",
                    "indent_level": 1,
                    "label": label,
                    "section": bucket,
                    "account_type": line.account_type_label,
                    "account_code": line.account_code,
                    "account_name": line.account_name,
                    "account_id": line.account_id,
                    "row_key": f"detail:{bucket}:{line.account_id}",
                    "amount": str(line.value),
                }
            )
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 0,
                "label": f"Total {SECTION_LABELS[bucket]}",
                "section": bucket,
                "row_key": f"total:{bucket}",
                "amount": str(bucket_totals[bucket]),
            }
        )

    total_income = bucket_totals[PL_INCOME_SECTION]
    total_cogs = bucket_totals[PL_COGS_SECTION]
    gross_profit = _quantize(total_income - total_cogs)
    rows.append(
        {
            "row_type": "subtotal",
            "indent_level": 0,
            "label": "Gross Profit",
            "row_key": "subtotal:gross_profit",
            "amount": str(gross_profit),
        }
    )

    total_expense = bucket_totals[PL_EXPENSE_SECTION]
    net_income = _quantize(gross_profit - total_expense)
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

    meta: dict[str, Any] = {
        **letterhead_meta_dict(),
        "title": REPORT_TITLES["profit_loss"],
        "report_id": "profit_loss",
        "from_date": params.from_date.isoformat(),
        "to_date": params.to_date.isoformat(),
        "render_mode": "hierarchy",
    }
    if total_income == Decimal("0") and total_cogs == Decimal("0") and total_expense == Decimal("0"):
        meta["zero_activity_note"] = (
            "No income or expense account activity in this period. "
            "Try the All dates preset to match QuickBooks."
        )
    return {
        "meta": meta,
        "columns": columns,
        "rows": rows,
        "totals": {
            "total_income": str(total_income),
            "total_cogs": str(total_cogs),
            "gross_profit": str(gross_profit),
            "total_expense": str(total_expense),
            "net_income": str(net_income),
        },
    }
