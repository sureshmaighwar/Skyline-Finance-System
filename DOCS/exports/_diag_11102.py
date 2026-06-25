#!/usr/bin/env python
"""Diagnose account 11102 foreign balance rollup with running signed totals."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")

import django

django.setup()

from decimal import Decimal

from core.bank_services import compute_account_balance, serialize_bank_account_list
from core.bank_services import _bulk_manual_balance_deltas, _display_bank_balance
from core.foreign_register_audit import (
    account_balance_breakdown,
    is_gl_import_row,
    is_live_app_row,
    is_qb_reg_row,
    movement_key,
    signed_delta,
)
from core.models import BankAccount, BankRegisterEntry

TWO = Decimal("0.01")
TARGET_BALANCE = Decimal("485.11")
EXCEL_GL_SUM = Decimal("0.11")


def main() -> None:
    account = BankAccount.objects.select_related("currency").filter(code="11102").first()
    if not account:
        print("Account 11102 not found")
        sys.exit(1)

    run_id = (
        BankRegisterEntry.objects.filter(bank_account=account, import_run_id__isnull=False)
        .values_list("import_run_id", flat=True)
        .first()
    )
    run_id = int(run_id or 1)

    print(f"Account: {account.code} {account.name} currency={account.currency.code if account.currency_id else None}")
    print(f"reference_balance={account.reference_balance} starting_balance={account.starting_balance}")
    delta = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
    print(f"register_delta={delta} display={_display_bank_balance(account, delta)}")
    print(f"compute_account_balance={compute_account_balance(account)}")
    payload = serialize_bank_account_list(account, manual_delta=delta)
    print(f"API bank_balance={payload['bank_balance']} quickbooks_balance={payload['quickbooks_balance']}")

    breakdown = account_balance_breakdown(account, run_id=run_id)
    print(
        f"breakdown: gl_sum={breakdown['gl_import_sum']} live_sum={breakdown['live_app_sum']} "
        f"cumulative={breakdown['cumulative_balance']} dup_candidates={breakdown['duplicate_candidates']}"
    )
    print(f"TARGET balance (Excel {EXCEL_GL_SUM} + live transfers): {TARGET_BALANCE}")

    entries = list(
        BankRegisterEntry.objects.filter(bank_account=account).order_by("entry_date", "id")
    )
    running = Decimal(str(account.starting_balance or "0")).quantize(TWO)
    affects_count = 0
    flagged_suspect = 0

    print("\n--- Balance-affecting rows (chronological) ---")
    for entry in entries:
        if not entry.affects_balance:
            continue
        affects_count += 1
        delta_row = signed_delta(entry)
        running = (running + delta_row).quantize(TWO)
        suspect = ""
        if is_live_app_row(entry) and movement_key(entry):
            suspect = " LIVE"
        if not is_gl_import_row(entry) and not is_live_app_row(entry):
            suspect = " QB-REG_OR_MANUAL"
            flagged_suspect += 1
        if entry.source_type not in ("manual", "transfer") and not is_gl_import_row(entry):
            suspect += " DOC_DUP?"
            flagged_suspect += 1

        print(
            f"  id={entry.id} date={entry.entry_date} side={entry.side} "
            f"amt={entry.amount} foreign={entry.foreign_amount} delta={delta_row} running={running} "
            f"src={entry.source_type} import_run={entry.import_run_id} "
            f"qb_reg={is_qb_reg_row(entry)} gl={is_gl_import_row(entry)}{suspect}"
        )

    print(f"\ntotal_entries={len(entries)} affects_balance={affects_count} suspect_live_dup={flagged_suspect}")
    print(f"final_running={running} target={TARGET_BALANCE} gap={(running - TARGET_BALANCE).quantize(TWO)}")

    print("\n--- Rows excluded from balance (affects_balance=False) ---")
    for entry in entries:
        if entry.affects_balance:
            continue
        print(
            f"  id={entry.id} date={entry.entry_date} side={entry.side} amt={entry.amount} "
            f"src={entry.source_type} import_run={entry.import_run_id}"
        )


if __name__ == "__main__":
    main()
