"""Account balances report: COA-style list with balances as of a date."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_meta, filter_account_queryset
from core.financial_reports.balance_sheet import _account_type_label, _quantize, _section_for_account_type
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.report_balance_engine import bulk_balances_as_of, bulk_register_deltas
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns, validate_sort
from core.models import BankAccount


def _sort_rows(rows: list[dict[str, Any]], sort_by: str | None, sort_dir: str) -> list[dict[str, Any]]:
    if not sort_by:
        return rows
    reverse = sort_dir == "desc"

    def sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
        value = row.get(sort_by, "")
        if sort_by in {"starting_balance", "register_delta", "balance"}:
            try:
                return (Decimal(str(value or "0")), row.get("account_code", ""))
            except Exception:
                return (Decimal("0"), "")
        return (str(value).lower(), row.get("account_code", ""))

    return sorted(rows, key=sort_key, reverse=reverse)


def run_account_balances(params: BaseReportParams) -> dict[str, Any]:
    """List active accounts with starting balance, delta, and balance as of to_date."""
    as_of = params.to_date
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    sort_by, sort_dir = validate_sort("account_balances", params.sort_by, params.sort_dir)

    accounts = list(
        filter_account_queryset(
            BankAccount.objects.filter(is_active=True)
            .select_related("currency")
            .order_by("account_type", "code"),
            params,
        )
    )
    account_ids = [account.id for account in accounts]
    deltas = bulk_register_deltas(account_ids, as_of=as_of)
    balances = bulk_balances_as_of(account_ids, as_of)

    rows: list[dict[str, Any]] = []
    for account in accounts:
        starting = _quantize(Decimal(str(account.starting_balance or "0")))
        delta = deltas.get(account.id, Decimal("0"))
        balance = balances.get(account.id, Decimal("0"))
        if balance == Decimal("0") and hide_zero:
            continue
        section = _section_for_account_type(account.account_type) or ""
        rows.append(
            {
                "account_code": account.code,
                "account_name": account.name,
                "account_id": account.id,
                "section": section,
                "account_type": _account_type_label(account.account_type),
                "currency_code": account.currency.code if account.currency_id else "EGP",
                "starting_balance": str(starting),
                "register_delta": str(delta),
                "balance": str(balance),
            }
        )

    rows = _sort_rows(rows, sort_by, sort_dir)
    columns = resolve_columns("account_balances", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["account_balances"],
            "report_id": "account_balances",
            "from_date": None,
            "to_date": as_of.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {},
    }
