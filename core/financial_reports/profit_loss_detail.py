"""Profit and loss detail — leaf accounts expanded."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_meta
from core.financial_reports.balance_sheet import _account_type_label, _quantize
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.profit_loss import (
    PL_COGS_SECTION,
    PL_DISPLAY_SECTIONS,
    PL_EXPENSE_SECTION,
    PL_INCOME_SECTION,
    SECTION_LABELS,
    _pl_bucket,
    _scoped_register_deltas,
    _selected_account_scope,
    _signed_period_amount,
)
from core.financial_reports.report_balance_engine import bulk_register_deltas
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount


def run_profit_loss_detail(params: BaseReportParams) -> dict[str, Any]:
    """Flat P&L with every active income/expense account as a detail row."""
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    accounts = list(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency", "parent")
        .order_by("account_type", "code")
    )
    account_ids = [account.id for account in accounts]
    selected_scope = _selected_account_scope(params)
    if selected_scope:
        _, scope = selected_scope
        deltas = _scoped_register_deltas(params, accounts, scope)
    else:
        deltas = bulk_register_deltas(
            account_ids,
            from_date=params.from_date,
            to_date=params.to_date,
        )

    rows: list[dict[str, Any]] = []
    bucket_totals: dict[str, Decimal] = {key: Decimal("0") for key in PL_DISPLAY_SECTIONS}

    for bucket in PL_DISPLAY_SECTIONS:
        section_lines: list[tuple[BankAccount, Decimal]] = []
        for account in accounts:
            acct_bucket = _pl_bucket(account.account_type)
            if selected_scope and str(account.code or "") in set(selected_scope[1].get("direct_income_codes") or ()):
                acct_bucket = PL_INCOME_SECTION
            if acct_bucket != bucket:
                continue
            amount = _signed_period_amount(bucket, deltas.get(account.id, Decimal("0")))
            if amount == Decimal("0") and hide_zero:
                continue
            section_lines.append((account, amount))
            bucket_totals[bucket] = _quantize(bucket_totals[bucket] + amount)

        if not section_lines and hide_zero:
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
        for account, amount in section_lines:
            indent = 2 if account.parent_id else 1
            label = f"{account.code} {account.name}".strip()
            rows.append(
                {
                    "row_type": "detail",
                    "indent_level": indent,
                    "label": label,
                    "section": bucket,
                    "account_type": _account_type_label(account.account_type),
                    "account_code": account.code,
                    "account_name": account.name,
                    "account_id": account.id,
                    "row_key": f"detail:{bucket}:{account.code}",
                    "amount": str(amount),
                }
            )
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 1,
                "label": f"Total for {SECTION_LABELS[bucket]}",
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

    columns = resolve_columns("profit_loss_detail", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["profit_loss_detail"],
            "report_id": "profit_loss_detail",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "hierarchy",
        },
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
