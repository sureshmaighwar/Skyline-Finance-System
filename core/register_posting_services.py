"""Double-entry bank register posting for accounting documents."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from django.conf import settings

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.fx_services import (
    HOME_CURRENCY_CODE,
    JournalRegisterSpec,
    _currency_rates_by_code,
    _quantize,
    amount_to_egp,
    append_fx_rounding_spec_if_needed,
    convert_amount,
    document_rate_to_egp,
)
from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransactionType,
    Bill,
    BillPayment,
    Currency,
    Expense,
    Invoice,
    InvoicePayment,
)

INCOME_ACCOUNT_TYPES = frozenset({"income", "other_income"})
EXPENSE_ACCOUNT_TYPES = frozenset({"expenses", "cost_of_goods_sold", "other_expense"})


@dataclass
class RegisterSpec:
    bank_account: BankAccount
    side: str
    amount: Decimal
    memo: str
    home_egp: Decimal
    chart_account_id: int | None = None
    entry_name: str = ""
    entry_currency_id: int | None = None
    exchange_rate: Decimal | None = None


def resolve_ap_account(currency_id: int) -> BankAccount:
    """Return active accounts-payable account for document currency."""
    account = (
        BankAccount.objects.filter(
            is_active=True,
            currency_id=currency_id,
            account_type="accounts_payable",
        )
        .select_related("currency")
        .order_by("code")
        .first()
    )
    if account is None:
        currency = Currency.objects.filter(pk=currency_id).first()
        cur_code = currency.code if currency else str(currency_id)
        raise ValueError(
            f"No active accounts payable account found for currency {cur_code}. "
            "Create an A/P account in the chart of accounts."
        )
    return account


def resolve_ar_account(currency_id: int) -> BankAccount:
    """Return active accounts-receivable account for document currency."""
    account = (
        BankAccount.objects.filter(
            is_active=True,
            currency_id=currency_id,
            account_type="accounts_receivable",
        )
        .select_related("currency")
        .order_by("code")
        .first()
    )
    if account is None:
        currency = Currency.objects.filter(pk=currency_id).first()
        cur_code = currency.code if currency else str(currency_id)
        raise ValueError(
            f"No active accounts receivable account found for currency {cur_code}. "
            "Create an A/R account in the chart of accounts."
        )
    return account


def resolve_default_income_account(currency_id: int) -> BankAccount:
    """Return default income account for invoice posting."""
    code = getattr(settings, "FINANCE_DEFAULT_INCOME_ACCOUNT_CODE", "")
    if code:
        account = (
            BankAccount.objects.filter(code=str(code), is_active=True, currency_id=currency_id)
            .select_related("currency")
            .first()
        )
        if account:
            return account
    account = (
        BankAccount.objects.filter(
            is_active=True,
            currency_id=currency_id,
            account_type__in=INCOME_ACCOUNT_TYPES,
        )
        .select_related("currency")
        .order_by("code")
        .first()
    )
    if account is None:
        currency = Currency.objects.filter(pk=currency_id).first()
        cur_code = currency.code if currency else str(currency_id)
        raise ValueError(
            f"No active income account found for currency {cur_code}. "
            "Set FINANCE_DEFAULT_INCOME_ACCOUNT_CODE or create an income account."
        )
    return account


def resolve_default_expense_account(currency_id: int) -> BankAccount:
    """Return fallback expense account for bill item lines without chart account."""
    account = (
        BankAccount.objects.filter(
            is_active=True,
            currency_id=currency_id,
            account_type__in=EXPENSE_ACCOUNT_TYPES,
        )
        .select_related("currency")
        .order_by("code")
        .first()
    )
    if account is None:
        currency = Currency.objects.filter(pk=currency_id).first()
        cur_code = currency.code if currency else str(currency_id)
        raise ValueError(f"No active expense account found for currency {cur_code}.")
    return account


def _append_fx_rounding(specs: list[RegisterSpec], base_memo: str) -> list[RegisterSpec]:
    journal_specs = [
        JournalRegisterSpec(
            bank_account=spec.bank_account,
            side=spec.side,
            amount=spec.amount,
            memo=spec.memo,
            home_egp=spec.home_egp,
        )
        for spec in specs
    ]
    rounded = append_fx_rounding_spec_if_needed(journal_specs, base_memo=base_memo)
    if len(rounded) == len(specs):
        return specs
    out = list(specs)
    for extra in rounded[len(specs) :]:
        out.append(
            RegisterSpec(
                bank_account=extra.bank_account,
                side=extra.side,
                amount=extra.amount,
                memo=extra.memo,
                home_egp=extra.home_egp,
                entry_name=base_memo[:500],
            )
        )
    return out


def _register_fx_metadata(
    *,
    doc_code: str,
    doc_rate: Decimal,
    account: BankAccount,
    currency_by_code: dict[str, int],
) -> tuple[int | None, Decimal | None]:
    """Snapshot entry currency + EGP-per-unit rate when document currency differs from account."""
    acct_code = _account_currency_code(account)
    doc_upper = (doc_code or HOME_CURRENCY_CODE).upper()
    if doc_upper == acct_code.upper():
        return None, None
    currency_id = currency_by_code.get(doc_upper)
    if currency_id is None:
        return None, None
    return currency_id, doc_rate


def _currency_id_by_code() -> dict[str, int]:
    return {row.code.upper(): row.id for row in Currency.objects.filter(is_active=True)}


def _register_spec(
    *,
    bank_account: BankAccount,
    side: str,
    amount: Decimal,
    memo: str,
    home_egp: Decimal,
    doc_code: str,
    doc_rate: Decimal,
    currency_by_code: dict[str, int],
    chart_account_id: int | None = None,
    entry_name: str = "",
) -> RegisterSpec:
    entry_cur, ex_rate = _register_fx_metadata(
        doc_code=doc_code,
        doc_rate=doc_rate,
        account=bank_account,
        currency_by_code=currency_by_code,
    )
    return RegisterSpec(
        bank_account=bank_account,
        side=side,
        amount=amount,
        memo=memo,
        home_egp=home_egp,
        chart_account_id=chart_account_id,
        entry_name=entry_name,
        entry_currency_id=entry_cur,
        exchange_rate=ex_rate,
    )


def _account_currency_code(account: BankAccount) -> str:
    return account.currency.code if account.currency_id else HOME_CURRENCY_CODE


def _fx_memo_note(doc_code: str, acct_code: str, txn_amount: Decimal, doc_rate: Decimal) -> str:
    if doc_code.upper() == acct_code.upper():
        return ""
    return f" [FX: {txn_amount} {doc_code} @ {doc_rate}]"


def _expense_line_total(line: Any, tax_mode: str) -> Decimal:
    from core.models import Expense

    amount = _quantize(Decimal(str(line.amount or "0")))
    tax = _quantize(Decimal(str(line.tax_amount or "0")))
    if tax_mode == Expense.TAX_EXCLUSIVE:
        return _quantize(amount + tax)
    return amount


def _bill_line_total(amount: Decimal, tax_amount: Decimal, amounts_are: str) -> Decimal:
    from core.models import Bill

    amount = _quantize(amount)
    tax = _quantize(tax_amount)
    if amounts_are == Bill.AMOUNTS_EXCLUSIVE:
        return _quantize(amount + tax)
    return amount


def build_expense_register_specs(expense: Expense) -> list[RegisterSpec]:
    """Build debit rows per category line and credit on payment account."""
    expense = (
        Expense.objects.select_related("payment_account", "payment_account__currency", "currency")
        .prefetch_related("lines__chart_account", "lines__chart_account__currency")
        .get(pk=expense.pk)
    )
    lines = [ln for ln in expense.lines.all() if ln.chart_account_id]
    if not lines:
        raise ValueError("Expense must have at least one line with a category account.")

    table = _currency_rates_by_code()
    doc_code = expense.currency.code if expense.currency_id else HOME_CURRENCY_CODE
    doc_rate = document_rate_to_egp(doc_code, None, rates_by_code=table)
    currency_by_code = _currency_id_by_code()
    base_memo = expense.memo or f"Expense #{expense.ref_no}"
    entry_name = f"Expense #{expense.ref_no}"
    specs: list[RegisterSpec] = []
    primary_chart_id = lines[0].chart_account_id

    for line in lines:
        account = line.chart_account
        acct_code = _account_currency_code(account)
        line_total = _expense_line_total(line, expense.tax_mode)
        reg_amount = convert_amount(line_total, doc_code, acct_code, doc_rate, rates_by_code=table)
        home = amount_to_egp(line_total, doc_code, doc_rate)
        line_memo = (line.description or base_memo)[:500]
        specs.append(
            _register_spec(
                bank_account=account,
                side=SIDE_DEBIT,
                amount=reg_amount,
                memo=f"{line_memo}{_fx_memo_note(doc_code, acct_code, line_total, doc_rate)}",
                home_egp=home,
                doc_code=doc_code,
                doc_rate=doc_rate,
                currency_by_code=currency_by_code,
                entry_name=entry_name,
            )
        )

    pay_account = expense.payment_account
    pay_code = _account_currency_code(pay_account)
    pay_amount = convert_amount(expense.total, doc_code, pay_code, doc_rate, rates_by_code=table)
    home_pay = amount_to_egp(expense.total, doc_code, doc_rate)
    specs.append(
        _register_spec(
            bank_account=pay_account,
            side=SIDE_CREDIT,
            amount=pay_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, pay_code, expense.total, doc_rate)}",
            home_egp=home_pay,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            chart_account_id=primary_chart_id,
            entry_name=entry_name,
        )
    )
    return _append_fx_rounding(specs, base_memo)


def build_bill_register_specs(bill: Bill) -> list[RegisterSpec]:
    """Build debit rows per bill category/item line and credit on A/P."""
    bill = (
        Bill.objects.select_related("supplier", "currency")
        .prefetch_related(
            "category_lines__chart_account",
            "category_lines__chart_account__currency",
            "item_lines",
        )
        .get(pk=bill.pk)
    )
    if bill.total <= 0:
        return []

    table = _currency_rates_by_code()
    doc_code = bill.currency.code if bill.currency_id else HOME_CURRENCY_CODE
    exchange_rate = Decimal(str(bill.exchange_rate)) if bill.exchange_rate else None
    doc_rate = document_rate_to_egp(doc_code, exchange_rate, rates_by_code=table)
    currency_by_code = _currency_id_by_code()
    base_memo = bill.memo or f"Bill #{bill.bill_no or bill.id}"
    entry_name = f"Bill #{bill.bill_no or bill.id}"
    specs: list[RegisterSpec] = []
    fallback_expense = None

    for line in bill.category_lines.all():
        if not line.chart_account_id:
            continue
        account = line.chart_account
        acct_code = _account_currency_code(account)
        line_total = _bill_line_total(line.amount, line.tax_amount, bill.amounts_are)
        if line_total <= 0:
            continue
        reg_amount = convert_amount(line_total, doc_code, acct_code, doc_rate, rates_by_code=table)
        home = amount_to_egp(line_total, doc_code, doc_rate)
        line_memo = (line.description or base_memo)[:500]
        specs.append(
            _register_spec(
                bank_account=account,
                side=SIDE_DEBIT,
                amount=reg_amount,
                memo=f"{line_memo}{_fx_memo_note(doc_code, acct_code, line_total, doc_rate)}",
                home_egp=home,
                doc_code=doc_code,
                doc_rate=doc_rate,
                currency_by_code=currency_by_code,
                entry_name=entry_name,
            )
        )

    for line in bill.item_lines.all():
        line_total = _bill_line_total(line.amount, line.tax_amount, bill.amounts_are)
        if line_total <= 0:
            continue
        if fallback_expense is None:
            fallback_expense = resolve_default_expense_account(bill.currency_id)
        account = fallback_expense
        acct_code = _account_currency_code(account)
        reg_amount = convert_amount(line_total, doc_code, acct_code, doc_rate, rates_by_code=table)
        home = amount_to_egp(line_total, doc_code, doc_rate)
        line_memo = (line.description or base_memo)[:500]
        specs.append(
            _register_spec(
                bank_account=account,
                side=SIDE_DEBIT,
                amount=reg_amount,
                memo=f"{line_memo}{_fx_memo_note(doc_code, acct_code, line_total, doc_rate)}",
                home_egp=home,
                doc_code=doc_code,
                doc_rate=doc_rate,
                currency_by_code=currency_by_code,
                entry_name=entry_name,
            )
        )

    if not specs:
        raise ValueError("Bill must have at least one category or item line with a positive amount.")

    ap_account = resolve_ap_account(bill.currency_id)
    ap_code = _account_currency_code(ap_account)
    ap_amount = convert_amount(bill.total, doc_code, ap_code, doc_rate, rates_by_code=table)
    home_ap = amount_to_egp(bill.total, doc_code, doc_rate)
    primary_chart_id = None
    first_cat = bill.category_lines.filter(chart_account_id__isnull=False).order_by("sort_order", "id").first()
    if first_cat:
        primary_chart_id = first_cat.chart_account_id
    specs.append(
        _register_spec(
            bank_account=ap_account,
            side=SIDE_CREDIT,
            amount=ap_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, ap_code, bill.total, doc_rate)}",
            home_egp=home_ap,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            chart_account_id=primary_chart_id,
            entry_name=entry_name,
        )
    )
    return _append_fx_rounding(specs, base_memo)


def build_bill_payment_register_specs(payment: BillPayment) -> list[RegisterSpec]:
    """Build debit on A/P and credit on payment account."""
    payment = (
        BillPayment.objects.select_related("payment_account", "payment_account__currency", "currency")
        .prefetch_related("lines__bill")
        .get(pk=payment.pk)
    )
    if payment.total_amount <= 0:
        return []

    table = _currency_rates_by_code()
    doc_code = payment.currency.code if payment.currency_id else HOME_CURRENCY_CODE
    exchange_rate = Decimal(str(payment.exchange_rate)) if payment.exchange_rate else None
    doc_rate = document_rate_to_egp(doc_code, exchange_rate, rates_by_code=table)
    currency_by_code = _currency_id_by_code()
    base_memo = payment.memo or "Bill payment"
    entry_name = "Bill payment"
    specs: list[RegisterSpec] = []

    ap_account = resolve_ap_account(payment.currency_id)
    ap_code = _account_currency_code(ap_account)
    ap_amount = convert_amount(payment.total_amount, doc_code, ap_code, doc_rate, rates_by_code=table)
    home_ap = amount_to_egp(payment.total_amount, doc_code, doc_rate)
    specs.append(
        _register_spec(
            bank_account=ap_account,
            side=SIDE_DEBIT,
            amount=ap_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, ap_code, payment.total_amount, doc_rate)}",
            home_egp=home_ap,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            entry_name=entry_name,
        )
    )

    pay_account = payment.payment_account
    pay_code = _account_currency_code(pay_account)
    pay_amount = convert_amount(payment.total_amount, doc_code, pay_code, doc_rate, rates_by_code=table)
    home_pay = amount_to_egp(payment.total_amount, doc_code, doc_rate)
    specs.append(
        _register_spec(
            bank_account=pay_account,
            side=SIDE_CREDIT,
            amount=pay_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, pay_code, payment.total_amount, doc_rate)}",
            home_egp=home_pay,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            entry_name=entry_name,
        )
    )
    return _append_fx_rounding(specs, base_memo)


def build_invoice_register_specs(invoice: Invoice) -> list[RegisterSpec]:
    """Build debit on A/R and credit on default income account."""
    invoice = Invoice.objects.select_related("currency").prefetch_related("lines").get(pk=invoice.pk)
    if invoice.total <= 0:
        return []

    table = _currency_rates_by_code()
    doc_code = invoice.currency.code if invoice.currency_id else HOME_CURRENCY_CODE
    exchange_rate = Decimal(str(invoice.exchange_rate)) if invoice.exchange_rate else None
    doc_rate = document_rate_to_egp(doc_code, exchange_rate, rates_by_code=table)
    currency_by_code = _currency_id_by_code()
    base_memo = invoice.memo or f"Invoice #{invoice.invoice_no or invoice.id}"
    entry_name = f"Invoice #{invoice.invoice_no or invoice.id}"
    specs: list[RegisterSpec] = []

    ar_account = resolve_ar_account(invoice.currency_id)
    ar_code = _account_currency_code(ar_account)
    ar_amount = convert_amount(invoice.total, doc_code, ar_code, doc_rate, rates_by_code=table)
    home_ar = amount_to_egp(invoice.total, doc_code, doc_rate)
    specs.append(
        _register_spec(
            bank_account=ar_account,
            side=SIDE_DEBIT,
            amount=ar_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, ar_code, invoice.total, doc_rate)}",
            home_egp=home_ar,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            entry_name=entry_name,
        )
    )

    income_account = resolve_default_income_account(invoice.currency_id)
    income_code = _account_currency_code(income_account)
    income_amount = convert_amount(invoice.total, doc_code, income_code, doc_rate, rates_by_code=table)
    home_income = amount_to_egp(invoice.total, doc_code, doc_rate)
    specs.append(
        _register_spec(
            bank_account=income_account,
            side=SIDE_CREDIT,
            amount=income_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, income_code, invoice.total, doc_rate)}",
            home_egp=home_income,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            entry_name=entry_name,
        )
    )
    return _append_fx_rounding(specs, base_memo)


def build_invoice_payment_register_specs(payment: InvoicePayment) -> list[RegisterSpec]:
    """Build debit on deposit account and credit on A/R."""
    payment = InvoicePayment.objects.select_related(
        "deposit_account",
        "deposit_account__currency",
        "currency",
    ).get(pk=payment.pk)
    if payment.amount_received <= 0:
        return []

    table = _currency_rates_by_code()
    doc_code = payment.currency.code if payment.currency_id else HOME_CURRENCY_CODE
    exchange_rate = Decimal(str(payment.exchange_rate)) if payment.exchange_rate else None
    doc_rate = document_rate_to_egp(doc_code, exchange_rate, rates_by_code=table)
    currency_by_code = _currency_id_by_code()
    base_memo = payment.memo or "Invoice payment"
    entry_name = "Receive Payment"
    specs: list[RegisterSpec] = []

    deposit = payment.deposit_account
    dep_code = _account_currency_code(deposit)
    dep_amount = convert_amount(payment.amount_received, doc_code, dep_code, doc_rate, rates_by_code=table)
    home_dep = amount_to_egp(payment.amount_received, doc_code, doc_rate)
    specs.append(
        _register_spec(
            bank_account=deposit,
            side=SIDE_DEBIT,
            amount=dep_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, dep_code, payment.amount_received, doc_rate)}",
            home_egp=home_dep,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            entry_name=entry_name,
        )
    )

    ar_account = resolve_ar_account(payment.currency_id)
    ar_code = _account_currency_code(ar_account)
    ar_credit = payment.amount_applied if payment.amount_applied > 0 else payment.amount_received
    ar_amount = convert_amount(ar_credit, doc_code, ar_code, doc_rate, rates_by_code=table)
    home_ar = amount_to_egp(ar_credit, doc_code, doc_rate)
    specs.append(
        _register_spec(
            bank_account=ar_account,
            side=SIDE_CREDIT,
            amount=ar_amount,
            memo=f"{base_memo}{_fx_memo_note(doc_code, ar_code, ar_credit, doc_rate)}",
            home_egp=home_ar,
            doc_code=doc_code,
            doc_rate=doc_rate,
            currency_by_code=currency_by_code,
            entry_name=entry_name,
        )
    )

    unapplied = _quantize(payment.amount_received - ar_credit)
    if unapplied > 0:
        specs.append(
            _register_spec(
                bank_account=ar_account,
                side=SIDE_CREDIT,
                amount=convert_amount(unapplied, doc_code, ar_code, doc_rate, rates_by_code=table),
                memo=f"{base_memo} [Unapplied customer credit]",
                home_egp=amount_to_egp(unapplied, doc_code, doc_rate),
                doc_code=doc_code,
                doc_rate=doc_rate,
                currency_by_code=currency_by_code,
                entry_name=entry_name,
            )
        )

    return _append_fx_rounding(specs, base_memo)


def transfer_register_fx_fields(
    *,
    leg_account: BankAccount,
    counter_account: BankAccount,
    transfer_currency_code: str,
    exchange_rate: Decimal | None,
    currency_by_code: dict[str, int],
) -> tuple[int | None, Decimal | None]:
    """FX metadata for transfer register legs (display only)."""
    leg_code = _account_currency_code(leg_account).upper()
    counter_code = _account_currency_code(counter_account).upper()
    transfer_code = (transfer_currency_code or HOME_CURRENCY_CODE).upper()
    if leg_code == counter_code:
        return None, None
    if leg_code == HOME_CURRENCY_CODE and counter_code != HOME_CURRENCY_CODE:
        counter_id = currency_by_code.get(counter_code)
        if not counter_id:
            return None, None
        rate = document_rate_to_egp(
            counter_code,
            exchange_rate if transfer_code == counter_code else None,
        )
        return counter_id, rate
    if leg_code != HOME_CURRENCY_CODE:
        leg_id = currency_by_code.get(leg_code)
        if not leg_id:
            return None, None
        rate = document_rate_to_egp(
            leg_code,
            exchange_rate if transfer_code == leg_code else None,
        )
        return leg_id, rate
    return None, None


def replace_source_register_entries(
    *,
    source_type: str,
    source_id: int,
    specs: list[RegisterSpec],
    entry_date: date,
    transaction_type: BankTransactionType,
    user,
    ref_number: str = "",
    unit_room_id: int | None = None,
    unit_label: str = "",
) -> None:
    """Replace all register rows for a document source with new specs."""
    BankRegisterEntry.objects.filter(source_type=source_type, source_id=source_id).delete()
    if not specs:
        return
    rows = []
    for spec in specs:
        side = SIDE_DEBIT if spec.side == SIDE_DEBIT or spec.side == "debit" else SIDE_CREDIT
        rows.append(
            BankRegisterEntry(
                bank_account=spec.bank_account,
                entry_date=entry_date,
                transaction_type=transaction_type,
                memo=spec.memo[:5000],
                entry_name=(spec.entry_name or "")[:500],
                chart_account_id=spec.chart_account_id,
                side=side,
                amount=_quantize(spec.amount),
                entry_currency_id=spec.entry_currency_id,
                exchange_rate=spec.exchange_rate,
                source_type=source_type,
                source_id=source_id,
                ref_number=(ref_number or "")[:50],
                unit_room_id=unit_room_id,
                unit_label=(unit_label or "")[:255],
                created_by=user,
            )
        )
    BankRegisterEntry.objects.bulk_create(rows)


def delete_source_register_entries(source_type: str, source_id: int) -> None:
    BankRegisterEntry.objects.filter(source_type=source_type, source_id=source_id).delete()
