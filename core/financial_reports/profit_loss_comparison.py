"""Profit and loss comparison — current period vs prior period of equal length."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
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


def _prior_period(params: BaseReportParams) -> tuple[Any, Any]:
    if params.compare_from_date and params.compare_to_date:
        return params.compare_from_date, params.compare_to_date
    span_days = (params.to_date - params.from_date).days + 1
    prior_end = params.from_date - timedelta(days=1)
    prior_start = prior_end - timedelta(days=span_days - 1)
    return prior_start, prior_end


def run_profit_loss_comparison(params: BaseReportParams) -> dict[str, Any]:
    """Two-column P&L: current period vs prior period."""
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    prior_from, prior_to = _prior_period(params)

    accounts = list(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency")
        .order_by("account_type", "code")
    )
    account_ids = [account.id for account in accounts]
    selected_scope = _selected_account_scope(params)
    if selected_scope:
        _, scope = selected_scope
        current_deltas = _scoped_register_deltas(params, accounts, scope)
        prior_deltas = _scoped_register_deltas(replace(params, from_date=prior_from, to_date=prior_to), accounts, scope)
    else:
        current_deltas = bulk_register_deltas(
            account_ids,
            from_date=params.from_date,
            to_date=params.to_date,
        )
        prior_deltas = bulk_register_deltas(
            account_ids,
            from_date=prior_from,
            to_date=prior_to,
        )

    rows: list[dict[str, Any]] = []
    bucket_current: dict[str, Decimal] = {key: Decimal("0") for key in PL_DISPLAY_SECTIONS}
    bucket_prior: dict[str, Decimal] = {key: Decimal("0") for key in PL_DISPLAY_SECTIONS}

    for bucket in PL_DISPLAY_SECTIONS:
        section_accounts: list[tuple[BankAccount, Decimal, Decimal]] = []
        for account in accounts:
            acct_bucket = _pl_bucket(account.account_type)
            if selected_scope and str(account.code or "") in set(selected_scope[1].get("direct_income_codes") or ()):
                acct_bucket = PL_INCOME_SECTION
            if acct_bucket != bucket:
                continue
            current_amt = _signed_period_amount(bucket, current_deltas.get(account.id, Decimal("0")))
            prior_amt = _signed_period_amount(bucket, prior_deltas.get(account.id, Decimal("0")))
            if current_amt == Decimal("0") and prior_amt == Decimal("0") and hide_zero:
                continue
            section_accounts.append((account, current_amt, prior_amt))
            bucket_current[bucket] = _quantize(bucket_current[bucket] + current_amt)
            bucket_prior[bucket] = _quantize(bucket_prior[bucket] + prior_amt)

        if not section_accounts and hide_zero:
            continue

        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": SECTION_LABELS[bucket],
                "section": bucket,
                "row_key": f"section:{bucket}",
                "amount": "",
                "prior_amount": "",
                "variance": "",
            }
        )
        for account, current_amt, prior_amt in section_accounts:
            variance = _quantize(current_amt - prior_amt)
            label = f"{account.code} {account.name}".strip()
            rows.append(
                {
                    "row_type": "detail",
                    "indent_level": 1,
                    "label": label,
                    "section": bucket,
                    "account_type": _account_type_label(account.account_type),
                    "account_code": account.code,
                    "account_name": account.name,
                    "account_id": account.id,
                    "row_key": f"detail:{bucket}:{account.code}",
                    "amount": str(current_amt),
                    "prior_amount": str(prior_amt),
                    "variance": str(variance),
                }
            )
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 1,
                "label": f"Total for {SECTION_LABELS[bucket]}",
                "section": bucket,
                "row_key": f"total:{bucket}",
                "amount": str(bucket_current[bucket]),
                "prior_amount": str(bucket_prior[bucket]),
                "variance": str(_quantize(bucket_current[bucket] - bucket_prior[bucket])),
            }
        )

    gross_current = _quantize(bucket_current[PL_INCOME_SECTION] - bucket_current[PL_COGS_SECTION])
    gross_prior = _quantize(bucket_prior[PL_INCOME_SECTION] - bucket_prior[PL_COGS_SECTION])
    rows.append(
        {
            "row_type": "subtotal",
            "indent_level": 0,
            "label": "Gross Profit",
            "row_key": "subtotal:gross_profit",
            "amount": str(gross_current),
            "prior_amount": str(gross_prior),
            "variance": str(_quantize(gross_current - gross_prior)),
        }
    )

    net_current = _quantize(gross_current - bucket_current[PL_EXPENSE_SECTION])
    net_prior = _quantize(gross_prior - bucket_prior[PL_EXPENSE_SECTION])
    rows.append(
        {
            "row_type": "grand_total",
            "indent_level": 0,
            "label": "Net Income",
            "row_key": "grand:net_income",
            "amount": str(net_current),
            "prior_amount": str(net_prior),
            "variance": str(_quantize(net_current - net_prior)),
        }
    )

    columns = resolve_columns("profit_loss_comparison", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["profit_loss_comparison"],
            "report_id": "profit_loss_comparison",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "compare_from_date": prior_from.isoformat(),
            "compare_to_date": prior_to.isoformat(),
            "render_mode": "hierarchy",
        },
        "columns": columns,
        "rows": rows,
        "totals": {
            "total_income": str(bucket_current[PL_INCOME_SECTION]),
            "total_cogs": str(bucket_current[PL_COGS_SECTION]),
            "gross_profit": str(gross_current),
            "total_expense": str(bucket_current[PL_EXPENSE_SECTION]),
            "net_income": str(net_current),
            "prior_net_income": str(net_prior),
        },
    }
