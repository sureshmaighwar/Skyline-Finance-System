"""Route bank register manual form submissions to linked accounting documents."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction

from core.accounting_docs_services import (
    create_bill,
    create_bill_payment,
    create_journal_entry,
    create_transfer,
    create_vendor_credit_bill,
    resolve_bill_due_date,
)
from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.expense_services import create_expense
from core.import_services.account_resolve import resolve_split_account
from core.import_services.gl_transaction_router import (
    _route_target_for_type,
    is_bank_cash_account,
)
from core.invoice_services import create_invoice, create_invoice_payment
from core.models import BankAccount, BankRegisterEntry, BankTransactionType, Bill, Currency, Supplier

TWO = Decimal("0.01")
REGISTER_MISC_SUPPLIER_NAME = "Register Manual"

_SOURCE_TYPE_BY_TARGET: dict[str, str] = {
    "expense": BankRegisterEntry.SOURCE_EXPENSE,
    "journal_entry": BankRegisterEntry.SOURCE_JOURNAL,
    "bill_payment": BankRegisterEntry.SOURCE_BILL_PAYMENT,
    "invoice_payment": BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
    "transfer": BankRegisterEntry.SOURCE_TRANSFER,
    "bill": BankRegisterEntry.SOURCE_BILL,
    "invoice": BankRegisterEntry.SOURCE_INVOICE,
}


def normalize_register_amount(raw: Decimal | str | int | float) -> Decimal:
    """Ledger amount is always positive; direction comes from debit/credit side."""
    amount = abs(Decimal(str(raw))).quantize(TWO, rounding=ROUND_HALF_UP)
    if amount <= 0:
        raise ValueError("Amount cannot be zero.")
    return amount


def get_or_create_register_misc_supplier(currency_id: int, user) -> Supplier:
    supplier = Supplier.objects.filter(display_name__iexact=REGISTER_MISC_SUPPLIER_NAME, is_active=True).first()
    if supplier:
        return supplier
    return Supplier.objects.create(
        display_name=REGISTER_MISC_SUPPLIER_NAME,
        company_name=REGISTER_MISC_SUPPLIER_NAME,
        currency_id=currency_id,
        is_active=True,
        created_by=user,
        updated_by=user,
    )


def resolve_register_split_account(payload: dict[str, Any]) -> BankAccount:
    chart_id = payload.get("chart_account_id")
    if chart_id:
        try:
            chart_pk = int(chart_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Selected category account is invalid.") from exc
        account = BankAccount.objects.filter(pk=chart_pk, is_active=True).first()
        if not account:
            raise ValueError("Selected category account was not found or is inactive.")
        return account

    for label in ("miscellaneous", "general expenses", "other expenses"):
        account, _ = resolve_split_account(label)
        if account and "opening balance" not in (account.name or "").lower():
            return account

    account, _ = resolve_split_account("Opening balance equity")
    if account:
        return account

    fallback = (
        BankAccount.objects.filter(is_active=True)
        .exclude(name__icontains="opening balance")
        .order_by("code")
        .first()
    )
    if not fallback:
        raise ValueError("No chart account available for register entry.")
    return fallback


def _coerce_split_account(bank_account: BankAccount, payload: dict[str, Any]) -> BankAccount:
    """Resolve the split account without silently replacing a selected category."""
    split_account = resolve_register_split_account(payload)
    if split_account.id == bank_account.id:
        raise ValueError("Category account must be different from this register account.")
    return split_account


def _build_entry_name(payload: dict[str, Any]) -> str:
    unit_label = (payload.get("unit_label") or "").strip()
    unit_room_id = payload.get("unit_room_id")
    if unit_label:
        return f"Cash customer EGP: {unit_label}"
    if unit_room_id:
        from core.models import Room

        room = Room.objects.filter(pk=unit_room_id).first()
        if room:
            label = room.room_number or room.room_name or ""
            if label:
                return f"Cash customer EGP: {label}"
    return ""


def _register_idempotency_key(
    account_id: int,
    payload: dict[str, Any],
    tx_name: str,
    *,
    ledger_amount: Decimal | None = None,
    entry_currency_id: int | None = None,
) -> str:
    amount_part = str(ledger_amount) if ledger_amount is not None else str(payload.get("amount"))
    currency_part = entry_currency_id if entry_currency_id is not None else payload.get("entry_currency_id")
    raw = (
        f"register-manual|{account_id}|{payload.get('entry_date')}|{tx_name}|"
        f"{payload.get('side')}|{amount_part}|{currency_part}|{payload.get('memo')}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _find_register_row(account_id: int, source_type: str, source_id: int) -> BankRegisterEntry | None:
    row = (
        BankRegisterEntry.objects.filter(
            bank_account_id=account_id,
            source_type=source_type,
            source_id=source_id,
        )
        .select_related(
            "transaction_type",
            "unit_room",
            "category",
            "product_service",
            "chart_account",
            "bank_account",
            "bank_account__currency",
            "entry_currency",
        )
        .order_by("-id")
        .first()
    )
    if row:
        return row
    return (
        BankRegisterEntry.objects.filter(source_type=source_type, source_id=source_id)
        .select_related(
            "transaction_type",
            "unit_room",
            "category",
            "product_service",
            "chart_account",
            "bank_account",
            "bank_account__currency",
            "entry_currency",
        )
        .order_by("-id")
        .first()
    )


def _serialize_created_row(account: BankAccount, source_type: str, source_id: int) -> dict[str, Any]:
    from core.bank_services import serialize_register_entry

    row = _find_register_row(account.id, source_type, source_id)
    if not row:
        raise ValueError("Transaction created but register row was not found.")
    return serialize_register_entry(row)


def resolve_manual_entry_fx(account: BankAccount, payload: dict[str, Any]) -> dict[str, Any]:
    """Resolve foreign amount, converted ledger amount, and snapshot rate for manual register entry."""
    from core.bank_services import _resolve_register_fx

    fx_payload = {**payload, "amount": normalize_register_amount(payload["amount"])}
    return _resolve_register_fx(account, fx_payload)


def stamp_register_fx_on_bank_account(
    source_type: str,
    source_id: int,
    bank_account_id: int,
    fx: dict[str, Any],
) -> None:
    """Stamp FX columns on register rows posted for the current bank account."""
    if fx.get("foreign_amount") is None:
        return
    BankRegisterEntry.objects.filter(
        bank_account_id=bank_account_id,
        source_type=source_type,
        source_id=source_id,
    ).update(
        entry_currency_id=fx["entry_currency_id"],
        foreign_amount=fx["foreign_amount"],
        exchange_rate=fx["exchange_rate"],
    )


def _document_line_amount(fx: dict[str, Any]) -> Decimal:
    """Linked documents always post the ledger amount in the bank account's COA currency."""
    return fx["amount"]


def _document_currency_id(account: BankAccount, payload: dict[str, Any], fx: dict[str, Any]) -> int:
    del payload, fx
    return int(account.currency_id)


def _document_exchange_rate(fx: dict[str, Any]) -> Decimal | None:
    rate = fx.get("exchange_rate")
    if rate is None:
        return None
    return Decimal(str(rate))


def _create_manual_register_row(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    tx_type: BankTransactionType,
) -> BankRegisterEntry:
    from core.bank_services import _register_category_fields, _resolve_register_fx

    fx = _resolve_register_fx(account, payload)
    side = payload.get("side") or "debit"
    entry_name = _build_entry_name(payload)
    category_fields = _register_category_fields(payload)
    return BankRegisterEntry.objects.create(
        bank_account=account,
        entry_date=payload["entry_date"],
        transaction_type=tx_type,
        unit_room_id=payload.get("unit_room_id"),
        unit_label=(payload.get("unit_label") or "").strip(),
        entry_name=entry_name,
        memo=payload.get("memo") or "",
        category_id=category_fields["category_id"],
        chart_account_id=category_fields["chart_account_id"],
        side=side,
        amount=fx["amount"],
        foreign_amount=fx["foreign_amount"],
        entry_currency_id=fx["entry_currency_id"],
        exchange_rate=fx["exchange_rate"],
        product_service_id=payload.get("product_service_id"),
        created_by=user,
    )


def _create_expense_linked(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    side: str,
    split_account: BankAccount,
    entry_name: str,
    currency_id: int,
) -> int:
    memo = (payload.get("memo") or entry_name or "Register expense").strip()
    detail = create_expense(
        {
            "payment_account_id": account.id,
            "payment_date": payload["entry_date"],
            "currency_id": currency_id,
            "memo": memo[:5000],
            "lines": [
                {
                    "chart_account_id": split_account.id,
                    "description": memo or "Register expense",
                    "amount": str(amount),
                }
            ],
        },
        user,
        import_mode=True,
        post_to_register=True,
    )
    return int(detail["id"])


def _create_journal_linked(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    side: str,
    split_account: BankAccount,
    entry_name: str,
    currency_id: int,
    exchange_rate: Decimal | None,
) -> int:
    memo = (payload.get("memo") or entry_name or "Register journal").strip()
    bank_debit = str(amount) if side == SIDE_DEBIT else "0"
    bank_credit = str(amount) if side == SIDE_CREDIT else "0"
    split_debit = str(amount) if side == SIDE_CREDIT else "0"
    split_credit = str(amount) if side == SIDE_DEBIT else "0"
    journal_payload: dict[str, Any] = {
        "journal_date": payload["entry_date"],
        "currency_id": currency_id,
        "memo": memo[:5000],
        "post": True,
        "lines": [
            {
                "bank_account_id": account.id,
                "debit": bank_debit,
                "credit": bank_credit,
                "description": memo,
            },
            {
                "bank_account_id": split_account.id,
                "debit": split_debit,
                "credit": split_credit,
                "description": memo,
            },
        ],
    }
    if exchange_rate is not None:
        journal_payload["exchange_rate"] = str(exchange_rate)
    detail = create_journal_entry(
        journal_payload,
        user,
        import_mode=True,
        post_to_register=True,
    )
    return int(detail["id"])


def _create_transfer_linked(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    side: str,
    split_account: BankAccount,
    entry_name: str,
    currency_id: int,
    exchange_rate: Decimal | None,
) -> int:
    memo = (payload.get("memo") or entry_name or "Register transfer").strip()
    if side == SIDE_DEBIT:
        from_id, to_id = split_account.id, account.id
    else:
        from_id, to_id = account.id, split_account.id
    transfer_payload: dict[str, Any] = {
        "from_account_id": from_id,
        "to_account_id": to_id,
        "transfer_date": payload["entry_date"],
        "amount": str(amount),
        "currency_id": currency_id,
        "memo": memo[:5000],
    }
    if exchange_rate is not None:
        transfer_payload["exchange_rate"] = str(exchange_rate)
    detail = create_transfer(
        transfer_payload,
        user,
        post_to_register=True,
    )
    return int(detail["id"])


def _create_bill_linked(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    split_account: BankAccount,
    supplier: Supplier,
    entry_name: str,
    currency_id: int,
    exchange_rate: Decimal | None,
    post_to_register: bool = True,
) -> int:
    memo = (payload.get("memo") or entry_name or "Register bill").strip()
    bill_no = f"RM-{account.code}-{payload['entry_date']}-{amount}"[:50]
    suffix = 1
    while Bill.objects.filter(supplier_id=supplier.id, bill_no=bill_no).exists():
        bill_no = f"RM-{account.code}-{suffix}"[:50]
        suffix += 1
    due = resolve_bill_due_date(payload["entry_date"], supplier, explicit_due=None)
    bill_payload: dict[str, Any] = {
        "supplier_id": supplier.id,
        "currency_id": currency_id,
        "bill_date": payload["entry_date"],
        "due_date": due,
        "payment_term_id": supplier.payment_term_id,
        "bill_no": bill_no,
        "memo": memo[:5000],
        "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
        "category_lines": [
            {
                "chart_account_id": split_account.id,
                "description": memo or "Register bill",
                "amount": str(amount),
                "tax_rate_id": None,
            }
        ],
        "item_lines": [],
    }
    if exchange_rate is not None:
        bill_payload["exchange_rate"] = str(exchange_rate)
    detail = create_bill(
        bill_payload,
        user,
        import_mode=True,
        post_to_register=post_to_register,
    )
    return int(detail["id"])


def _create_vendor_credit_linked(
    supplier: Supplier,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    split_account: BankAccount,
    entry_name: str,
    currency_id: int,
) -> int:
    memo = (payload.get("memo") or entry_name or "Register vendor credit").strip()
    bill_no = f"VC-RM-{payload['entry_date']}"[:50]
    credit_bill = create_vendor_credit_bill(
        supplier=supplier,
        bill_date=payload["entry_date"],
        amount=-amount,
        currency_id=currency_id,
        bill_no=bill_no,
        memo=memo[:5000],
        chart_account_id=split_account.id,
        user=user,
    )
    return int(credit_bill.id)


def _ensure_open_bill_for_payment(
    supplier: Supplier,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    split_account: BankAccount,
    currency_id: int,
    payment_account: BankAccount,
    exchange_rate: Decimal | None = None,
) -> Bill:
    candidate_no = f"RM-{payment_account.code}-{payload['entry_date']}-{amount}"[:50]
    exact = (
        Bill.objects.filter(
            supplier_id=supplier.id,
            currency_id=currency_id,
            bill_no=candidate_no,
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        )
        .order_by("id")
        .first()
    )
    if exact:
        return exact
    bill_id = _create_bill_linked(
        account=payment_account,
        payload=payload,
        user=user,
        amount=amount,
        split_account=split_account,
        supplier=supplier,
        entry_name="",
        currency_id=currency_id,
        exchange_rate=exchange_rate,
        post_to_register=False,
    )
    return Bill.objects.get(pk=bill_id)


def _create_bill_payment_linked(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    supplier: Supplier,
    split_account: BankAccount,
    currency_id: int,
    exchange_rate: Decimal | None = None,
) -> int:
    open_bill = _ensure_open_bill_for_payment(
        supplier,
        payload,
        user,
        amount=amount,
        split_account=split_account,
        currency_id=currency_id,
        payment_account=account,
        exchange_rate=exchange_rate,
    )
    payment_payload: dict[str, Any] = {
        "payment_account_id": account.id,
        "payment_date": payload["entry_date"],
        "currency_id": currency_id,
        "memo": (payload.get("memo") or "Register bill payment")[:5000],
        "lines": [{"bill_id": open_bill.id, "payment_amount": str(amount), "credit_applied": "0"}],
    }
    if exchange_rate is not None:
        payment_payload["exchange_rate"] = str(exchange_rate)
    detail = create_bill_payment(payment_payload, user, post_to_register=True)
    return int(detail["id"])


def _create_invoice_payment_linked(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    entry_name: str,
    currency_id: int,
) -> int:
    unit_label = entry_name.replace("Cash customer EGP:", "").strip() if entry_name else ""
    detail = create_invoice_payment(
        {
            "customer_unit_label": unit_label[:255],
            "payment_date": payload["entry_date"],
            "deposit_account_id": account.id,
            "amount_received": str(amount),
            "currency_id": currency_id,
            "memo": (payload.get("memo") or entry_name or "Register deposit")[:5000],
            "lines": [],
        },
        user,
        post_to_register=True,
    )
    return int(detail["id"])


def _create_invoice_linked(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    *,
    amount: Decimal,
    entry_name: str,
    currency_id: int,
) -> int:
    unit_label = entry_name.replace("Cash customer EGP:", "").strip() if entry_name else "Register customer"
    detail = create_invoice(
        {
            "customer_unit_label": unit_label[:255],
            "invoice_date": payload["entry_date"],
            "currency_id": currency_id,
            "memo": (payload.get("memo") or entry_name or "Register invoice")[:5000],
            "lines": [
                {
                    "description": (payload.get("memo") or "Register invoice"),
                    "qty": "1",
                    "rate": str(amount),
                    "amount": str(amount),
                }
            ],
        },
        user,
        post_to_register=True,
    )
    return int(detail["id"])


def _create_linked_document(
    account: BankAccount,
    payload: dict[str, Any],
    user,
    tx_type: BankTransactionType,
    target: str,
) -> tuple[str, int]:
    fx = resolve_manual_entry_fx(account, payload)
    amount = _document_line_amount(fx)
    currency_id = _document_currency_id(account, payload, fx)
    exchange_rate = _document_exchange_rate(fx)
    side = payload.get("side") or SIDE_DEBIT
    entry_name = _build_entry_name(payload)
    supplier = get_or_create_register_misc_supplier(account.currency_id, user)

    if target == "transfer":
        chart_id = payload.get("chart_account_id")
        if not chart_id:
            raise ValueError("Transfer requires selecting the other bank/cash account in Category.")
        split_account = BankAccount.objects.filter(pk=int(chart_id), is_active=True).first()
        if split_account is None:
            raise ValueError("Transfer counterparty account was not found.")
        if split_account.id == account.id:
            raise ValueError("Transfer counterparty account must be different from this register account.")
        if not is_bank_cash_account(split_account):
            raise ValueError("Transfer requires another bank/cash account. Use Journal Entry for non-bank accounts.")
        doc_id = _create_transfer_linked(
            account,
            payload,
            user,
            amount=amount,
            side=side,
            split_account=split_account,
            entry_name=entry_name,
            currency_id=currency_id,
            exchange_rate=exchange_rate,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_TRANSFER, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_TRANSFER, doc_id

    chart_id = payload.get("chart_account_id")
    if chart_id and int(chart_id) == account.id and target in {
        "expense",
        "journal_entry",
        "bill",
        "vendor_credit",
        "bill_payment",
    }:
        raise ValueError("Category account must be different from this register account.")

    split_account = _coerce_split_account(account, payload)
    if split_account.id == account.id and target in {
        "expense",
        "journal_entry",
        "bill",
        "vendor_credit",
        "bill_payment",
    }:
        raise ValueError("Category account must be different from this register account.")

    if target == "expense":
        doc_id = _create_expense_linked(
            account,
            payload,
            user,
            amount=amount,
            side=side,
            split_account=split_account,
            entry_name=entry_name,
            currency_id=currency_id,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_EXPENSE, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_EXPENSE, doc_id

    if target == "journal_entry":
        doc_id = _create_journal_linked(
            account,
            payload,
            user,
            amount=amount,
            side=side,
            split_account=split_account,
            entry_name=entry_name,
            currency_id=currency_id,
            exchange_rate=exchange_rate,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_JOURNAL, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_JOURNAL, doc_id

    if target == "bill":
        doc_id = _create_bill_linked(
            account,
            payload,
            user,
            amount=amount,
            split_account=split_account,
            supplier=supplier,
            entry_name=entry_name,
            currency_id=currency_id,
            exchange_rate=exchange_rate,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_BILL, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_BILL, doc_id

    if target == "vendor_credit":
        doc_id = _create_vendor_credit_linked(
            supplier,
            payload,
            user,
            amount=amount,
            split_account=split_account,
            entry_name=entry_name,
            currency_id=currency_id,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_BILL, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_BILL, doc_id

    if target == "bill_payment":
        doc_id = _create_bill_payment_linked(
            account,
            payload,
            user,
            amount=amount,
            supplier=supplier,
            split_account=split_account,
            currency_id=currency_id,
            exchange_rate=exchange_rate,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_BILL_PAYMENT, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_BILL_PAYMENT, doc_id

    if target == "invoice_payment":
        doc_id = _create_invoice_payment_linked(
            account,
            payload,
            user,
            amount=amount,
            entry_name=entry_name,
            currency_id=currency_id,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_INVOICE_PAYMENT, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_INVOICE_PAYMENT, doc_id

    if target == "invoice":
        doc_id = _create_invoice_linked(
            account,
            payload,
            user,
            amount=amount,
            entry_name=entry_name,
            currency_id=currency_id,
        )
        stamp_register_fx_on_bank_account(BankRegisterEntry.SOURCE_INVOICE, doc_id, account.id, fx)
        return BankRegisterEntry.SOURCE_INVOICE, doc_id

    raise ValueError(f"Unsupported linked document target: {target}")


def _is_bare_manual_invoice_payment(payload: dict[str, Any]) -> bool:
    """True when register manual form has no customer/invoice context for Receive Payment."""
    if (payload.get("customer_unit_label") or "").strip():
        return False
    if payload.get("unit_room_id"):
        return False
    if (payload.get("unit_label") or "").strip():
        return False
    lines = payload.get("lines")
    if isinstance(lines, list) and len(lines) > 0:
        return False
    return True


@transaction.atomic
def route_register_manual_entry(account: BankAccount, payload: dict[str, Any], user) -> dict[str, Any]:
    """Create register entry via linked document or manual row depending on transaction type."""
    from core.bank_services import serialize_register_entry

    tx_type = BankTransactionType.objects.get(pk=payload["transaction_type_id"])
    normalized_amount = normalize_register_amount(payload["amount"])
    payload = {**payload, "amount": normalized_amount}

    route_meta = _route_target_for_type(tx_type.name)
    target = route_meta.get("target_document") or "register_only"

    if target == "invoice_payment" and _is_bare_manual_invoice_payment(payload):
        target = "journal_entry"

    if target in ("register_only", "skip"):
        row = _create_manual_register_row(account, payload, user, tx_type)
        return serialize_register_entry(row)

    if target not in _SOURCE_TYPE_BY_TARGET and target != "vendor_credit":
        row = _create_manual_register_row(account, payload, user, tx_type)
        return serialize_register_entry(row)

    source_type, source_id = _create_linked_document(account, payload, user, tx_type, target)
    return _serialize_created_row(account, source_type, source_id)
