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
from core.models import BankAccount, BankRegisterEntry, BankTransfer, BillPayment, Expense, InvoicePayment, JournalEntry, Supplier

BANK_ACCOUNT_TYPES = frozenset({"cash_and_equivalents", "credit_card", "bank"})
_QB_GL_MEMO_TAG = "[QB:GL:"
_LINKED_DOC_MODELS = (Expense, JournalEntry, BillPayment, InvoicePayment, BankTransfer)
_REGISTER_SOURCE_BY_DOC = {
    "expense": BankRegisterEntry.SOURCE_EXPENSE,
    "journal_entry": BankRegisterEntry.SOURCE_JOURNAL,
    "bill_payment": BankRegisterEntry.SOURCE_BILL_PAYMENT,
    "invoice_payment": BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
    "transfer": BankRegisterEntry.SOURCE_TRANSFER,
}


@dataclass
class RouteResult:
    status: str
    document_type: str | None = None
    document_id: int | None = None
    message: str | None = None


@dataclass
class GlImportMatch:
    key: str
    match_kind: str
    document_type: str
    document_id: int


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
    if merged.get("update_existing") is None:
        merged["update_existing"] = True
    if merged.get("skip_duplicates") is None:
        merged["skip_duplicates"] = False
    return merged


def build_legacy_idempotency_key(
    *,
    bank_code: str,
    entry_date: str,
    tx_type: str,
    number: str,
    amount: str,
    side: str,
) -> str:
    """Legacy weak key (pre full-fingerprint) kept for backward-compatible lookup."""
    raw = f"{bank_code}|{entry_date}|{tx_type}|{number}|{amount}|{side}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (tx_type or "TX")[:24]).strip("-") or "TX"
    return f"QB-GL-{bank_code}-{entry_date}-{slug}-{digest}"


def build_gl_row_fingerprint(
    *,
    bank_code: str,
    entry_date: str,
    tx_type: str,
    number: str,
    amount: str,
    side: str,
    entry_name: str = "",
    memo: str = "",
    split_account_raw: str = "",
) -> str:
    """Full row identity for GL upsert (includes name, memo, split)."""
    raw = "|".join(
        [
            bank_code,
            entry_date,
            tx_type,
            number,
            amount,
            side,
            (entry_name or "").strip(),
            (memo or "").strip(),
            (split_account_raw or "").strip(),
        ]
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (tx_type or "TX")[:24]).strip("-") or "TX"
    return f"QB-GL-{bank_code}-{entry_date}-{slug}-{digest}"


def build_gl_row_fingerprint_from_row(row: dict[str, Any]) -> str:
    return build_gl_row_fingerprint(
        bank_code=str(row.get("bank_account_code") or ""),
        entry_date=str(row.get("entry_date") or ""),
        tx_type=str(row.get("transaction_type") or ""),
        number=str(row.get("num") or row.get("number") or ""),
        amount=str(row.get("amount") or ""),
        side=str(row.get("side") or ""),
        entry_name=str(row.get("entry_name") or ""),
        memo=str(row.get("memo") or ""),
        split_account_raw=str(row.get("split_account_raw") or row.get("split_account") or ""),
    )


def build_idempotency_key(
    *,
    bank_code: str,
    entry_date: str,
    tx_type: str,
    number: str,
    amount: str,
    side: str,
    entry_name: str = "",
    memo: str = "",
    split_account_raw: str = "",
) -> str:
    """Build full GL fingerprint (alias used by import pipeline)."""
    return build_gl_row_fingerprint(
        bank_code=bank_code,
        entry_date=entry_date,
        tx_type=tx_type,
        number=number,
        amount=amount,
        side=side,
        entry_name=entry_name,
        memo=memo,
        split_account_raw=split_account_raw,
    )


def qb_gl_memo_marker(key: str) -> str:
    return f"{_QB_GL_MEMO_TAG}{key}]"


def append_qb_gl_memo(memo: str, key: str) -> str:
    marker = qb_gl_memo_marker(key)
    base = (memo or "").strip()
    if marker in base:
        return base[:5000]
    combined = f"{base} {marker}".strip() if base else marker
    return combined[:5000]


def _strip_gl_markers(text: str) -> str:
    return _GL_MEMO_KEY_PATTERN.sub("", text or "").strip()


_GL_MEMO_KEY_PATTERN = re.compile(r"\[QB:GL:([^\]]+)\]")


def prefetch_gl_import_duplicate_keys() -> frozenset[str]:
    """Load all QB GL idempotency keys already stored on linked documents (one pass per table)."""
    keys: set[str] = set()
    marker = _QB_GL_MEMO_TAG
    for model in _LINKED_DOC_MODELS:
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
    for model in _LINKED_DOC_MODELS:
        if model.objects.filter(memo__icontains=marker).exists():
            return True
    return False


def _document_type_for_model(model) -> str:
    return {
        Expense: "expense",
        JournalEntry: "journal_entry",
        BillPayment: "bill_payment",
        InvoicePayment: "invoice_payment",
        BankTransfer: "transfer",
    }[model]


def _find_document_by_marker(key: str) -> tuple[str, int, str] | None:
    marker = qb_gl_memo_marker(key)
    for model in _LINKED_DOC_MODELS:
        row = model.objects.filter(memo__icontains=marker).only("id", "memo").first()
        if row:
            return _document_type_for_model(model), row.id, row.memo or ""
    return None


def _row_matches_stored_memo(row: dict[str, Any], stored_memo: str) -> bool:
    """True when CSV row text matches an existing GL-linked document (legacy key disambiguation)."""
    row_text = " ".join(
        part
        for part in (
            str(row.get("entry_name") or "").strip(),
            str(row.get("memo") or "").strip(),
        )
        if part
    ).strip()
    stored_clean = _strip_gl_markers(stored_memo)
    if not row_text:
        return True
    if row_text.lower() in stored_clean.lower():
        return True
    if stored_clean.lower() in row_text.lower():
        return True
    return False


def find_gl_import_match(
    row: dict[str, Any],
    *,
    known_keys: frozenset[str] | set[str] | None = None,
) -> GlImportMatch | None:
    """Resolve an existing linked document for upsert, using full fingerprint then legacy key."""
    full_key = build_gl_row_fingerprint_from_row(row)
    if is_gl_import_duplicate(full_key, known_keys=known_keys):
        found = _find_document_by_marker(full_key)
        if found:
            doc_type, doc_id, _ = found
            return GlImportMatch(key=full_key, match_kind="exact", document_type=doc_type, document_id=doc_id)

    legacy_key = build_legacy_idempotency_key(
        bank_code=str(row.get("bank_account_code") or ""),
        entry_date=str(row.get("entry_date") or ""),
        tx_type=str(row.get("transaction_type") or ""),
        number=str(row.get("num") or row.get("number") or ""),
        amount=str(row.get("amount") or ""),
        side=str(row.get("side") or ""),
    )
    if legacy_key == full_key or not is_gl_import_duplicate(legacy_key, known_keys=known_keys):
        return None
    found = _find_document_by_marker(legacy_key)
    if not found:
        return None
    doc_type, doc_id, stored_memo = found
    if not _row_matches_stored_memo(row, stored_memo):
        return None
    return GlImportMatch(key=legacy_key, match_kind="legacy", document_type=doc_type, document_id=doc_id)


def update_gl_import_metadata(row: dict[str, Any], match: GlImportMatch, user) -> RouteResult:
    """Refresh memo/display fields on an existing linked document without reposting amounts."""
    full_key = build_gl_row_fingerprint_from_row(row)
    memo_text = str(row.get("memo") or "")
    name = str(row.get("entry_name") or "")
    display_memo = append_qb_gl_memo(memo_text or name, full_key)

    model_map = {
        "expense": Expense,
        "journal_entry": JournalEntry,
        "bill_payment": BillPayment,
        "invoice_payment": InvoicePayment,
        "transfer": BankTransfer,
    }
    model = model_map.get(match.document_type)
    if not model:
        return RouteResult(status="error", message=f"Unknown document type: {match.document_type}")

    doc = model.objects.filter(pk=match.document_id).first()
    if not doc:
        return RouteResult(status="error", message="Matched document not found.")

    doc.memo = display_memo[:5000]
    if hasattr(doc, "updated_by"):
        doc.updated_by = user
    doc.save(update_fields=["memo"] + (["updated_by"] if hasattr(doc, "updated_by") else []))

    source_type = _REGISTER_SOURCE_BY_DOC.get(match.document_type)
    if source_type:
        register = BankRegisterEntry.objects.filter(source_type=source_type, source_id=doc.id).first()
        if register:
            register.memo = (memo_text or name)[:5000]
            register.entry_name = name[:500]
            register.save(update_fields=["memo", "entry_name"])

    return RouteResult(
        status="updated",
        document_type=match.document_type,
        document_id=match.document_id,
        message="Updated existing GL import metadata",
    )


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


def preview_route(
    row: dict[str, Any],
    *,
    known_keys: frozenset[str] | set[str] | None = None,
    update_existing: bool = True,
    skip_duplicates: bool = False,
) -> dict[str, Any]:
    tx_type = str(row.get("transaction_type") or "")
    if is_beginning_balance_type(tx_type):
        return {
            "target_document": "skip",
            "linked_summary": "Beginning Balance (validation only)",
            "idempotency_key": "",
            "match_action": "skip",
        }
    if is_skippable_tx_type(tx_type):
        return {
            "target_document": "skip",
            "linked_summary": "Skipped footer row",
            "idempotency_key": "",
            "match_action": "skip",
        }

    key = build_gl_row_fingerprint_from_row(row)
    match = find_gl_import_match(row, known_keys=known_keys)
    if match:
        if update_existing:
            route_meta = _route_target_for_type(tx_type)
            return {
                **route_meta,
                "idempotency_key": key,
                "match_action": "update",
                "matched_document_id": match.document_id,
                "linked_summary": f"Will update existing {match.document_type.replace('_', ' ')}",
            }
        if skip_duplicates:
            return {
                "target_document": "skip",
                "linked_summary": "Already imported (exact match)",
                "idempotency_key": key,
                "match_action": "skip",
                "skip_reason": "already_exists",
            }

    route_meta = _route_target_for_type(tx_type)
    return {**route_meta, "idempotency_key": key, "match_action": "create"}


def _route_target_for_type(tx_type: str) -> dict[str, str]:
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
    return {"target_document": target, "linked_summary": summary}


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
        },
        update_existing=False,
        skip_duplicates=False,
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


def route_gl_row(
    row: dict[str, Any],
    user,
    *,
    known_keys: frozenset[str] | set[str] | None = None,
    update_existing: bool = True,
    skip_duplicates: bool = False,
) -> RouteResult:
    preview_meta = preview_route(
        row,
        known_keys=known_keys,
        update_existing=update_existing,
        skip_duplicates=skip_duplicates,
    )
    target = preview_meta["target_document"]
    key = preview_meta.get("idempotency_key") or ""
    match_action = preview_meta.get("match_action") or "create"

    if target == "skip":
        return RouteResult(status="skipped", document_type=target, message=preview_meta.get("linked_summary"))

    if row.get("errors"):
        return RouteResult(status="error", message="; ".join(row["errors"]))

    if match_action == "update":
        match = find_gl_import_match(row, known_keys=known_keys)
        if match:
            return update_gl_import_metadata(row, match, user)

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
