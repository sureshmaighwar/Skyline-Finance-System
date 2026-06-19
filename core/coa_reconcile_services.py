"""One-time COA bank balance reconciliation by freezing historical register rows."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.bank_services import _bulk_manual_balance_deltas
from core.models import BankAccount, BankRegisterEntry

_TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


def preview_reconcile_coa_bank_balances() -> dict[str, Any]:
    """Preview per-account QB vs bank balance before freezing historical register rows."""
    accounts = list(BankAccount.objects.filter(is_active=True).order_by("code"))
    account_ids = [account.id for account in accounts]
    deltas = _bulk_manual_balance_deltas(account_ids)
    rows: list[dict[str, Any]] = []
    total_live_rows = 0

    for account in accounts:
        starting = _quantize(Decimal(str(account.starting_balance or "0")))
        delta = deltas.get(account.id, Decimal("0"))
        bank_balance = _quantize(starting + delta)
        live_count = BankRegisterEntry.objects.filter(bank_account=account, affects_balance=True).count()
        frozen_count = BankRegisterEntry.objects.filter(bank_account=account, affects_balance=False).count()
        total_live_rows += live_count
        if live_count == 0 and starting == bank_balance:
            continue
        rows.append(
            {
                "code": account.code,
                "name": account.name,
                "starting_balance": str(starting),
                "register_delta": str(_quantize(delta)),
                "bank_balance": str(bank_balance),
                "post_freeze_bank_balance": str(starting),
                "live_register_rows": live_count,
                "frozen_register_rows": frozen_count,
            }
        )

    return {
        "accounts_with_drift": len(rows),
        "live_register_rows_total": total_live_rows,
        "rows": rows[:50],
    }


def reconcile_coa_bank_balances(*, dry_run: bool = True) -> dict[str, Any]:
    """Freeze all existing register rows so bank balance matches QuickBooks snapshot."""
    preview = preview_reconcile_coa_bank_balances()
    live_qs = BankRegisterEntry.objects.filter(affects_balance=True)
    live_count = live_qs.count()
    updated = 0
    if not dry_run and live_count:
        updated = live_qs.update(affects_balance=False)
    return {
        **preview,
        "live_rows_to_freeze": live_count,
        "rows_frozen": updated,
        "dry_run": dry_run,
    }
