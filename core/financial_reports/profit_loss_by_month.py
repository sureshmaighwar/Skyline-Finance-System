"""Profit and loss summarized by calendar month."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Iterator

from core.bank_constants import SIDE_DEBIT
from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_meta
from core.financial_reports.balance_sheet import _quantize
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.profit_loss import (
    PL_COGS_SECTION,
    PL_EXPENSE_SECTION,
    PL_INCOME_SECTION,
    _pl_bucket,
    _scoped_register_deltas,
    _selected_account_scope,
)
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount, BankRegisterEntry

REPORT_ID = "profit_loss_by_month"


def _month_starts(from_date: date, to_date: date) -> Iterator[date]:
    current = from_date.replace(day=1)
    end = to_date.replace(day=1)
    while current <= end:
        yield current
        current = date(current.year + (current.month == 12), 1 if current.month == 12 else current.month + 1, 1)


def run_profit_loss_by_month(params: BaseReportParams) -> dict[str, Any]:
    """Return one P&L summary row per month in the selected period."""
    accounts = list(BankAccount.objects.filter(is_active=True).only("id", "code", "account_type"))
    selected_scope = _selected_account_scope(params)
    direct_income_codes = set(selected_scope[1].get("direct_income_codes") or ()) if selected_scope else set()
    account_buckets = {}
    for account in accounts:
        bucket = _pl_bucket(account.account_type)
        if selected_scope and str(account.code or "") in direct_income_codes:
            bucket = PL_INCOME_SECTION
        if bucket is not None:
            account_buckets[account.id] = bucket
    monthly: dict[date, dict[str, Decimal]] = defaultdict(
        lambda: {
            PL_INCOME_SECTION: Decimal("0"),
            PL_COGS_SECTION: Decimal("0"),
            PL_EXPENSE_SECTION: Decimal("0"),
        }
    )
    if selected_scope:
        from dataclasses import replace

        _, scope = selected_scope
        month_list = list(_month_starts(params.from_date, params.to_date))
        for month in month_list:
            next_month = date(month.year + (month.month == 12), 1 if month.month == 12 else month.month + 1, 1)
            month_end = min(params.to_date, next_month - date.resolution)
            month_params = replace(params, from_date=max(params.from_date, month), to_date=month_end)
            deltas = _scoped_register_deltas(month_params, accounts, scope)
            for account_id, amount in deltas.items():
                bucket = account_buckets.get(account_id)
                if bucket:
                    monthly[month][bucket] += amount
    else:
        entries = BankRegisterEntry.objects.filter(
            bank_account_id__in=account_buckets,
            entry_date__gte=params.from_date,
            entry_date__lte=params.to_date,
            affects_balance=True,
        ).only("bank_account_id", "entry_date", "side", "amount")
        for entry in entries.iterator(chunk_size=2000):
            month = entry.entry_date.replace(day=1)
            signed = Decimal(str(entry.amount or "0"))
            if entry.side != SIDE_DEBIT:
                signed = -signed
            bucket = account_buckets[entry.bank_account_id]
            monthly[month][bucket] += signed

    hide_zero = bool(params.filters.get("hide_zero_balances"))
    rows: list[dict[str, Any]] = []
    totals = {key: Decimal("0") for key in (PL_INCOME_SECTION, PL_COGS_SECTION, PL_EXPENSE_SECTION)}
    for month in _month_starts(params.from_date, params.to_date):
        values = monthly[month]
        income = _quantize(values[PL_INCOME_SECTION])
        cogs = _quantize(values[PL_COGS_SECTION])
        expenses = _quantize(values[PL_EXPENSE_SECTION])
        net_income = _quantize(income - cogs - expenses)
        if hide_zero and not any((income, cogs, expenses)):
            continue
        totals[PL_INCOME_SECTION] += income
        totals[PL_COGS_SECTION] += cogs
        totals[PL_EXPENSE_SECTION] += expenses
        rows.append(
            {
                "month": month.strftime("%B %Y"),
                "income": str(income),
                "costs": str(cogs),
                "total_expenses": str(expenses),
                "profit": str(net_income),
            }
        )

    columns = resolve_columns(REPORT_ID, params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    total_income = _quantize(totals[PL_INCOME_SECTION])
    total_cogs = _quantize(totals[PL_COGS_SECTION])
    total_expenses = _quantize(totals[PL_EXPENSE_SECTION])
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES[REPORT_ID],
            "report_id": REPORT_ID,
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "totals": {
            "total_income": str(total_income),
            "total_costs": str(total_cogs),
            "total_expenses": str(total_expenses),
            "total_profit": str(_quantize(total_income - total_cogs - total_expenses)),
        },
    }
