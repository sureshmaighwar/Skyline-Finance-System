"""Business logic for bank accounts and register."""

from __future__ import annotations

import csv
import io
import re
import time
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction
from django.db.models import Case, DecimalField, Q, Sum, Value, When
from django.utils import timezone

from core.fx_services import format_fx_rate_display
from core.bank_constants import (
    ACCOUNT_TYPE_CHOICES,
    DETAIL_TYPES_BY_ACCOUNT,
    SIDE_CREDIT,
    SIDE_DEBIT,
    TRANSACTION_KIND_EXPENSE,
    TRANSACTION_KIND_OTHER,
    TRANSACTION_KIND_PAYMENT,
)
from core.fx_services import convert_amount, document_rate_to_egp
from core.models import (
    BankAccount,
    BankProductService,
    BankRegisterEntry,
    BankTransactionType,
    Currency,
    ExpenseCategory,
    ExpensePaymentAccount,
    PaymentClearance,
    Reservation,
    SubTransaction,
    TransactionsLog,
)
from core.register_metadata import build_register_enrichment_map
from core import accounting_services, reception_services, services

TWO = Decimal("0.01")
HOME_CURRENCY = "EGP"
_RECEPTIONIST_TOTAL_CACHE: dict[str, tuple[float, Decimal]] = {}
_RECEPTIONIST_CACHE_TTL_SEC = 60.0
_RECEPTIONIST_REGISTER_CODES = frozenset({"11107"})


def _effective_receptionist_register(row: BankAccount) -> bool:
    """Return receptionist-register flag, including hard-coded legacy account codes."""
    return bool(row.receptionist_register or row.code in _RECEPTIONIST_REGISTER_CODES)


def _user_label(user) -> str:
    if not user:
        return ""
    parts = [getattr(user, "firstname", "") or "", getattr(user, "lastname", "") or ""]
    return " ".join(p for p in parts if p).strip() or getattr(user, "email", "") or ""


def _account_type_label(code: str) -> str:
    for value, label in ACCOUNT_TYPE_CHOICES:
        if value == code:
            return label
    return code


def _detail_type_label(account_type: str, code: str) -> str:
    for value, label in DETAIL_TYPES_BY_ACCOUNT.get(account_type, []):
        if value == code:
            return label
    return code


def _quickbooks_reference_balance(row: BankAccount) -> Decimal:
    """Static QuickBooks Account List balance; separate from live starting_balance."""
    ref = Decimal(str(getattr(row, "reference_balance", None) or "0")).quantize(TWO)
    starting = Decimal(str(row.starting_balance or "0")).quantize(TWO)
    if ref != Decimal("0"):
        return ref
    return starting


def serialize_bank_account(
    row: BankAccount,
    *,
    balance: Decimal | None = None,
    include_balance: bool = True,
) -> dict[str, Any]:
    starting = Decimal(str(row.starting_balance or "0")).quantize(TWO)
    qb_ref = _quickbooks_reference_balance(row)
    if include_balance:
        if balance is None:
            balance = compute_register_balance_delta(row)
        register_balance = balance.quantize(TWO)
        bank_balance = _display_bank_balance(row, register_balance)
        register_balance_str = str(bank_balance)
        qb_balance_str = str(qb_ref)
    else:
        register_balance_str = "0"
        qb_balance_str = "0"
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "description": row.description,
        "account_type": row.account_type,
        "account_type_label": _account_type_label(row.account_type),
        "detail_type": row.detail_type,
        "detail_type_label": _detail_type_label(row.account_type, row.detail_type),
        "parent_id": row.parent_id,
        "parent_label": f"{row.parent.code} {row.parent.name}" if row.parent_id and row.parent else None,
        "is_subaccount": row.is_subaccount,
        "currency_id": row.currency_id,
        "currency_code": row.currency.code if row.currency_id else None,
        "starting_balance": str(starting),
        "reference_balance": str(qb_ref),
        "balance_as_of_date": row.balance_as_of_date.isoformat() if row.balance_as_of_date else None,
        "receptionist_register": _effective_receptionist_register(row),
        "is_active": row.is_active,
        "quickbooks_balance": qb_balance_str,
        "bank_balance": register_balance_str,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by_name": _user_label(row.updated_by),
    }


def serialize_transaction_type(row: BankTransactionType) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "kind": row.kind,
        "is_active": row.is_active,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by_name": _user_label(row.updated_by),
    }


def serialize_product_service(row: BankProductService) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "is_active": row.is_active,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by_name": _user_label(row.updated_by),
    }


def _register_entry_actions(row: BankRegisterEntry) -> dict[str, Any]:
    """Derive edit/delete permissions and deep-link paths for register rows."""
    source_type = getattr(row, "source_type", BankRegisterEntry.SOURCE_MANUAL) or BankRegisterEntry.SOURCE_MANUAL
    source_id = getattr(row, "source_id", None)
    can_edit = True
    can_delete = True
    delete_action: str | None = "delete"
    source_edit_path: str | None = None

    if source_type == BankRegisterEntry.SOURCE_MANUAL:
        delete_action = "delete"
    elif source_type == BankRegisterEntry.SOURCE_EXPENSE and source_id:
        delete_action = "delete"
        source_edit_path = f"/dashboard/accounting-team/expenses/{source_id}"
    elif source_type == BankRegisterEntry.SOURCE_JOURNAL and source_id:
        from core.models import JournalEntry

        je = JournalEntry.objects.filter(pk=source_id).only("is_posted", "voided_at").first()
        source_edit_path = f"/dashboard/accounting-team/journal-entries/{source_id}"
        if je and not je.voided_at:
            if je.is_posted:
                delete_action = "void"
            else:
                delete_action = "delete"
    elif source_type == BankRegisterEntry.SOURCE_TRANSFER and source_id:
        source_edit_path = f"/dashboard/accounting-team/transfers/{source_id}"
    elif source_type == BankRegisterEntry.SOURCE_BILL_PAYMENT and source_id:
        source_edit_path = "/dashboard/accounting-team/pay-bills"
    elif source_type == BankRegisterEntry.SOURCE_INVOICE_PAYMENT and source_id:
        delete_action = "delete"
        source_edit_path = f"/dashboard/accounting-team/receive-payment/{source_id}"
    elif source_type == BankRegisterEntry.SOURCE_BILL and source_id:
        source_edit_path = f"/dashboard/accounting-team/bills/{source_id}"
    elif source_type == BankRegisterEntry.SOURCE_INVOICE and source_id:
        source_edit_path = f"/dashboard/accounting-team/invoices/{source_id}/edit"

    return {
        "source_id": source_id,
        "can_edit": can_edit,
        "can_delete": can_delete,
        "delete_action": delete_action,
        "source_edit_path": source_edit_path,
    }


def _format_register_rate_display(
    *,
    exchange_rate: Decimal | None,
    entry_currency_code: str,
    account_currency_code: str,
    product_rate: str,
    foreign_amount: Decimal | None,
) -> str:
    """Prefer per-entry FX cross-rate at 2dp; hide meaningless same-currency 1:1 labels."""
    del foreign_amount
    entry_code = (entry_currency_code or account_currency_code or "EGP").upper()
    account_code = (account_currency_code or "EGP").upper()
    if entry_code != account_code:
        from core.fx_services import format_register_cross_rate_display

        cross = format_register_cross_rate_display(
            entry_code=entry_code,
            account_code=account_code,
            exchange_rate=exchange_rate,
        )
        if cross:
            return cross
    if exchange_rate is not None and Decimal(str(exchange_rate)) > 0:
        rate_display = format_fx_rate_display(exchange_rate)
        if account_code != HOME_CURRENCY and account_code == entry_code:
            return f"1 {account_code} = {rate_display} {HOME_CURRENCY}"
        if account_code == HOME_CURRENCY and entry_code == HOME_CURRENCY:
            if Decimal(str(exchange_rate)) == Decimal("1"):
                return ""
    if product_rate and "1 EGP = 1.00 EGP" in product_rate.replace(" ", ""):
        return ""
    if product_rate and entry_code == account_code and " = 1.00 " in product_rate:
        return ""
    return product_rate


def serialize_register_entry(
    row: BankRegisterEntry,
    *,
    enrichment: dict[str, Any] | None = None,
) -> dict[str, Any]:
    debit = str(row.amount.quantize(TWO)) if row.side == SIDE_DEBIT else ""
    credit = str(row.amount.quantize(TWO)) if row.side == SIDE_CREDIT else ""
    unit_label = getattr(row, "unit_label", None) or None
    if not unit_label and row.unit_room_id and row.unit_room:
        unit_label = row.unit_room.room_number or row.unit_room.room_name
    entry_name = (getattr(row, "entry_name", None) or "").strip()
    if not entry_name and unit_label:
        entry_name = f"Cash customer EGP: {unit_label}"
    chart_account = getattr(row, "chart_account", None)
    category_label = ""
    category_id = None
    if chart_account_id := getattr(row, "chart_account_id", None):
        category_id = chart_account_id
        if chart_account:
            category_label = f"{chart_account.code} {chart_account.name}"
    elif row.category_id and row.category:
        category_id = row.category_id
        category_label = f"{row.category.code} {row.category.name}"
    source_type = getattr(row, "source_type", BankRegisterEntry.SOURCE_MANUAL) or BankRegisterEntry.SOURCE_MANUAL
    source_key = "manual" if source_type == BankRegisterEntry.SOURCE_MANUAL else source_type
    actions = _register_entry_actions(row)
    extra = enrichment or {}
    transfer_label = extra.get("transfer_account_label") or ""
    display_category = category_label
    if transfer_label and source_type == BankRegisterEntry.SOURCE_TRANSFER:
        display_category = transfer_label
    ref_no = extra.get("ref_no") or getattr(row, "ref_number", "") or ""
    bank_account = getattr(row, "bank_account", None)
    bank_account_id = getattr(row, "bank_account_id", None)
    account_currency_code = (
        bank_account.currency.code
        if bank_account_id and bank_account and getattr(bank_account, "currency_id", None)
        else "EGP"
    )
    entry_currency = getattr(row, "entry_currency", None)
    entry_currency_code = entry_currency.code if entry_currency else account_currency_code
    row_exchange_rate = getattr(row, "exchange_rate", None)
    row_foreign_amount = getattr(row, "foreign_amount", None)
    product_rate = extra.get("rate") or ""
    rate_display = _format_register_rate_display(
        exchange_rate=row_exchange_rate,
        entry_currency_code=entry_currency_code,
        account_currency_code=account_currency_code,
        product_rate=product_rate,
        foreign_amount=row_foreign_amount,
    )
    return {
        "id": row.id,
        "source": source_key,
        "editable": True,
        **actions,
        "entry_date": row.entry_date.isoformat(),
        "recorded_at": row.created_at.isoformat() if row.created_at else None,
        "transaction_type": row.transaction_type.name if row.transaction_type_id else "",
        "transaction_type_id": row.transaction_type_id,
        "name": entry_name,
        "unit_room_id": row.unit_room_id,
        "unit_label": extra.get("unit_display") or unit_label or "",
        "memo": row.memo,
        "category_id": category_id,
        "chart_account_id": getattr(row, "chart_account_id", None),
        "category_label": display_category,
        "product_service_id": row.product_service_id,
        "product_service_label": extra.get("product_display") or (
            row.product_service.name if row.product_service_id and row.product_service else ""
        ),
        "ref_no": ref_no,
        "supplier_label": extra.get("supplier_label") or "",
        "customer_label": extra.get("customer_label") or "",
        "project_label": extra.get("project_label") or "",
        "quantity": extra.get("quantity") or "",
        "rate": rate_display,
        "sales_rep": extra.get("sales_rep") or "",
        "service_date": extra.get("service_date") or "",
        "tax_code": extra.get("tax_code") or "",
        "tax_amount": extra.get("tax_amount") or "",
        "transfer_account_label": transfer_label,
        "bill_nos": extra.get("bill_nos") or "",
        "invoice_no": extra.get("invoice_no") or "",
        "attachment_count": int(extra.get("attachment_count") or 0),
        "linked_doc_label": extra.get("linked_doc_label") or "",
        "linked_doc_path": extra.get("linked_doc_path") or actions.get("source_edit_path"),
        "side": row.side,
        "debit": debit,
        "credit": credit,
        "amount": str(row.amount.quantize(TWO)),
        "entry_currency_id": getattr(row, "entry_currency_id", None),
        "entry_currency_code": entry_currency_code,
        "exchange_rate": (
            format_fx_rate_display(row_exchange_rate) if row_exchange_rate is not None else None
        ),
        "foreign_amount": (
            str(row_foreign_amount.quantize(TWO)) if row_foreign_amount is not None else None
        ),
        "balance": None,
        "affects_balance": getattr(row, "affects_balance", True),
    }


def default_side_for_kind(kind: str) -> str:
    if kind == TRANSACTION_KIND_EXPENSE:
        return SIDE_CREDIT
    if kind == TRANSACTION_KIND_PAYMENT:
        return SIDE_DEBIT
    return SIDE_DEBIT


def _is_true_foreign_account(account: BankAccount) -> bool:
    """True when account master currency is not EGP."""
    if not account.currency_id:
        return False
    return (account.currency.code or "").upper() != HOME_CURRENCY


def _legacy_foreign_amount_mismatch(entry: BankRegisterEntry) -> bool:
    """Legacy rows that stored EGP equivalent in ``amount`` while ``foreign_amount`` holds native units."""
    foreign = entry.foreign_amount
    if foreign is None:
        return False
    native = abs(Decimal(str(foreign))).quantize(TWO)
    if native == Decimal("0"):
        return False
    amount = abs(Decimal(str(entry.amount or "0"))).quantize(TWO)
    return amount != native


GlImportRegisterKey = tuple[date, str, Decimal]


def _gl_import_register_keys_for_accounts(account_ids: list[int]) -> dict[int, set[GlImportRegisterKey]]:
    """Movement keys from GL-import register rows (date, side, native magnitude)."""
    if not account_ids:
        return {}
    keys: dict[int, set[GlImportRegisterKey]] = {account_id: set() for account_id in account_ids}
    qs = BankRegisterEntry.objects.filter(
        bank_account_id__in=account_ids,
        import_run_id__isnull=False,
    ).only("bank_account_id", "entry_date", "side", "amount", "foreign_amount")
    for row in qs.iterator(chunk_size=2000):
        magnitude = abs(Decimal(str(row.amount or "0"))).quantize(TWO)
        if magnitude != Decimal("0"):
            keys[row.bank_account_id].add((row.entry_date, row.side, magnitude))
        foreign = row.foreign_amount
        if foreign is not None:
            native = abs(Decimal(str(foreign))).quantize(TWO)
            if native != Decimal("0"):
                keys[row.bank_account_id].add((row.entry_date, row.side, native))
    return keys


def _entry_duplicates_gl_import_register(
    entry: BankRegisterEntry,
    gl_import_keys: set[GlImportRegisterKey] | None,
) -> bool:
    """Document-sourced rows that mirror a GL-import line are historical (QB reference already includes them)."""
    source_type = getattr(entry, "source_type", BankRegisterEntry.SOURCE_MANUAL) or BankRegisterEntry.SOURCE_MANUAL
    if source_type == BankRegisterEntry.SOURCE_MANUAL:
        return False
    magnitude = abs(Decimal(str(entry.amount or "0"))).quantize(TWO)
    if magnitude == Decimal("0"):
        return False
    key = (entry.entry_date, entry.side, magnitude)
    if gl_import_keys is not None:
        return key in gl_import_keys
    return BankRegisterEntry.objects.filter(
        bank_account_id=entry.bank_account_id,
        entry_date=entry.entry_date,
        side=entry.side,
        import_run_id__isnull=False,
    ).filter(Q(amount=magnitude) | Q(foreign_amount=magnitude)).exists()


def _is_foreign_live_register_row(
    entry: BankRegisterEntry,
    *,
    gl_import_keys: set[GlImportRegisterKey] | None = None,
) -> bool:
    """True when a register row is a post-import app transaction (not GL/register file history)."""
    if entry.import_run_id is not None:
        return False
    fingerprint = (getattr(entry, "raw_row_fingerprint", None) or "").strip()
    if fingerprint:
        return False
    if _legacy_foreign_amount_mismatch(entry):
        return False
    if _entry_duplicates_gl_import_register(entry, gl_import_keys):
        return False
    return True


def _register_entry_affects_display_balance(
    entry: BankRegisterEntry,
    account: BankAccount | None,
    *,
    gl_import_keys: set[GlImportRegisterKey] | None = None,
) -> bool:
    """Whether a register row should move the displayed running / list balance."""
    del account, gl_import_keys
    return bool(getattr(entry, "affects_balance", True))


def _entry_balance_magnitude(entry: BankRegisterEntry, account: BankAccount | None) -> Decimal:
    """Unsigned magnitude for balance rollup in the account's native currency."""
    if account is not None and _is_true_foreign_account(account):
        foreign = getattr(entry, "foreign_amount", None)
        if foreign is not None:
            return abs(Decimal(str(foreign))).quantize(TWO)
    return abs(Decimal(str(entry.amount or "0"))).quantize(TWO)


def _ledger_signed_delta(entry: BankRegisterEntry, account: BankAccount | None) -> Decimal:
    """Signed ledger movement for one register row."""
    magnitude = _entry_balance_magnitude(entry, account)
    if entry.side == SIDE_DEBIT:
        return magnitude
    return -magnitude


def _ledger_amount_for_balance(entry: BankRegisterEntry, account: BankAccount) -> Decimal:
    """Return unsigned home-currency magnitude used for COA cumulative balance."""
    del account
    return abs(Decimal(str(entry.amount or "0"))).quantize(TWO)


def _bulk_manual_balance_deltas(account_ids: list[int]) -> dict[int, Decimal]:
    if not account_ids:
        return {}
    accounts = {
        row.id: row
        for row in BankAccount.objects.filter(id__in=account_ids)
        .select_related("currency")
        .only("id", "currency_id", "currency__code")
    }
    out: dict[int, Decimal] = {account_id: Decimal("0") for account_id in account_ids}
    qs = (
        BankRegisterEntry.objects.filter(bank_account_id__in=account_ids, affects_balance=True)
        .only(
            "bank_account_id",
            "side",
            "amount",
            "foreign_amount",
            "affects_balance",
        )
    )
    for entry in qs.iterator(chunk_size=1000):
        account = accounts.get(entry.bank_account_id)
        if not _register_entry_affects_display_balance(entry, account):
            continue
        out[entry.bank_account_id] = (
            out[entry.bank_account_id] + _ledger_signed_delta(entry, account)
        ).quantize(TWO)
    return out


def _receptionist_debit_total(*, date_from: date | None = None, date_to: date | None = None) -> Decimal:
    cache_key = f"{date_from}:{date_to}"
    now = time.monotonic()
    cached = _RECEPTIONIST_TOTAL_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _RECEPTIONIST_CACHE_TTL_SEC:
        return cached[1]

    total = Decimal("0")
    hidden = reception_services.hidden_transaction_ids()
    qs = (
        TransactionsLog.objects.filter(
            clearance_records__isnull=False,
        )
        .exclude(transaction_status__in=["cancelled", "failed"])
        .distinct()
    )
    if date_from:
        qs = qs.filter(processed_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(processed_at__date__lte=date_to)
    if hidden:
        qs = qs.exclude(id__in=hidden)

    txn_ids = list(qs.values_list("id", flat=True)[:5000])
    if not txn_ids:
        result = Decimal("0")
        _RECEPTIONIST_TOTAL_CACHE[cache_key] = (now, result)
        return result

    transactions = list(
        TransactionsLog.objects.filter(id__in=txn_ids)
        .select_related("transaction_type", "reservation", "reservation__room", "accounting_rate")
        .order_by("processed_at", "id")
    )
    clearance_map = services.ensure_payment_clearances(transactions)
    parents_with_subs = set(
        SubTransaction.objects.filter(parent_transaction_log_id__in=txn_ids).values_list(
            "parent_transaction_log_id", flat=True
        )
    )
    reservation_ids = {t.reservation_id for t in transactions if t.reservation_id}
    split_reservation_ids: set[int] = set()
    if reservation_ids:
        for res in Reservation.objects.filter(pk__in=reservation_ids).select_related("room"):
            if accounting_services.reservation_requires_split(res):
                split_reservation_ids.add(res.pk)

    for txn in transactions:
        clearance = clearance_map.get(txn.id)
        if not clearance:
            continue
        if txn.id in parents_with_subs:
            continue
        if txn.reservation_id and txn.reservation_id in split_reservation_ids:
            continue
        amount_egp = accounting_services.amount_egp(txn)
        if amount_egp > 0:
            total += amount_egp

    result = total.quantize(TWO)
    _RECEPTIONIST_TOTAL_CACHE[cache_key] = (now, result)
    return result


def _display_bank_balance(row: BankAccount, register_delta: Decimal) -> Decimal:
    """Book balance: starting_balance + cumulative signed register delta (all account currencies)."""
    delta = register_delta.quantize(TWO)
    starting = Decimal(str(row.starting_balance or "0")).quantize(TWO)
    return (starting + delta).quantize(TWO)


def serialize_bank_account_list(
    row: BankAccount,
    *,
    manual_delta: Decimal = Decimal("0"),
    receptionist_total: Decimal | None = None,
) -> dict[str, Any]:
    del receptionist_total
    starting = Decimal(str(row.starting_balance or "0")).quantize(TWO)
    qb_ref = _quickbooks_reference_balance(row)
    register_balance = manual_delta.quantize(TWO)
    bank_balance = _display_bank_balance(row, register_balance)
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "description": row.description,
        "account_type": row.account_type,
        "account_type_label": _account_type_label(row.account_type),
        "detail_type": row.detail_type,
        "detail_type_label": _detail_type_label(row.account_type, row.detail_type),
        "parent_id": row.parent_id,
        "parent_label": f"{row.parent.code} {row.parent.name}" if row.parent_id and row.parent else None,
        "is_subaccount": row.is_subaccount,
        "currency_id": row.currency_id,
        "currency_code": row.currency.code if row.currency_id else None,
        "starting_balance": str(starting),
        "reference_balance": str(qb_ref),
        "balance_as_of_date": row.balance_as_of_date.isoformat() if row.balance_as_of_date else None,
        "receptionist_register": _effective_receptionist_register(row),
        "is_active": row.is_active,
        "quickbooks_balance": str(qb_ref),
        "bank_balance": str(bank_balance),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by_name": _user_label(row.updated_by),
    }


def list_bank_accounts(*, filters: dict, page: int, limit: int) -> dict[str, Any]:
    qs = BankAccount.objects.select_related("currency", "parent", "updated_by").order_by("code")
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(code__icontains=search)
            | Q(name__icontains=search)
            | Q(description__icontains=search)
            | Q(detail_type__icontains=search)
            | Q(account_type__icontains=search)
            | Q(currency__code__icontains=search)
            | Q(parent__code__icontains=search)
            | Q(parent__name__icontains=search)
        )
    account_type = (filters.get("account_type") or "").strip()
    if account_type:
        qs = qs.filter(account_type=account_type)
    status = filters.get("is_active")
    if status in ("true", "false"):
        qs = qs.filter(is_active=(status == "true"))
    ordering = filters.get("ordering") or "code"
    allowed = {"code", "-code", "name", "-name", "account_type", "-account_type"}
    if ordering in allowed:
        qs = qs.order_by(ordering)
    total = qs.count()
    start = (page - 1) * limit
    rows = list(qs[start : start + limit])
    account_ids = [r.id for r in rows]
    include_balance = filters.get("include_balance", "true") != "false"
    if include_balance:
        manual_deltas = _bulk_manual_balance_deltas(account_ids)
    else:
        manual_deltas = {}
    results = []
    for r in rows:
        if include_balance:
            results.append(
                serialize_bank_account_list(
                    r,
                    manual_delta=manual_deltas.get(r.id, Decimal("0")),
                )
            )
        else:
            results.append(
                {
                    **serialize_bank_account_list(r, manual_delta=Decimal("0"), receptionist_total=None),
                    "quickbooks_balance": "0",
                    "bank_balance": "0",
                }
            )
    return {
        "count": total,
        "page": page,
        "limit": limit,
        "total_pages": max((total + limit - 1) // limit, 1),
        "results": results,
    }


def compute_register_balance_delta(account: BankAccount) -> Decimal:
    """Signed cumulative register delta from all balance-affecting rows."""
    return _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0")).quantize(TWO)


def compute_account_balance(account: BankAccount) -> Decimal:
    """Full book balance: starting_balance + cumulative register delta."""
    manual_delta = compute_register_balance_delta(account)
    total = _display_bank_balance(account, manual_delta)
    if getattr(account, "receptionist_register", False):
        total += _receptionist_debit_total()
    return total.quantize(TWO)


def preview_sync_coa_reference_from_register(*, import_run_id: int | None = None) -> dict[str, Any]:
    """Preview updating reference_balance from starting_balance + live register delta."""
    from core.models import ImportRun

    qs = BankAccount.objects.filter(is_active=True).order_by("code")
    if import_run_id is not None:
        if not ImportRun.objects.filter(pk=import_run_id).exists():
            raise ValueError(f"ImportRun {import_run_id} not found.")
        account_ids = (
            BankRegisterEntry.objects.filter(import_run_id=import_run_id)
            .values_list("bank_account_id", flat=True)
            .distinct()
        )
        qs = qs.filter(pk__in=account_ids)
    rows: list[dict[str, Any]] = []
    for account in qs:
        delta = compute_register_balance_delta(account)
        starting = Decimal(str(account.starting_balance or "0")).quantize(TWO)
        live_ref = (starting + delta).quantize(TWO)
        current_ref = _quickbooks_reference_balance(account)
        if live_ref == current_ref:
            continue
        rows.append(
            {
                "code": account.code,
                "name": account.name,
                "starting_balance": str(starting),
                "register_delta": str(delta),
                "reference_balance_before": str(current_ref),
                "reference_balance_after": str(live_ref),
                "delta": str((live_ref - current_ref).quantize(TWO)),
            }
        )
    return {
        "import_run_id": import_run_id,
        "accounts_to_update": len(rows),
        "rows": rows[:50],
    }


@transaction.atomic
def sync_coa_reference_from_register(*, import_run_id: int | None = None, dry_run: bool = True) -> dict[str, Any]:
    """Set reference_balance to starting_balance + register delta for accounts with register activity."""
    preview = preview_sync_coa_reference_from_register(import_run_id=import_run_id)
    updated = 0
    if dry_run:
        return {**preview, "accounts_updated": 0, "dry_run": True}

    qs = BankAccount.objects.filter(is_active=True).order_by("code")
    if import_run_id is not None:
        account_ids = (
            BankRegisterEntry.objects.filter(import_run_id=import_run_id)
            .values_list("bank_account_id", flat=True)
            .distinct()
        )
        qs = qs.filter(pk__in=account_ids)

    for account in qs:
        delta = compute_register_balance_delta(account)
        starting = Decimal(str(account.starting_balance or "0")).quantize(TWO)
        live_ref = (starting + delta).quantize(TWO)
        current_ref = _quickbooks_reference_balance(account)
        if live_ref == current_ref:
            continue
        account.reference_balance = live_ref
        account.save(update_fields=["reference_balance", "updated_at"])
        updated += 1

    return {**preview, "accounts_updated": updated, "dry_run": False}


def _build_receptionist_memo(
    *,
    night_date: date,
    room_name: str,
    amount_egp: Decimal,
    remaining_nights: int = 0,
    remaining_amount: Decimal | None = None,
) -> str:
    from datetime import timedelta

    night_plus = night_date + timedelta(days=1)
    fmt = lambda d: d.strftime("%d/%m/%Y")
    unit = (room_name or "").strip() or "—"
    rem_amt = (remaining_amount if remaining_amount is not None else Decimal("0")).quantize(TWO)
    return (
        f"محجوز من {fmt(night_date)} إلى {fmt(night_plus)} — الوحدة {unit} — "
        f"المبلغ {amount_egp.quantize(TWO)} جنيه — المتبقي: {remaining_nights} ليلة / {rem_amt} جنيه"
    )


def _receptionist_register_light_rows(
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict[str, Any]]:
    """Minimal receptionist rows for merge/sort/paginate without full memo serialization."""
    hidden = reception_services.hidden_transaction_ids()
    qs = (
        TransactionsLog.objects.select_related(
            "transaction_type",
            "reservation",
            "reservation__room",
            "accounting_rate",
        )
        .exclude(transaction_status__in=["cancelled", "failed"])
        .order_by("processed_at", "id")
    )
    if date_from:
        qs = qs.filter(processed_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(processed_at__date__lte=date_to)
    if hidden:
        qs = qs.exclude(id__in=hidden)
    transactions = list(qs[:5000])
    if not transactions:
        return []
    txn_ids = [t.id for t in transactions]
    posted_ids = set(
        BankRegisterEntry.objects.filter(
            source_type=BankRegisterEntry.SOURCE_RECEPTIONIST,
            source_id__in=txn_ids,
        ).values_list("source_id", flat=True)
    )
    clearance_map = services.ensure_payment_clearances(transactions)
    parents_with_subs = set(
        SubTransaction.objects.filter(parent_transaction_log_id__in=txn_ids).values_list(
            "parent_transaction_log_id", flat=True
        )
    )
    reservation_ids = {t.reservation_id for t in transactions if t.reservation_id}
    split_reservation_ids: set[int] = set()
    if reservation_ids:
        for res in Reservation.objects.filter(pk__in=reservation_ids).select_related("room"):
            if accounting_services.reservation_requires_split(res):
                split_reservation_ids.add(res.pk)

    light: list[dict[str, Any]] = []
    for txn in transactions:
        clearance = clearance_map.get(txn.id)
        if not clearance or not clearance.is_cleared:
            continue
        if txn.id in posted_ids:
            continue
        if txn.id in parents_with_subs:
            continue
        if txn.reservation_id and txn.reservation_id in split_reservation_ids:
            continue
        amount_egp = accounting_services.amount_egp(txn).quantize(TWO)
        if amount_egp <= 0:
            continue
        processed = txn.processed_at
        entry_d = processed.date() if processed else date.today()
        light.append(
            {
                "kind": "receptionist",
                "txn_id": txn.id,
                "entry_date": entry_d.isoformat(),
                "recorded_at": processed.isoformat() if processed else "",
                "debit": str(amount_egp),
                "credit": "",
            }
        )
    return light


def _receptionist_register_rows_for_txns(txn_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not txn_ids:
        return {}
    transactions = list(
        TransactionsLog.objects.filter(id__in=txn_ids)
        .select_related("transaction_type", "reservation", "reservation__room", "accounting_rate")
        .order_by("processed_at", "id")
    )
    clearance_map = services.ensure_payment_clearances(transactions)
    out: dict[int, dict[str, Any]] = {}
    for txn in transactions:
        clearance = clearance_map.get(txn.id)
        if not clearance:
            continue
        enriched = accounting_services.serialize_clearance_for_team(txn, clearance)
        amount_egp = Decimal(
            str(enriched.get("converted_amount_egp") or enriched.get("amount_egp") or enriched.get("amount") or "0")
        ).quantize(TWO)
        if amount_egp <= 0:
            continue
        room_name = enriched.get("room_name") or ""
        payer = (enriched.get("clearance") or {}).get("payer_name") or ""
        payee = (enriched.get("clearance") or {}).get("payee_name") or ""
        name = payer or payee or room_name or f"Reservation {enriched.get('reservation_id')}"
        processed = txn.processed_at
        entry_d = processed.date() if processed else date.today()
        memo_notes = (enriched.get("notes") or "").strip()
        auto_memo = _build_receptionist_memo(night_date=entry_d, room_name=room_name, amount_egp=amount_egp)
        memo = auto_memo if not memo_notes else f"{auto_memo} — {memo_notes}"
        out[txn.id] = {
            "id": f"r-{txn.id}",
            "source": "receptionist",
            "editable": False,
            "entry_date": entry_d.isoformat(),
            "recorded_at": processed.isoformat() if processed else None,
            "transaction_type": enriched.get("payment_method") or enriched.get("transaction_type") or "Payment",
            "transaction_type_id": None,
            "name": name,
            "unit_room_id": enriched.get("room_id"),
            "unit_label": room_name,
            "memo": memo,
            "category_id": None,
            "category_label": "",
            "product_service_id": None,
            "product_service_label": enriched.get("transaction_type") or "",
            "side": SIDE_DEBIT,
            "debit": str(amount_egp),
            "credit": "",
            "amount": str(amount_egp),
            "balance": None,
        }
    return out


def _receptionist_register_rows(*, date_from: date | None = None, date_to: date | None = None) -> list[dict[str, Any]]:
    hidden = reception_services.hidden_transaction_ids()
    qs = (
        TransactionsLog.objects.select_related(
            "transaction_type",
            "reservation",
            "reservation__room",
            "accounting_rate",
        )
        .exclude(transaction_status__in=["cancelled", "failed"])
        .order_by("processed_at", "id")
    )
    if date_from:
        qs = qs.filter(processed_at__date__gte=date_from)
    if date_to:
        qs = qs.filter(processed_at__date__lte=date_to)
    if hidden:
        qs = qs.exclude(id__in=hidden)
    transactions = list(qs[:5000])
    if not transactions:
        return []
    clearance_map = services.ensure_payment_clearances(transactions)
    rows: list[dict[str, Any]] = []
    for txn in transactions:
        clearance = clearance_map.get(txn.id)
        if not clearance:
            continue
        enriched = accounting_services.serialize_clearance_for_team(txn, clearance)
        amount_egp = Decimal(
            str(enriched.get("converted_amount_egp") or enriched.get("amount_egp") or enriched.get("amount") or "0")
        ).quantize(TWO)
        if amount_egp <= 0:
            continue
        room_name = enriched.get("room_name") or ""
        payer = (enriched.get("clearance") or {}).get("payer_name") or ""
        payee = (enriched.get("clearance") or {}).get("payee_name") or ""
        name = payer or payee or room_name or f"Reservation {enriched.get('reservation_id')}"
        processed = txn.processed_at
        entry_d = processed.date() if processed else date.today()
        memo_notes = (enriched.get("notes") or "").strip()
        auto_memo = _build_receptionist_memo(
            night_date=entry_d,
            room_name=room_name,
            amount_egp=amount_egp,
        )
        memo = auto_memo if not memo_notes else f"{auto_memo} — {memo_notes}"
        rows.append(
            {
                "id": f"r-{txn.id}",
                "source": "receptionist",
                "editable": False,
                "entry_date": entry_d.isoformat(),
                "recorded_at": processed.isoformat() if processed else None,
                "transaction_type": enriched.get("payment_method") or enriched.get("transaction_type") or "Payment",
                "transaction_type_id": None,
                "name": name,
                "unit_room_id": enriched.get("room_id"),
                "unit_label": room_name,
                "memo": memo,
                "category_id": None,
                "category_label": "",
                "product_service_id": None,
                "product_service_label": enriched.get("transaction_type") or "",
                "side": SIDE_DEBIT,
                "debit": str(amount_egp),
                "credit": "",
                "amount": str(amount_egp),
                "balance": None,
            }
        )
    return rows


REGISTER_DEFAULT_ORDERING = "-entry_date"


def _row_net(row: dict[str, Any]) -> Decimal:
    if row.get("affects_balance") is False:
        return Decimal("0")
    return (Decimal(row.get("debit") or "0") - Decimal(row.get("credit") or "0")).quantize(TWO)


def _period_opening_balance(account: BankAccount, date_from: date | None) -> Decimal:
    opening = Decimal(str(account.starting_balance or "0")).quantize(TWO)
    if not date_from:
        return opening
    prior = _manual_balance_delta_before(account, before_date=date_from, before_id=0)
    return (opening + prior).quantize(TWO)


def _merged_period_opening(account: BankAccount, date_from: date | None) -> Decimal:
    return _period_opening_balance(account, date_from)


def _balance_key(item: dict[str, Any]) -> tuple[str, int]:
    if item.get("kind") == "manual":
        return ("manual", int(item["entry_id"]))
    return ("receptionist", int(item["txn_id"]))


def _compute_balance_map_chronological(
    items: list[dict[str, Any]],
    opening: Decimal,
) -> tuple[dict[tuple[str, int], str], Decimal]:
    balance = opening
    balance_map: dict[tuple[str, int], str] = {}
    for item in items:
        balance = (balance + _row_net(item)).quantize(TWO)
        balance_map[_balance_key(item)] = str(balance)
    return balance_map, balance


def _resolve_register_ordering(filters: dict) -> str:
    raw = (filters.get("ordering") or REGISTER_DEFAULT_ORDERING).strip()
    if raw in {"code", "-code"}:
        return REGISTER_DEFAULT_ORDERING
    return raw


def _chronological_light_key(item: dict[str, Any]) -> tuple[Any, ...]:
    tie = item.get("entry_id") if item.get("kind") == "manual" else item.get("txn_id")
    return (item.get("entry_date") or "", item.get("recorded_at") or "", tie or 0)


def _manual_entry_to_light(
    entry: BankRegisterEntry,
    *,
    gl_import_keys: set[GlImportRegisterKey] | None = None,
) -> dict[str, Any]:
    account = getattr(entry, "bank_account", None)
    magnitude = _entry_balance_magnitude(entry, account).quantize(TWO)
    affects = _register_entry_affects_display_balance(entry, account, gl_import_keys=gl_import_keys)
    return {
        "kind": "manual",
        "entry_id": entry.id,
        "entry_date": entry.entry_date.isoformat(),
        "recorded_at": entry.created_at.isoformat() if entry.created_at else "",
        "debit": str(magnitude) if entry.side == SIDE_DEBIT else "",
        "credit": str(magnitude) if entry.side == SIDE_CREDIT else "",
        "affects_balance": affects,
    }


def _sort_manual_entries(entries: list[BankRegisterEntry], ordering: str) -> list[BankRegisterEntry]:
    reverse = ordering.startswith("-")
    key_name = ordering.lstrip("-")
    sorted_entries = list(entries)
    if key_name == "entry_date":
        sorted_entries.sort(key=lambda e: (e.entry_date, e.created_at or datetime.min, e.id), reverse=reverse)
    elif key_name == "amount":
        sorted_entries.sort(key=lambda e: (e.amount, e.entry_date, e.id), reverse=reverse)
    elif key_name == "transaction_type":
        sorted_entries.sort(
            key=lambda e: ((e.transaction_type.name.lower() if e.transaction_type_id else ""), e.entry_date, e.id),
            reverse=reverse,
        )
    else:
        sorted_entries.sort(key=lambda e: (e.entry_date, e.created_at or datetime.min, e.id), reverse=reverse)
    return sorted_entries


def _sort_light_items(items: list[dict[str, Any]], ordering: str) -> list[dict[str, Any]]:
    reverse = ordering.startswith("-")
    key_name = ordering.lstrip("-")
    sorted_items = list(items)
    if key_name == "entry_date":
        sorted_items.sort(key=_chronological_light_key, reverse=reverse)
    elif key_name == "amount":
        sorted_items.sort(key=lambda i: abs(_row_net(i)), reverse=reverse)
    else:
        sorted_items.sort(key=_chronological_light_key, reverse=reverse)
    return sorted_items


def _attach_register_balance(row: dict[str, Any], balance_map: dict[tuple[str, int], str]) -> dict[str, Any]:
    if row.get("source") == "receptionist":
        txn_id = int(str(row.get("id", "")).replace("r-", ""))
        row["balance"] = balance_map.get(("receptionist", txn_id))
    elif isinstance(row.get("id"), int):
        row["balance"] = balance_map.get(("manual", row["id"]))
    return row


def _apply_running_balance(rows: list[dict[str, Any]], starting: Decimal) -> Decimal:
    balance = starting
    for row in rows:
        balance = (balance + _row_net(row)).quantize(TWO)
        row["balance"] = str(balance)
    return balance


def _manual_balance_delta_before(
    account: BankAccount,
    *,
    before_date: date | None = None,
    before_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Decimal:
    qs = BankRegisterEntry.objects.filter(bank_account=account, affects_balance=True)
    if date_from:
        qs = qs.filter(entry_date__gte=date_from)
    if date_to:
        qs = qs.filter(entry_date__lte=date_to)
    if before_date:
        qs = qs.filter(Q(entry_date__lt=before_date) | Q(entry_date=before_date, id__lt=(before_id or 0)))
    total = Decimal("0")
    for entry in qs.only("side", "amount", "affects_balance").iterator(chunk_size=1000):
        if not _register_entry_affects_display_balance(entry, account):
            continue
        total += _ledger_signed_delta(entry, account)
    return total.quantize(TWO)


def _normalize_register_search(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _register_row_matches_search(row: dict[str, Any], search: str) -> bool:
    """Case-insensitive partial match across all string fields shown in the register grid."""
    term = (search or "").strip().lower()
    if not term:
        return True
    compact = _normalize_register_search(term)
    for value in row.values():
        if value is None:
            continue
        if isinstance(value, (int, float, bool)):
            text = str(value)
        elif isinstance(value, str):
            text = value
        else:
            continue
        lowered = text.lower()
        if term in lowered:
            return True
        if compact and compact in _normalize_register_search(text):
            return True
    return False


def _register_entry_search_q(search: str) -> Q:
    """Build OR filter for register row text search (DB layer)."""
    from core.import_services.gl_transaction_router import resolve_supplier
    from core.models import (
        Bill,
        BillCategoryLine,
        BillPayment,
        BankTransfer,
        CustomerProject,
        Expense,
        ExpenseLine,
        Invoice,
        InvoicePayment,
        JournalEntry,
        JournalEntryLine,
    )

    q = (
        Q(memo__icontains=search)
        | Q(entry_name__icontains=search)
        | Q(unit_label__icontains=search)
        | Q(ref_number__icontains=search)
        | Q(transaction_type__name__icontains=search)
        | Q(chart_account__name__icontains=search)
        | Q(chart_account__code__icontains=search)
        | Q(category__name__icontains=search)
        | Q(category__code__icontains=search)
        | Q(unit_room__room_name__icontains=search)
        | Q(unit_room__room_number__icontains=search)
        | Q(product_service__name__icontains=search)
        | Q(qb_extra__icontains=search)
        | Q(source_type__icontains=search.replace(" ", "_"))
    )
    compact = search.replace(" ", "")
    if compact and compact != search:
        q |= Q(memo__icontains=compact) | Q(entry_name__icontains=compact)

    invoice_payment_ids = (
        InvoicePayment.objects.filter(
            Q(reference_no__icontains=search)
            | Q(customer_unit_label__icontains=search)
            | Q(lines__invoice__invoice_no__icontains=search)
        )
        .values_list("id", flat=True)
        .distinct()
    )
    if invoice_payment_ids:
        q |= Q(source_type=BankRegisterEntry.SOURCE_INVOICE_PAYMENT, source_id__in=invoice_payment_ids)

    invoice_ids = Invoice.objects.filter(invoice_no__icontains=search).values_list("id", flat=True)
    if invoice_ids:
        q |= Q(source_type=BankRegisterEntry.SOURCE_INVOICE, source_id__in=invoice_ids)

    journal_ids = (
        JournalEntry.objects.filter(
            Q(journal_no__icontains=search)
            | Q(lines__customer__display_name__icontains=search)
            | Q(lines__project__name__icontains=search)
        )
        .values_list("id", flat=True)
        .distinct()
    )
    if journal_ids:
        q |= Q(source_type=BankRegisterEntry.SOURCE_JOURNAL, source_id__in=journal_ids)

    transfer_ids = (
        BankTransfer.objects.filter(
            Q(from_account__name__icontains=search)
            | Q(from_account__code__icontains=search)
            | Q(to_account__name__icontains=search)
            | Q(to_account__code__icontains=search)
        )
        .values_list("id", flat=True)
        .distinct()
    )
    if transfer_ids:
        q |= Q(source_type=BankRegisterEntry.SOURCE_TRANSFER, source_id__in=transfer_ids)

    bill_ids = Bill.objects.filter(bill_no__icontains=search).values_list("id", flat=True)
    if bill_ids:
        q |= Q(source_type=BankRegisterEntry.SOURCE_BILL, source_id__in=bill_ids)

    project_ids = CustomerProject.objects.filter(name__icontains=search).values_list("id", flat=True)
    if project_ids:
        expense_ids = (
            ExpenseLine.objects.filter(project_id__in=project_ids).values_list("expense_id", flat=True).distinct()
        )
        if expense_ids:
            q |= Q(source_type=BankRegisterEntry.SOURCE_EXPENSE, source_id__in=expense_ids)
        bill_ids_for_project = (
            BillCategoryLine.objects.filter(project_id__in=project_ids).values_list("bill_id", flat=True).distinct()
        )
        if bill_ids_for_project:
            q |= Q(source_type=BankRegisterEntry.SOURCE_BILL, source_id__in=bill_ids_for_project)
        journal_ids_for_project = (
            JournalEntryLine.objects.filter(project_id__in=project_ids)
            .values_list("journal_entry_id", flat=True)
            .distinct()
        )
        if journal_ids_for_project:
            q |= Q(source_type=BankRegisterEntry.SOURCE_JOURNAL, source_id__in=journal_ids_for_project)

    supplier = resolve_supplier(search, search)
    if supplier:
        expense_ids = Expense.objects.filter(supplier_id=supplier.id).values_list("id", flat=True)
        if expense_ids:
            q |= Q(source_type=BankRegisterEntry.SOURCE_EXPENSE, source_id__in=expense_ids)
        payment_ids = (
            BillPayment.objects.filter(lines__bill__supplier_id=supplier.id)
            .values_list("id", flat=True)
            .distinct()
        )
        if payment_ids:
            q |= Q(source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT, source_id__in=payment_ids)
        q |= Q(memo__icontains=supplier.display_name) | Q(entry_name__icontains=supplier.display_name)
    else:
        expense_ids = Expense.objects.filter(supplier__display_name__icontains=search).values_list("id", flat=True)
        if expense_ids:
            q |= Q(source_type=BankRegisterEntry.SOURCE_EXPENSE, source_id__in=expense_ids)
        payment_ids = (
            BillPayment.objects.filter(lines__bill__supplier__display_name__icontains=search)
            .values_list("id", flat=True)
            .distinct()
        )
        if payment_ids:
            q |= Q(source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT, source_id__in=payment_ids)
    return q


def _filter_register_entries_by_search(
    entries: list[BankRegisterEntry],
    search: str,
) -> list[BankRegisterEntry]:
    """Match register rows on DB fields and enriched linked-document display fields."""
    term = (search or "").strip()
    if not term or not entries:
        return entries
    enrichment_map = build_register_enrichment_map(entries)
    return [
        entry
        for entry in entries
        if _register_row_matches_search(
            serialize_register_entry(entry, enrichment=enrichment_map.get(entry.id)),
            term,
        )
    ]


def build_account_register(
    account: BankAccount,
    *,
    filters: dict,
    page: int,
    limit: int,
    paginate: bool = True,
) -> dict[str, Any]:
    date_from = filters.get("date_from")
    date_to = filters.get("date_to")
    parsed_from = None
    parsed_to = None
    if date_from:
        try:
            parsed_from = date.fromisoformat(str(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            parsed_to = date.fromisoformat(str(date_to))
        except ValueError:
            pass
    search = (filters.get("search") or "").strip()
    if account.receptionist_register and not parsed_from and not parsed_to:
        parsed_to = date.today()
        parsed_from = parsed_to.replace(year=parsed_to.year - 1)

    manual_qs = (
        BankRegisterEntry.objects.filter(bank_account=account)
        .select_related(
            "transaction_type",
            "unit_room",
            "category",
            "product_service",
            "chart_account",
            "entry_currency",
            "bank_account__currency",
        )
        .order_by("entry_date", "created_at", "id")
    )
    if parsed_from:
        manual_qs = manual_qs.filter(entry_date__gte=parsed_from)
    if parsed_to:
        manual_qs = manual_qs.filter(entry_date__lte=parsed_to)

    ordering = _resolve_register_ordering(filters)

    if not account.receptionist_register:
        all_entries = list(manual_qs.order_by("entry_date", "created_at", "id"))
        if search:
            all_entries = _filter_register_entries_by_search(all_entries, search)
        opening = _period_opening_balance(account, parsed_from)
        gl_keys = _gl_import_register_keys_for_accounts([account.id]).get(account.id, set())
        chronological = [_manual_entry_to_light(entry, gl_import_keys=gl_keys) for entry in all_entries]
        balance_map, ending = _compute_balance_map_chronological(chronological, opening)
        display_entries = _sort_manual_entries(all_entries, ordering)
        total = len(display_entries)
        if paginate:
            start = (page - 1) * limit
            page_entries = display_entries[start : start + limit]
        else:
            page_entries = display_entries
        enrichment_map = build_register_enrichment_map(page_entries)
        merged = [
            _attach_register_balance(
                serialize_register_entry(r, enrichment=enrichment_map.get(r.id)),
                balance_map,
            )
            for r in page_entries
        ]
        has_frozen = BankRegisterEntry.objects.filter(bank_account=account, affects_balance=False).exists()
        return {
            "starting_balance": str(opening),
            "ending_balance": str(ending),
            "has_frozen_balance_rows": has_frozen,
            "count": total,
            "page": page,
            "limit": limit,
            "total_pages": max((total + limit - 1) // limit, 1) if paginate and limit else 1,
            "results": merged,
        }

    manual_entries = list(manual_qs)
    if search:
        manual_entries = _filter_register_entries_by_search(manual_entries, search)
    gl_keys = _gl_import_register_keys_for_accounts([account.id]).get(account.id, set())
    manual_light = [
        _manual_entry_to_light(r, gl_import_keys=gl_keys)
        for r in manual_entries
    ]
    if search:
        rec_light = []
        for row in _receptionist_register_rows(date_from=parsed_from, date_to=parsed_to):
            if _register_row_matches_search(row, search):
                txn_id = int(str(row["id"]).replace("r-", ""))
                rec_light.append(
                    {
                        "kind": "receptionist",
                        "txn_id": txn_id,
                        "entry_date": row["entry_date"],
                        "recorded_at": row.get("recorded_at") or "",
                        "debit": row.get("debit") or "",
                        "credit": row.get("credit") or "",
                    }
                )
    else:
        rec_light = _receptionist_register_light_rows(date_from=parsed_from, date_to=parsed_to)
    merged_light = manual_light + rec_light
    chronological = sorted(merged_light, key=_chronological_light_key)
    opening = _merged_period_opening(account, parsed_from)
    balance_map, ending = _compute_balance_map_chronological(chronological, opening)

    reverse = ordering.startswith("-")
    key_name = ordering.lstrip("-")
    manual_by_id = {r.id: r for r in manual_entries}
    rec_map_all = _receptionist_register_rows_for_txns(
        [i["txn_id"] for i in merged_light if i["kind"] == "receptionist"]
    )

    if key_name in {"amount", "transaction_type", "name"} and not paginate:
        full_rows: list[dict[str, Any]] = []
        for item in chronological:
            if item["kind"] == "manual":
                full_rows.append(serialize_register_entry(manual_by_id[item["entry_id"]]))
            else:
                row = rec_map_all.get(item["txn_id"])
                if row:
                    full_rows.append(row)
        sort_keys = {
            "amount": lambda r: Decimal(str(r.get("amount") or "0")),
            "transaction_type": lambda r: (r.get("transaction_type") or "").lower(),
            "name": lambda r: (r.get("name") or "").lower(),
        }
        if key_name in sort_keys:
            full_rows.sort(key=sort_keys[key_name], reverse=reverse)
        for row in full_rows:
            _attach_register_balance(row, balance_map)
        has_frozen = BankRegisterEntry.objects.filter(bank_account=account, affects_balance=False).exists()
        return {
            "starting_balance": str(opening),
            "ending_balance": str(ending),
            "has_frozen_balance_rows": has_frozen,
            "count": len(full_rows),
            "page": page,
            "limit": limit,
            "total_pages": 1,
            "results": full_rows,
        }

    display_light = _sort_light_items(merged_light, ordering)
    total = len(display_light)
    if paginate:
        start = (page - 1) * limit
        page_light = display_light[start : start + limit]
    else:
        page_light = display_light

    page_rows: list[dict[str, Any]] = []
    page_manual_entries = [manual_by_id[item["entry_id"]] for item in page_light if item["kind"] == "manual"]
    enrichment_map = build_register_enrichment_map(page_manual_entries)
    for item in page_light:
        if item["kind"] == "manual":
            page_rows.append(
                _attach_register_balance(
                    serialize_register_entry(
                        manual_by_id[item["entry_id"]],
                        enrichment=enrichment_map.get(item["entry_id"]),
                    ),
                    balance_map,
                )
            )
        else:
            row = rec_map_all.get(item["txn_id"])
            if row:
                page_rows.append(_attach_register_balance(dict(row), balance_map))

    return {
        "starting_balance": str(opening),
        "ending_balance": str(ending),
        "has_frozen_balance_rows": BankRegisterEntry.objects.filter(
            bank_account=account, affects_balance=False
        ).exists(),
        "count": total,
        "page": page,
        "limit": limit,
        "total_pages": max((total + limit - 1) // limit, 1) if paginate and limit else 1,
        "results": page_rows,
    }


def _register_category_fields(payload: dict) -> dict[str, Any]:
    """Register Category column uses chart_account_id (BankAccount); not ExpenseCategory FK."""
    chart_id = payload.get("chart_account_id")
    if chart_id:
        return {"category_id": None, "chart_account_id": chart_id}
    return {"category_id": payload.get("category_id"), "chart_account_id": None}


def _resolve_register_fx(account: BankAccount, payload: dict) -> dict[str, Any]:
    """Convert payload amount from entry currency to account currency; snapshot rate on entry."""
    foreign_amount = abs(Decimal(str(payload["amount"]))).quantize(TWO, rounding=ROUND_HALF_UP)
    if foreign_amount <= 0:
        raise ValueError("Amount cannot be zero.")

    account_currency = account.currency
    if account_currency is None:
        raise ValueError("Bank account currency is not configured.")

    entry_currency_id = payload.get("entry_currency_id") or account.currency_id
    entry_currency = Currency.objects.get(pk=int(entry_currency_id))
    entry_code = entry_currency.code.upper()
    account_code = account_currency.code.upper()

    raw_rate = payload.get("exchange_rate")
    exchange_rate: Decimal | None
    if raw_rate in (None, ""):
        exchange_rate = None
    else:
        exchange_rate = Decimal(str(raw_rate))

    if exchange_rate is not None and exchange_rate > 0:
        rate_snap = exchange_rate.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    else:
        rate_snap = document_rate_to_egp(entry_code, None)

    if entry_code == account_code:
        return {
            "amount": foreign_amount,
            "foreign_amount": None,
            "entry_currency_id": None,
            "exchange_rate": None,
        }

    stored_amount = convert_amount(foreign_amount, entry_code, account_code, rate_snap)
    return {
        "amount": stored_amount,
        "foreign_amount": foreign_amount,
        "entry_currency_id": entry_currency.id,
        "exchange_rate": rate_snap,
    }


def _apply_register_fx_fields(row: BankRegisterEntry, fx: dict[str, Any]) -> None:
    row.amount = fx["amount"]
    row.foreign_amount = fx["foreign_amount"]
    row.entry_currency_id = fx["entry_currency_id"]
    row.exchange_rate = fx["exchange_rate"]


def create_register_entry(account: BankAccount, payload: dict, user) -> dict[str, Any]:
    from core.register_manual_services import route_register_manual_entry

    return route_register_manual_entry(account, payload, user)


def update_register_entry(account: BankAccount, entry_id: int, payload: dict, user) -> dict[str, Any]:
    try:
        row = BankRegisterEntry.objects.select_related(
            "transaction_type", "unit_room", "category", "product_service", "chart_account"
        ).get(pk=entry_id, bank_account=account)
    except BankRegisterEntry.DoesNotExist:
        raise ValueError("Register entry not found.")
    tx_type = BankTransactionType.objects.get(pk=payload["transaction_type_id"])
    side = payload.get("side") or default_side_for_kind(tx_type.kind)
    fx = _resolve_register_fx(account, payload)
    unit_label = (payload.get("unit_label") or "").strip() or None
    unit_room_id = payload.get("unit_room_id")
    entry_name = ""
    if unit_label:
        entry_name = f"Cash customer EGP: {unit_label}"
    elif unit_room_id:
        from core.models import Room

        room = Room.objects.filter(pk=unit_room_id).first()
        if room:
            label = room.room_number or room.room_name or ""
            if label:
                entry_name = f"Cash customer EGP: {label}"
                unit_label = label
    row.entry_date = payload["entry_date"]
    row.transaction_type = tx_type
    row.unit_room_id = unit_room_id
    row.unit_label = unit_label or ""
    row.entry_name = entry_name
    row.memo = payload.get("memo") or ""
    category_fields = _register_category_fields(payload)
    row.category_id = category_fields["category_id"]
    row.chart_account_id = category_fields["chart_account_id"]
    row.side = side
    _apply_register_fx_fields(row, fx)
    row.product_service_id = payload.get("product_service_id")
    row.save()
    return serialize_register_entry(row)


def delete_register_entry(account: BankAccount, entry_id: int, user=None) -> None:
    try:
        row = BankRegisterEntry.objects.get(pk=entry_id, bank_account=account)
    except BankRegisterEntry.DoesNotExist:
        raise ValueError("Register entry not found.")
    if row.source_type == BankRegisterEntry.SOURCE_MANUAL:
        row.delete()
        return
    if row.source_type == BankRegisterEntry.SOURCE_EXPENSE and row.source_id:
        if user is None:
            raise ValueError("User required to delete expense-linked register entry.")
        from core import expense_services

        expense_services.delete_expense(row.source_id, user)
        return
    if row.source_type == BankRegisterEntry.SOURCE_JOURNAL and row.source_id:
        if user is None:
            raise ValueError("User required to delete journal-linked register entry.")
        from core import accounting_docs_services as docs
        from core.models import JournalEntry

        je = JournalEntry.objects.filter(pk=row.source_id).only("is_posted", "voided_at").first()
        if not je:
            raise ValueError("Journal entry not found.")
        if je.voided_at:
            raise ValueError("Voided journal entries cannot be deleted from the register.")
        if je.is_posted:
            docs.void_journal_entry(row.source_id, user)
            return
        docs.delete_journal_entry(row.source_id)
        return
    if row.source_type == BankRegisterEntry.SOURCE_INVOICE_PAYMENT and row.source_id:
        if user is None:
            raise ValueError("User required to delete receive-payment register entry.")
        from core import invoice_services

        invoice_services.delete_invoice_payment(row.source_id, user)
        return
    row.delete()


def export_bank_accounts_csv(filters: dict) -> str:
    from core.export_services import build_csv_text

    data = list_bank_accounts(filters={**filters, "include_balance": "true"}, page=1, limit=10000)
    headers = [
        "Code",
        "Name",
        "Account Type",
        "Currency",
        "Starting Balance",
        "QB Balance",
        "Active",
        "Description",
    ]
    rows = [
        [
            row.get("code"),
            row.get("name"),
            row.get("account_type_label"),
            row.get("currency_code"),
            row.get("starting_balance"),
            row.get("quickbooks_balance"),
            "Yes" if row.get("is_active") else "No",
            row.get("description"),
        ]
        for row in data["results"]
    ]
    return build_csv_text(headers, rows)


REGISTER_EXPORT_HEADERS = [
    "Date",
    "Transaction Type",
    "Recorded At",
    "Name",
    "Memo",
    "Category",
    "Product/Service",
    "Debit",
    "Credit",
    "Amount",
    "Balance",
    "Source",
]


def build_register_export_tables(account: BankAccount, filters: dict) -> tuple[list[str], list[list], dict]:
    """Build tabular register export headers, body rows, and metadata."""
    data = build_account_register(account, filters=filters, page=1, limit=1, paginate=False)
    rows: list[list] = [
        [
            row.get("entry_date"),
            row.get("transaction_type"),
            row.get("recorded_at"),
            row.get("name"),
            row.get("memo"),
            row.get("category_label"),
            row.get("product_service_label"),
            row.get("debit"),
            row.get("credit"),
            row.get("amount"),
            row.get("balance"),
            row.get("source"),
        ]
        for row in data["results"]
    ]
    meta = {
        "account_code": account.code,
        "account_name": account.name,
        "starting_balance": data["starting_balance"],
        "ending_balance": data["ending_balance"],
        "date_from": filters.get("date_from") or "",
        "date_to": filters.get("date_to") or "",
    }
    return REGISTER_EXPORT_HEADERS, rows, meta


def export_register_csv(account: BankAccount, filters: dict) -> str:
    from core.export_services import build_csv_text

    headers, rows, meta = build_register_export_tables(account, filters)
    preamble = [
        ["Account", f"{meta['account_code']} {meta['account_name']}"],
        ["Starting Balance", meta["starting_balance"]],
    ]
    if meta["date_from"] or meta["date_to"]:
        preamble.append(["Period", f"{meta['date_from']} — {meta['date_to']}"])
    body = preamble + [headers] + rows + [["Ending Balance", meta["ending_balance"]]]
    return build_csv_text([], body)


def export_register_xlsx(account: BankAccount, filters: dict) -> bytes:
    from core.export_services import build_xlsx_bytes

    headers, rows, meta = build_register_export_tables(account, filters)
    sheet_rows: list[list] = [
        ["Account", f"{meta['account_code']} {meta['account_name']}"],
        ["Starting Balance", meta["starting_balance"]],
    ]
    if meta["date_from"] or meta["date_to"]:
        sheet_rows.append(["Period", f"{meta['date_from']} — {meta['date_to']}"])
    sheet_rows.append([])
    sheet_rows.append(headers)
    sheet_rows.extend(rows)
    sheet_rows.append(["Ending Balance", meta["ending_balance"]])
    return build_xlsx_bytes([], sheet_rows)


def export_register_pdf(account: BankAccount, filters: dict) -> bytes:
    from django.conf import settings

    from core.report_pdf_builder import build_register_pdf_bytes

    headers, rows, meta = build_register_export_tables(account, filters)
    period = ""
    if meta["date_from"] or meta["date_to"]:
        period = f"{meta['date_from']} — {meta['date_to']}"
    return build_register_pdf_bytes(
        account_code=str(meta["account_code"]),
        account_name=str(meta["account_name"]),
        period=period,
        starting_balance=str(meta["starting_balance"]),
        ending_balance=str(meta["ending_balance"]),
        headers=headers,
        rows=rows,
        company=getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
    )


def seed_bank_defaults() -> None:
    from core.models import Currency

    if not BankTransactionType.objects.filter(name="Payment").exists():
        BankTransactionType.objects.create(name="Payment", kind=TRANSACTION_KIND_PAYMENT, is_active=True)
    if not BankTransactionType.objects.filter(name="Expense").exists():
        BankTransactionType.objects.create(name="Expense", kind=TRANSACTION_KIND_EXPENSE, is_active=True)
    if not BankTransactionType.objects.filter(name="Journal Entry").exists():
        BankTransactionType.objects.create(name="Journal Entry", kind=TRANSACTION_KIND_OTHER, is_active=True)
    if not BankTransactionType.objects.filter(name="Transfer").exists():
        BankTransactionType.objects.create(name="Transfer", kind=TRANSACTION_KIND_OTHER, is_active=True)
    if not BankTransactionType.objects.filter(name="Bill Payment").exists():
        BankTransactionType.objects.create(name="Bill Payment", kind=TRANSACTION_KIND_PAYMENT, is_active=True)

    egp = Currency.objects.filter(code="EGP").first()
    if not egp:
        return

    existing = BankAccount.objects.filter(code="11107").first()
    if existing:
        if not existing.receptionist_register:
            existing.receptionist_register = True
            existing.save(update_fields=["receptionist_register"])
        return

    payment_acct = ExpensePaymentAccount.objects.filter(code="11107").first()
    name = payment_acct.name if payment_acct else "Units Rental Revenue"
    currency = payment_acct.currency if payment_acct else egp

    BankAccount.objects.create(
        code="11107",
        name=name,
        account_type="cash_and_equivalents",
        detail_type="cash_on_hand",
        currency=currency,
        starting_balance=Decimal("0"),
        receptionist_register=True,
        is_active=True,
    )
