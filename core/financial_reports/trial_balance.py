"""Trial balance report built from bank account balances as of a date."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_meta, filter_account_queryset
from core.financial_reports.balance_sheet import _quantize, _section_for_account_type
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.report_balance_engine import bulk_balances_as_of, trial_balance_debit_credit
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount


def run_trial_balance(params: BaseReportParams) -> dict[str, Any]:
    """List account debit/credit balances as of to_date and validate tie-out."""
    as_of = params.to_date
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    accounts = list(
        filter_account_queryset(
            BankAccount.objects.filter(is_active=True)
            .select_related("currency")
            .order_by("account_type", "code"),
            params,
        )
    )
    balances = bulk_balances_as_of([account.id for account in accounts], as_of)

    rows: list[dict[str, Any]] = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for account in accounts:
        balance = balances.get(account.id, Decimal("0"))
        section = _section_for_account_type(account.account_type)
        debit, credit = trial_balance_debit_credit(section, balance)
        if hide_zero and debit == Decimal("0") and credit == Decimal("0"):
            continue
        total_debit += debit
        total_credit += credit
        rows.append(
            {
                "account_code": account.code,
                "account_name": account.name,
                "account_id": account.id,
                "debit": str(_quantize(debit)),
                "credit": str(_quantize(credit)),
            }
        )

    columns = resolve_columns("trial_balance", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    diff = _quantize(total_debit - total_credit)

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES.get("trial_balance", "Trial Balance"),
            "report_id": "trial_balance",
            "from_date": None,
            "to_date": as_of.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {
            "total_debit": str(_quantize(total_debit)),
            "total_credit": str(_quantize(total_credit)),
            "difference": str(diff),
        },
    }
