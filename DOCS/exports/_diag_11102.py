#!/usr/bin/env python
"""Diagnose account 11102 foreign balance rollup."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")

import django

django.setup()

from decimal import Decimal

from core.bank_services import (
    _bulk_manual_balance_deltas,
    _display_bank_balance,
    _is_foreign_live_register_row,
    _legacy_foreign_amount_mismatch,
    _quickbooks_reference_balance,
    _register_entry_affects_display_balance,
    compute_account_balance,
    serialize_bank_account_list,
)
from core.models import BankAccount, BankRegisterEntry

account = BankAccount.objects.select_related("currency").filter(code="11102").first()
if not account:
    print("Account 11102 not found")
    sys.exit(1)

print(f"Account: {account.code} {account.name} currency={account.currency.code if account.currency_id else None}")
print(f"reference_balance={account.reference_balance} starting_balance={account.starting_balance}")
qb = _quickbooks_reference_balance(account)
delta = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
print(f"qb_ref={qb} live_delta={delta} display={_display_bank_balance(account, delta)}")
print(f"compute_account_balance={compute_account_balance(account)}")
payload = serialize_bank_account_list(account, manual_delta=delta)
print(f"API bank_balance={payload['bank_balance']} quickbooks_balance={payload['quickbooks_balance']}")

entries = BankRegisterEntry.objects.filter(bank_account=account).order_by("entry_date", "id")
live = hist = 0
live_net = Decimal("0")
for e in entries:
    affects = _register_entry_affects_display_balance(e, account)
    live_flag = _is_foreign_live_register_row(e)
    mismatch = _legacy_foreign_amount_mismatch(e)
    if affects:
        live += 1
        sign = Decimal(e.amount) if e.side == "debit" else -Decimal(e.amount)
        live_net += sign
    else:
        hist += 1
    if affects or e.amount and abs(e.amount) > 1000:
        print(
            f"  id={e.id} date={e.entry_date} side={e.side} amt={e.amount} foreign={e.foreign_amount} "
            f"src={e.source_type} import_run={e.import_run_id} fp={bool((e.raw_row_fingerprint or '').strip())} "
            f"mismatch={mismatch} live_row={live_flag} affects={affects}"
        )
print(f"total={entries.count()} affects_balance_rows={live} historical={hist} live_net_from_affects={live_net}")
