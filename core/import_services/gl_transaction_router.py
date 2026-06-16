"""Route General Ledger bank-section rows to linked accounting documents."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from core.accounting_docs_services import create_journal_entry, create_transfer, import_bill_payment_from_qb
from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.expense_services import create_expense
from core.import_services.account_resolve import resolve_bank_account, resolve_split_account
from core.import_services.base import normalize_header
from core.invoice_services import create_invoice_payment, list_open_invoices
from core.models import BankAccount, BankTransfer, BillPayment, Expense, InvoicePayment, JournalEntry, Supplier

BANK_ACCOUNT_TYPES = frozenset({"cash_and_equivalents", "credit_card", "bank"})
_QB_GL_MEMO_TAG = "[QB:GL:"


@dataclass
class RouteResult:
    status: str
    document_type: str | None = None
    document_id: int | None = None
    message: str | None = None


def is_bank_cash_account(account: BankAccount | None) -> bool:
    if not account:
        return False
    return account.account_type in BANK_ACCOUNT_TYPES


def is_beginning_balance_type(tx_type: str) -> bool:
    return normalize_header(tx_type or "") in {"beginning_balance", "opening_balance"}


def is_skippable_tx_type(tx_type: str) -> bool:
    norm = normalize_header(tx_type or "")
    if norm in {"total", "grand_total"}:
        return True
    if norm.startswith("total_for"):
        return True
    return is_beginning_balance_type(tx_type)


def is_general_ledger(options: dict[str, Any]) -> bool:
    if options.get("is_general_ledger") is True:
        return True
    filename = str(options.get("import_filename") or "").lower()
    return "general ledger" in filename


def effective_gl_options(options: dict[str, Any]) -> dict[str, Any]:
    if not is_general_ledger(options):
        return options
    merged = dict(options)
    if merged.get("create_linked_documents") is None:
        merged["create_linked_documents"] = True
    if merged.get("strict_balance_check") is None:
        merged["strict_balance_check"] = True
    if merged.get("bank_sections_only") is None:
        merged["bank_sections_only"] = True
    return merged


def build_idempotency_key(
    *,
    bank_code: str,
    entry_date: str,
    tx_type: str,
    number: str,
    amount: str,
    side: str,
) -> str:
    raw = f"{bank_code}|{entry_date}|{tx_type}|{number}|{amount}|{side}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (tx_type or "TX")[:24]).strip("-") or "TX"
    return f"QB-GL-{bank_code}-{entry_date}-{slug}-{digest}"


def qb_gl_memo_marker(key: str) -> str:
    return f"{_QB_GL_MEMO_TAG}{key}]"


def append_qb_gl_memo(memo: str, key: str) -> str:
    marker = qb_gl_memo_marker(key)
    base = (memo or "").strip()
    if marker in base:
        return base[:5000]
    combined = f"{base} {marker}".strip() if base else marker
    return combined[:5000]


_GL_MEMO_KEY_PATTERN = re.compile(r"\[QB:GL:([^\]]+)\]")


def prefetch_gl_import_duplicate_keys() -> frozenset[str]:
    """Load all QB GL idempotency keys already stored on linked documents (one pass per table)."""
    keys: set[str] = set()
    marker = _QB_GL_MEMO_TAG
    for model in (Expense, JournalEntry, BillPayment, InvoicePayment, BankTransfer):
        for memo in model.objects.filter(memo__icontains=marker).values_list("memo", flat=True).iterator(chunk_size=500):
            for match in _GL_MEMO_KEY_PATTERN.finditer(memo):
                keys.add(match.group(1))
    return frozenset(keys)


def is_gl_import_duplicate(key: str, *, known_keys: frozenset[str] | set[str] | None = None) -> bool:
    if not key:
        return False
    if known_keys is not None:
        return key in known_keys
    marker = qb_gl_memo_marker(key)
    if Expense.objects.filter(memo__icontains=marker).exists():
        return True
    if JournalEntry.objects.filter(memo__icontains=marker).exists():
        return True
    if BillPayment.objects.filter(memo__icontains=marker).exists():
        return True
    if InvoicePayment.objects.filter(memo__icontains=marker).exists():
        return True
    if BankTransfer.objects.filter(memo__icontains=marker).exists():
        return True
    return False


def resolve_supplier(name: str, supplier_col: str) -> Supplier | None:
    for label in (supplier_col, name):
        text = (label or "").strip()
        if not text:
            continue
        row = Supplier.objects.filter(display_name__iexact=text).first()
        if row:
            return row
        row = Supplier.objects.filter(company_name__iexact=text).first()
        if row:
            return row
    return None


def preview_route(row: dict[str, Any], *, known_keys: frozenset[str] | set[str] | None = None) -> dict[str, Any]:
    tx_type = str(row.get("transaction_type") or "")
    if is_beginning_balance_type(tx_type):
        return {
            "target_document": "skip",
            "linked_summary": "Beginning Balance (validation only)",
            "idempotency_key": "",
        }
    if is_skippable_tx_type(tx_type):
        return {"target_document": "skip", "linked_summary": "Skipped footer row", "idempotency_key": ""}

    bank_code = str(row.get("bank_account_code") or "")
    key = build_idempotency_key(
        bank_code=bank_code,
        entry_date=str(row.get("entry_date") or ""),
        tx_type=tx_type,
        number=str(row.get("num") or row.get("number") or ""),
        amount=str(row.get("amount") or ""),
        side=str(row.get("side") or ""),
    )
    if is_gl_import_duplicate(key, known_keys=known_keys):
        return {
            "target_document": "skip",
            "linked_summary": "Already imported (idempotency)",
            "idempotency_key": key,
        }

    norm = normalize_header(tx_type)
    if norm == "expense":
        target, summary = "expense", "Expense → Expenses page + register"
    elif norm == "journal_entry":
        target, summary = "journal_entry", "Journal Entry → Journals page + register"
    elif norm in {"bill_payment_cheque", "bill_payment"} or "bill payment" in (tx_type or "").lower():
        target, summary = "bill_payment", "Bill Payment → Bills page + register"
    elif norm == "payment":
        target, summary = "invoice_payment", "Payment → Receive Payment + register"
    elif norm == "deposit":
        target, summary = "invoice_payment", "Deposit → Receive Payment + register"
    elif norm == "transfer":
        target, summary = "transfer", "Transfer → Transfers page + register"
    elif norm == "exchange_gain_or_loss":
        target, summary = "skip", "Exchange gain/loss skipped"
    elif norm == "bill":
        target, summary = "skip", "Bill on cash — use Supplier transactions import"
    else:
        target, summary = "register_only", f"Simple register row for {tx_type}"

    return {"target_document": target, "linked_summary": summary, "idempotency_key": key}


LINKED_DOCUMENT_TARGETS = frozenset(
    {"expense", "journal_entry", "bill_payment", "invoice_payment", "transfer"}
)


def is_register_historical_import(options: dict[str, Any] | None) -> bool:
    """True when import is scoped to a single bank register page (historical backfill)."""
    if not options:
        return False
    return options.get("bank_account_id") is not None


def allows_register_only_receipt(tx_type: str, options: dict[str, Any] | None = None) -> bool:
    """Payment/Deposit on a register page import may become simple register rows (not invoice payments)."""
    if not is_register_historical_import(options):
        return False
    norm = normalize_header(tx_type)
    return norm in {"payment", "deposit"}


def requires_linked_document(tx_type: str, options: dict[str, Any] | None = None) -> bool:
    """Return True when transaction type must not be imported as register-only."""
    if allows_register_only_receipt(tx_type, options):
        return False
    meta = preview_route(
        {
            "transaction_type": tx_type,
            "bank_account_code": "",
            "entry_date": "2000-01-01",
            "amount": "1",
            "side": "debit",
            "num": "",
        }
    )
    return meta.get("target_document") in LINKED_DOCUMENT_TARGETS


def _resolve_row_split(row: dict[str, Any]) -> tuple[BankAccount | None, str | None]:
    """Prefer preview-resolved split_account_id; fall back to label resolution."""
    split_id = row.get("split_account_id")
    if split_id:
        account = BankAccount.objects.filter(pk=int(split_id)).first()
        if account:
            return account, None
    split_label = str(row.get("split_account_raw") or row.get("split_account") or "")
    return resolve_split_account(split_label)


def route_gl_row(row: dict[str, Any], user, *, known_keys: frozenset[str] | set[str] | None = None) -> RouteResult:
    preview_meta = preview_route(row, known_keys=known_keys)
    target = preview_meta["target_document"]
    key = preview_meta.get("idempotency_key") or ""

    if target == "skip":
        return RouteResult(status="skipped", document_type=target, message=preview_meta.get("linked_summary"))

    if row.get("errors"):
        return RouteResult(status="error", message="; ".join(row["errors"]))

    bank_account_id = row.get("bank_account_id")
    bank_account = resolve_bank_account(str(row.get("section_account") or row.get("bank_account_code") or ""))
    if not bank_account and bank_account_id:
        bank_account = BankAccount.objects.filter(pk=int(bank_account_id)).first()
    if not bank_account:
        return RouteResult(status="error", message="Bank account not found.")

    try:
        entry_date = date.fromisoformat(str(row.get("entry_date") or "")[:10])
    except ValueError:
        return RouteResult(status="error", message="Invalid entry date.")

    side = str(row.get("side") or SIDE_DEBIT)
    amount = Decimal(str(row.get("amount") or "0"))
    if amount <= 0:
        return RouteResult(status="error", message="Amount must be positive.")

    split_label = str(row.get("split_account_raw") or row.get("split_account") or "")
    split_account, _ = _resolve_row_split(row)
    memo = str(row.get("memo") or "")
    name = str(row.get("entry_name") or "")
    tx_type = str(row.get("transaction_type") or "")
    number = str(row.get("num") or row.get("number") or "")

    if target == "register_only":
        return RouteResult(status="error", message=f"No linked document route for transaction type: {tx_type}")

    try:
        if target == "expense":
            if not split_account:
                return RouteResult(status="error", message=f"Split account required for expense: {split_label}")
            detail = create_expense(
                {
                    "payment_account_id": bank_account.id,
                    "payment_date": entry_date,
                    "currency_id": bank_account.currency_id,
                    "memo": append_qb_gl_memo(memo or name, key),
                    "lines": [
                        {
                            "chart_account_id": split_account.id,
                            "description": name or memo or "GL Expense",
                            "amount": str(amount),
                        }
                    ],
                },
                user,
            )
            return RouteResult(status="created", document_type="expense", document_id=detail.get("id"))

        if target == "journal_entry":
            if not split_account:
                return RouteResult(status="error", message=f"Split account required for journal: {split_label}")
            bank_debit = str(amount) if side == SIDE_DEBIT else "0"
            bank_credit = str(amount) if side == SIDE_CREDIT else "0"
            split_debit = str(amount) if side == SIDE_CREDIT else "0"
            split_credit = str(amount) if side == SIDE_DEBIT else "0"
            detail = create_journal_entry(
                {
                    "journal_date": entry_date,
                    "currency_id": bank_account.currency_id,
                    "memo": append_qb_gl_memo(memo or name, key),
                    "post": True,
                    "lines": [
                        {
                            "bank_account_id": bank_account.id,
                            "debit": bank_debit,
                            "credit": bank_credit,
                            "description": memo or name,
                        },
                        {
                            "bank_account_id": split_account.id,
                            "debit": split_debit,
                            "credit": split_credit,
                            "description": memo or name,
                        },
                    ],
                },
                user,
            )
            return RouteResult(status="created", document_type="journal_entry", document_id=detail.get("id"))

        if target == "bill_payment":
            supplier = resolve_supplier(name, str(row.get("supplier") or ""))
            if not supplier:
                return RouteResult(status="error", message=f"Supplier not found for bill payment: {name}")
            result = import_bill_payment_from_qb(
                supplier=supplier,
                payment_date=entry_date,
                signed_amount=amount if side == SIDE_CREDIT else -amount,
                payment_account_id=bank_account.id,
                currency_id=bank_account.currency_id,
                bill_no=number,
                memo=append_qb_gl_memo(memo, key),
                idempotency_key=key,
                user=user,
            )
            if result is None:
                return RouteResult(status="skipped", document_type="bill_payment", message="Duplicate or zero payment")
            return RouteResult(status="created", document_type="bill_payment", document_id=result.get("id"))

        if target == "invoice_payment":
            customer_label = name.replace("Cash customer EGP:", "").strip() if name else ""
            open_invoices = list_open_invoices(
                filters={"customer_unit_label": customer_label or None},
                page=1,
                limit=100,
            ).get("results", [])
            remaining = amount
            payment_lines: list[dict[str, str]] = []
            for invoice in open_invoices:
                if remaining <= 0:
                    break
                open_balance = Decimal(str(invoice.get("open_balance") or "0"))
                if open_balance <= 0:
                    continue
                applied = min(remaining, open_balance)
                if applied <= 0:
                    continue
                payment_lines.append(
                    {
                        "invoice_id": invoice["id"],
                        "payment_amount": str(applied),
                        "credit_applied": "0",
                    }
                )
                remaining = remaining - applied
            detail = create_invoice_payment(
                {
                    "customer_unit_label": customer_label[:255],
                    "payment_date": entry_date,
                    "deposit_account_id": bank_account.id,
                    "amount_received": str(amount),
                    "currency_id": bank_account.currency_id,
                    "memo": append_qb_gl_memo(memo or name, key),
                    "lines": payment_lines,
                },
                user,
            )
            return RouteResult(status="created", document_type="invoice_payment", document_id=detail.get("id"))

        if target == "transfer":
            if not split_account or not is_bank_cash_account(split_account):
                return RouteResult(status="error", message=f"Transfer requires bank split account: {split_label}")
            if side == SIDE_DEBIT:
                from_id, to_id = split_account.id, bank_account.id
            else:
                from_id, to_id = bank_account.id, split_account.id
            detail = create_transfer(
                {
                    "from_account_id": from_id,
                    "to_account_id": to_id,
                    "transfer_date": entry_date,
                    "amount": str(amount),
                    "currency_id": bank_account.currency_id,
                    "memo": append_qb_gl_memo(memo or name, key),
                },
                user,
            )
            return RouteResult(status="created", document_type="transfer", document_id=detail.get("id"))
    except ValueError as exc:
        return RouteResult(status="error", message=str(exc))

    return RouteResult(status="error", message=f"Unhandled route target: {target}")
