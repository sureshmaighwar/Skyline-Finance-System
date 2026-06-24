"""Foreign exchange conversion for accounting documents."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.models import BankAccount, Currency

TWO = Decimal("0.01")
HOME_CURRENCY_CODE = "EGP"
FX_TOLERANCE = Decimal("0.01")
FX_RATE_DISPLAY_DECIMALS = 2


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def format_fx_rate_display(value: Decimal | str | float | None) -> str:
    """Format a rate for user display — always 2 decimal places."""
    if value is None or value == "":
        return ""
    dec = Decimal(str(value))
    return str(dec.quantize(TWO, rounding=ROUND_HALF_UP))


def resolve_register_cross_rate(
    entry_code: str,
    account_code: str,
    entry_rate_egp: Decimal | None = None,
    *,
    rates_by_code: dict[str, Decimal] | None = None,
) -> dict[str, Any]:
    """Derive cross-rate for register UI: 1 entry unit = cross_rate account units."""
    entry = (entry_code or HOME_CURRENCY_CODE).upper()
    account = (account_code or HOME_CURRENCY_CODE).upper()
    table = rates_by_code or _currency_rates_by_code()
    if entry == account:
        return {
            "same_currency": True,
            "cross_rate": Decimal("1"),
            "cross_rate_display": format_fx_rate_display(Decimal("1")),
            "rate_label": "",
            "entry_rate_egp": Decimal("1"),
        }
    entry_egp = document_rate_to_egp(entry, entry_rate_egp if entry != HOME_CURRENCY_CODE else None, rates_by_code=table)
    account_egp = document_rate_to_egp(account, None, rates_by_code=table)
    if account == HOME_CURRENCY_CODE:
        cross = entry_egp
        label = f"1 {entry} = {{rate}} {account}"
    elif entry == HOME_CURRENCY_CODE:
        if account_egp <= 0:
            raise ValueError(f"Invalid conversion rate for {account}.")
        cross = _quantize(Decimal("1") / account_egp)
        label = f"1 {entry} = {{rate}} {account}"
    else:
        if account_egp <= 0:
            raise ValueError(f"Invalid conversion rate for {account}.")
        cross = _quantize(entry_egp / account_egp)
        label = f"1 {entry} = {{rate}} {account}"
    cross_display = format_fx_rate_display(cross)
    return {
        "same_currency": False,
        "cross_rate": cross,
        "cross_rate_display": cross_display,
        "rate_label": label.format(rate=cross_display),
        "entry_rate_egp": entry_egp,
        "account_rate_egp": account_egp,
    }


def cross_rate_to_entry_rate_egp(
    cross_rate: Decimal,
    entry_code: str,
    account_code: str,
    *,
    rates_by_code: dict[str, Decimal] | None = None,
) -> Decimal:
    """Convert user-edited cross-rate back to EGP per 1 entry unit for API payload."""
    entry = (entry_code or HOME_CURRENCY_CODE).upper()
    account = (account_code or HOME_CURRENCY_CODE).upper()
    cross = Decimal(str(cross_rate))
    if cross <= 0:
        raise ValueError("Exchange rate must be positive.")
    if account == HOME_CURRENCY_CODE:
        return _quantize(cross)
    if entry == HOME_CURRENCY_CODE:
        return Decimal("1")
    table = rates_by_code or _currency_rates_by_code()
    account_egp = document_rate_to_egp(account, None, rates_by_code=table)
    return _quantize(cross * account_egp)


def format_register_cross_rate_display(
    *,
    entry_code: str,
    account_code: str,
    exchange_rate: Decimal | None,
    rates_by_code: dict[str, Decimal] | None = None,
) -> str:
    """Build register history rate string using cross-rate at 2dp."""
    entry = (entry_code or HOME_CURRENCY_CODE).upper()
    account = (account_code or HOME_CURRENCY_CODE).upper()
    if entry == account:
        return ""
    meta = resolve_register_cross_rate(entry, account, exchange_rate, rates_by_code=rates_by_code)
    if meta["same_currency"]:
        return ""
    return meta["rate_label"]


def _currency_rates_by_code() -> dict[str, Decimal]:
    rates: dict[str, Decimal] = {}
    for row in Currency.objects.filter(is_active=True):
        rates[row.code.upper()] = Decimal(str(row.conversion_rate_to_egp))
    rates.setdefault(HOME_CURRENCY_CODE, Decimal("1"))
    return rates


def document_rate_to_egp(
    currency_code: str,
    exchange_rate: Decimal | None,
    *,
    rates_by_code: dict[str, Decimal] | None = None,
) -> Decimal:
    """Return EGP per 1 unit of document currency."""
    code = (currency_code or HOME_CURRENCY_CODE).upper()
    if code == HOME_CURRENCY_CODE:
        return Decimal("1")
    if exchange_rate is not None and exchange_rate > 0:
        return _quantize(Decimal(str(exchange_rate)))
    table = rates_by_code or _currency_rates_by_code()
    return _quantize(table.get(code, Decimal("1")))


def amount_to_egp(amount: Decimal, currency_code: str, rate_egp_per_unit: Decimal) -> Decimal:
    """Convert an amount in `currency_code` to EGP."""
    if (currency_code or HOME_CURRENCY_CODE).upper() == HOME_CURRENCY_CODE:
        return _quantize(amount)
    return _quantize(amount * rate_egp_per_unit)


def convert_amount(
    amount: Decimal,
    from_code: str,
    to_code: str,
    document_rate_egp_per_unit: Decimal,
    *,
    rates_by_code: dict[str, Decimal] | None = None,
) -> Decimal:
    """Convert `amount` from `from_code` to `to_code` via EGP."""
    src = (from_code or HOME_CURRENCY_CODE).upper()
    dst = (to_code or HOME_CURRENCY_CODE).upper()
    if src == dst:
        return _quantize(amount)
    table = rates_by_code or _currency_rates_by_code()
    src_rate = document_rate_to_egp(src, document_rate_egp_per_unit if src != HOME_CURRENCY_CODE else None, rates_by_code=table)
    dst_rate = document_rate_to_egp(dst, None, rates_by_code=table)
    egp_value = amount_to_egp(amount, src, src_rate)
    if dst == HOME_CURRENCY_CODE:
        return egp_value
    if dst_rate <= 0:
        raise ValueError(f"Invalid conversion rate for {dst}.")
    return _quantize(egp_value / dst_rate)


def register_amount_to_egp(
    amount: Decimal,
    account_currency_code: str,
    *,
    rates_by_code: dict[str, Decimal] | None = None,
) -> Decimal:
    """Convert a register-native amount to EGP using the currency table."""
    table = rates_by_code or _currency_rates_by_code()
    code = (account_currency_code or HOME_CURRENCY_CODE).upper()
    rate = document_rate_to_egp(code, None, rates_by_code=table)
    return amount_to_egp(amount, code, rate)


def resolve_fx_gain_loss_account() -> BankAccount:
    """Return configured FX gain/loss bank account."""
    code = getattr(settings, "FINANCE_FX_GAIN_LOSS_ACCOUNT_CODE", "61090")
    account = (
        BankAccount.objects.filter(code=str(code), is_active=True)
        .select_related("currency")
        .first()
    )
    if account is None:
        account = (
            BankAccount.objects.filter(name__icontains="exchange", is_active=True)
            .select_related("currency")
            .first()
        )
    if account is None:
        raise ValueError(
            "FX gain/loss account is not configured. "
            f"Create an active bank account with code {code} or set FINANCE_FX_GAIN_LOSS_ACCOUNT_CODE."
        )
    return account


@dataclass
class JournalRegisterSpec:
    bank_account: BankAccount
    side: str
    amount: Decimal
    memo: str
    home_egp: Decimal


def build_journal_register_specs(
    *,
    journal_currency_code: str,
    exchange_rate: Decimal | None,
    lines: list[Any],
    base_memo: str,
) -> list[JournalRegisterSpec]:
    """Build register rows for journal lines with FX conversion to account currency."""
    table = _currency_rates_by_code()
    doc_rate = document_rate_to_egp(journal_currency_code, exchange_rate, rates_by_code=table)
    specs: list[JournalRegisterSpec] = []

    for line in lines:
        account = line.bank_account
        acct_code = account.currency.code if account.currency_id else HOME_CURRENCY_CODE
        line_memo = (getattr(line, "description", None) or base_memo)[:500]

        if line.debit > 0:
            txn_amount = _quantize(Decimal(str(line.debit)))
            reg_amount = convert_amount(txn_amount, journal_currency_code, acct_code, doc_rate, rates_by_code=table)
            home = amount_to_egp(txn_amount, journal_currency_code, doc_rate)
            fx_note = ""
            if journal_currency_code.upper() != acct_code.upper():
                fx_note = f" [JE FX: {txn_amount} {journal_currency_code} @ {doc_rate}]"
            specs.append(
                JournalRegisterSpec(
                    bank_account=account,
                    side="debit",
                    amount=reg_amount,
                    memo=f"{line_memo}{fx_note}",
                    home_egp=home,
                )
            )

        if line.credit > 0:
            txn_amount = _quantize(Decimal(str(line.credit)))
            reg_amount = convert_amount(txn_amount, journal_currency_code, acct_code, doc_rate, rates_by_code=table)
            home = amount_to_egp(txn_amount, journal_currency_code, doc_rate)
            fx_note = ""
            if journal_currency_code.upper() != acct_code.upper():
                fx_note = f" [JE FX: {txn_amount} {journal_currency_code} @ {doc_rate}]"
            specs.append(
                JournalRegisterSpec(
                    bank_account=account,
                    side="credit",
                    amount=reg_amount,
                    memo=f"{line_memo}{fx_note}",
                    home_egp=home,
                )
            )

    return specs


def append_fx_rounding_spec_if_needed(
    specs: list[JournalRegisterSpec],
    *,
    base_memo: str,
) -> list[JournalRegisterSpec]:
    """Add FX gain/loss row when home-currency debits and credits diverge after conversion."""
    home_debit = Decimal("0")
    home_credit = Decimal("0")
    table = _currency_rates_by_code()

    for spec in specs:
        egp = register_amount_to_egp(spec.amount, spec.bank_account.currency.code, rates_by_code=table)
        if spec.side == "debit":
            home_debit += egp
        else:
            home_credit += egp

    diff = _quantize(home_debit - home_credit)
    if abs(diff) <= FX_TOLERANCE:
        return specs

    fx_account = resolve_fx_gain_loss_account()
    if diff > 0:
        specs.append(
            JournalRegisterSpec(
                bank_account=fx_account,
                side="credit",
                amount=convert_amount(
                    diff,
                    HOME_CURRENCY_CODE,
                    fx_account.currency.code,
                    Decimal("1"),
                    rates_by_code=table,
                ),
                memo=f"{base_memo} [FX rounding]",
                home_egp=diff,
            )
        )
    else:
        specs.append(
            JournalRegisterSpec(
                bank_account=fx_account,
                side="debit",
                amount=convert_amount(
                    abs(diff),
                    HOME_CURRENCY_CODE,
                    fx_account.currency.code,
                    Decimal("1"),
                    rates_by_code=table,
                ),
                memo=f"{base_memo} [FX rounding]",
                home_egp=abs(diff),
            )
        )
    return specs
