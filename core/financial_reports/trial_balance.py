"""Trial balance report built from bank account balances as of a date."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.balance_sheet import bulk_register_net_delta
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount

DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "account_code", "label": "Code", "default_visible": True, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "align": "right"},
]
TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_trial_balance(params: BaseReportParams) -> dict[str, Any]:
    """List account debit/credit balances as of to_date and validate tie-out."""
    as_of = params.to_date
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    accounts = list(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency")
        .order_by("account_type", "code")
    )
    deltas = bulk_register_net_delta([account.id for account in accounts], as_of=as_of)

    rows: list[dict[str, Any]] = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for account in accounts:
        starting = _quantize(Decimal(str(account.starting_balance or "0")))
        balance = _quantize(starting + deltas.get(account.id, Decimal("0")))
        debit = balance if balance > 0 else Decimal("0")
        credit = -balance if balance < 0 else Decimal("0")
        if hide_zero and debit == 0 and credit == 0:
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

    columns = resolve_columns("trial_balance", params.columns) or DEFAULT_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    diff = _quantize(total_debit - total_credit)

    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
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
            "is_balanced": diff == Decimal("0"),
        },
    }
