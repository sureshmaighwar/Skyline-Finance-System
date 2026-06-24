"""Home-currency (EGP) balances for consolidated financial reports.

Consolidated reports (Balance Sheet, P&L, Trial Balance, Account Balances) must
be presented in the home currency (EGP), unlike the Chart-of-Accounts list which
shows each account in its own native currency. Every register row stores its EGP
equivalent in ``amount`` (for foreign rows ``amount = foreign_amount * exchange_rate``),
so summing the signed ``amount`` yields a correct EGP balance for every account.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from core.bank_constants import SIDE_DEBIT
from core.models import BankAccount, BankRegisterEntry

TWO = Decimal("0.01")
HOME_CURRENCY = "EGP"
CREDIT_NORMAL_SECTIONS = frozenset({"LIABILITY", "EQUITY", "INCOME"})


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _egp_signed_delta(entry: BankRegisterEntry) -> Decimal:
    """Signed EGP movement for one register row (debit positive, credit negative)."""
    amount = Decimal(str(entry.amount or "0"))
    if entry.side == SIDE_DEBIT:
        return amount
    return -amount


def _is_home_currency_account(account: BankAccount | None) -> bool:
    """True when the account master currency is EGP (or unset)."""
    if account is None or not account.currency_id:
        return True
    return (account.currency.code or "").upper() == HOME_CURRENCY


def bulk_register_deltas(
    account_ids: list[int],
    *,
    as_of: date | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[int, Decimal]:
    """Sum signed EGP register deltas per account within the optional date window."""
    if not account_ids:
        return {}
    out: dict[int, Decimal] = {account_id: Decimal("0") for account_id in account_ids}
    qs = BankRegisterEntry.objects.filter(
        bank_account_id__in=account_ids, affects_balance=True
    ).only("bank_account_id", "entry_date", "side", "amount")
    if as_of is not None:
        qs = qs.filter(entry_date__lte=as_of)
    if from_date is not None:
        qs = qs.filter(entry_date__gte=from_date)
    if to_date is not None:
        qs = qs.filter(entry_date__lte=to_date)

    for entry in qs.iterator(chunk_size=1000):
        out[entry.bank_account_id] = _quantize(
            out[entry.bank_account_id] + _egp_signed_delta(entry)
        )
    return out


def _egp_starting_balance(account: BankAccount) -> Decimal:
    """EGP opening balance; only home-currency accounts carry an EGP opening amount.

    Foreign accounts store ``starting_balance`` in their native currency for the COA
    list. They are reset to 0 in the imported dataset, so they contribute nothing to
    the consolidated EGP balance; we deliberately exclude them to avoid mixing units.
    """
    if not _is_home_currency_account(account):
        return Decimal("0")
    return Decimal(str(account.starting_balance or "0"))


def account_balance_as_of(account: BankAccount, as_of: date) -> Decimal:
    """EGP book balance as of date (EGP opening balance + signed EGP register delta)."""
    delta = bulk_register_deltas([account.id], as_of=as_of).get(account.id, Decimal("0"))
    return _quantize(_egp_starting_balance(account) + delta)


def bulk_balances_as_of(account_ids: list[int], as_of: date) -> dict[int, Decimal]:
    """Batch EGP book balances as of date."""
    if not account_ids:
        return {}
    accounts = {
        row.id: row
        for row in BankAccount.objects.filter(id__in=account_ids).select_related("currency")
    }
    deltas = bulk_register_deltas(account_ids, as_of=as_of)
    return {
        account_id: _quantize(
            _egp_starting_balance(accounts[account_id]) + deltas.get(account_id, Decimal("0"))
        )
        for account_id in account_ids
        if account_id in accounts
    }


def trial_balance_debit_credit(section: str | None, balance: Decimal) -> tuple[Decimal, Decimal]:
    """Split signed balance into trial-balance debit/credit columns by normal balance side."""
    if balance == Decimal("0"):
        return Decimal("0"), Decimal("0")
    credit_normal = section in CREDIT_NORMAL_SECTIONS
    if credit_normal:
        if balance >= Decimal("0"):
            return Decimal("0"), _quantize(balance)
        return _quantize(-balance), Decimal("0")
    if balance >= Decimal("0"):
        return _quantize(balance), Decimal("0")
    return Decimal("0"), _quantize(-balance)


# Backward-compatible alias used by older report code paths.
bulk_register_net_delta = bulk_register_deltas
