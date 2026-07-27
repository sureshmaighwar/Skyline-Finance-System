"""Route General Ledger bank-section rows to linked accounting documents."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from core.accounting_docs_services import create_bill, create_journal_entry, create_transfer, import_bill_payment_from_qb, resolve_bill_due_date
from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.expense_services import create_expense
from core.import_services.account_resolve import resolve_bank_account, resolve_split_account
from core.import_services.base import normalize_header
from core.import_services.import_dedup import (
    _quantize_amount,
    is_gl_duplicate_of_supplier_transaction,
    is_gl_duplicate_vendor_credit,
)
from core.invoice_services import create_invoice, create_invoice_payment, list_open_invoices
from django.db.models import Q

from core.models import BankAccount, BankRegisterEntry, BankTransfer, Bill, BillPayment, Expense, Invoice, InvoicePayment, JournalEntry, Supplier
from core.register_metadata import register_create_kwargs_from_import_row, sync_register_import_metadata

BANK_ACCOUNT_TYPES = frozenset({"cash_and_equivalents", "credit_card", "bank"})
_QB_GL_MEMO_TAG = "[QB:GL:"
_LINKED_DOC_MODELS = (Expense, JournalEntry, Bill, BillPayment, Invoice, InvoicePayment, BankTransfer)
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


def is_ap_section_account(account: BankAccount | None) -> bool:
    """QuickBooks GL AP subledger sections (21100 EGP, 21101 USD)."""
    if not account:
        return False
    if account.account_type == "accounts_payable":
        return True
    code = (account.code or "").strip()
    name = (account.name or "").lower()
    return code.startswith("2110") or "accounts payable" in name


def is_expense_mirror_section(account: BankAccount | None) -> bool:
    """Expense/cost mirror sections that duplicate AP bill rows."""
    if not account:
        return False
    if account.account_type in {"cost_of_sales", "expenses", "other_expense", "other_income"}:
        return True
    code = (account.code or "").strip()
    return code.startswith("51") or code.startswith("61")


def is_ap_bill_source_row(tx_type: str, distribution_account: str) -> bool:
    """True when a GL row should create a Bill document (AP leg only)."""
    if normalize_header(tx_type or "") != "bill":
        return False
    return "accounts payable" in (distribution_account or "").lower()


def _is_ap_section_label(section: str) -> bool:
    text = (section or "").lower()
    code_match = re.match(r"^(\d{4,5})\b", section or "")
    if code_match and code_match.group(1).startswith("2110"):
        return True
    return "accounts payable" in text


def _is_bank_section_label(section: str) -> bool:
    if not section:
        return False
    if _is_ap_section_label(section):
        return False
    return bool(re.match(r"^11\d{3}\b", section.strip()))


def is_ap_payment_source_row(
    tx_type: str,
    *,
    sheet_name: str = "",
    split_label: str = "",
    distribution: str = "",
) -> bool:
    """True when a GL row should create or apply a BillPayment (matches workbook AP simulator)."""
    norm = normalize_header(tx_type or "")
    is_payment_type = norm in {"bill_payment", "bill_payment_cheque", "cheque"} or "bill payment" in (tx_type or "").lower()
    if not is_payment_type:
        return False
    if _is_bank_section_label(sheet_name) or _is_ap_section_label(sheet_name):
        return True
    return "accounts payable" in (split_label or distribution or "").lower()


def _bill_register_only_meta() -> dict[str, str]:
    return {
        "target_document": "skip",
        "linked_summary": "Bill mirror row (register only; AP distribution required)",
        "match_action": "skip",
        "skip_reason": "bill_ap_distribution_required",
    }


def resolve_transfer_target(
    split_account: BankAccount | None,
    split_raw: str,
    options: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Map QuickBooks Transfer rows to transfer, journal entry, or register-only."""
    label = (split_raw or "").strip()
    if not label:
        if is_register_historical_import(options):
            return {
                "target_document": "register_only",
                "linked_summary": "Transfer → register history row (no split)",
            }
        return {
            "target_document": "error",
            "linked_summary": "Transfer row needs Split column mapped to the other bank/cash account",
            "error_message": (
                "Transfer row needs Split column mapped to the other bank/cash account "
                "(e.g. 11102 Cash on hand USD)."
            ),
        }
    if not split_account:
        return {
            "target_document": "error",
            "linked_summary": f"Transfer split account not found: {split_raw}",
            "error_message": f"Transfer split account not found: {split_raw}",
        }
    if is_bank_cash_account(split_account):
        return {
            "target_document": "transfer",
            "linked_summary": "Transfer → Transfers page + register",
        }
    return {
        "target_document": "journal_entry",
        "linked_summary": (
            f"Transfer → Journal Entry ({split_account.code} {split_account.name})"
        ),
    }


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
    if merged.get("import_ap_sections") is None:
        merged["import_ap_sections"] = True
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


REGISTER_ROW_FINGERPRINT_PREFIX = "QB-REG-"


def build_register_row_fingerprint(row: dict[str, Any]) -> str:
    """Full-row identity for register-page imports (every mapped column).

    Namespaced ``QB-REG-`` so it never collides with the GL ``QB-GL-`` keys. Used
    only to skip an exact re-import of the same register file: any new or changed
    column yields a different fingerprint, so the row is created as a new
    transaction. Register imports never dedup against GL data.
    """
    parts = [
        str(row.get("bank_account_code") or ""),
        str(row.get("entry_date") or ""),
        str(row.get("transaction_type") or ""),
        str(row.get("num") or row.get("number") or ""),
        str(row.get("entry_name") or "").strip(),
        str(row.get("memo") or "").strip(),
        str(row.get("split_account_raw") or row.get("split_account") or "").strip(),
        str(row.get("product_service") or "").strip(),
        str(row.get("amount") or ""),
        str(row.get("side") or ""),
        str(row.get("recorded_at") or "").strip(),
        str(row.get("supplier") or "").strip(),
        str(row.get("customer") or "").strip(),
        str(row.get("unit") or "").strip(),
        str(row.get("project") or "").strip(),
        str(row.get("quantity") or "").strip(),
        str(row.get("rate") or "").strip(),
    ]
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:24]
    date_slug = re.sub(r"[^0-9]", "", str(row.get("entry_date") or ""))[:8] or "0"
    return f"{REGISTER_ROW_FINGERPRINT_PREFIX}{date_slug}-{digest}"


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
_QB_IMPORT_PAYMENT_KEY_RE = re.compile(r"QuickBooks import:\s*(\S+)")


def _extract_gl_keys_from_memo(memo: str) -> set[str]:
    return {match.group(1) for match in _GL_MEMO_KEY_PATTERN.finditer(memo or "")}


def _bill_blocks_gl_fingerprint(bill: Bill) -> bool:
    """True when an existing bill should block re-import of the same GL fingerprint."""
    return Decimal(str(bill.balance_due or "0")) > 0


_OPEN_BILL_AMOUNT_TOLERANCE = Decimal("0.01")


def _open_bill_amount_matches(balance_due: Decimal, target: Decimal) -> bool:
    from core.accounting_docs_services import _quantize

    return abs(_quantize(balance_due) - _quantize(target)) <= _OPEN_BILL_AMOUNT_TOLERANCE


def prefetch_open_bill_identity_keys() -> frozenset[str]:
    """Open-bill identity keys (supplier|date|amount) for GL backfill duplicate guard."""
    keys: set[str] = set()
    for supplier_id, bill_date, balance_due in (
        Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        )
        .values_list("supplier_id", "bill_date", "balance_due")
        .iterator(chunk_size=500)
    ):
        if not supplier_id or not bill_date:
            continue
        amount = Decimal(str(balance_due or "0")).quantize(Decimal("0.01"))
        keys.add(f"{supplier_id}|{bill_date.isoformat()}|{amount}")
    return frozenset(keys)


def open_bill_identity_key(*, supplier_id: int, bill_date: date, amount: Decimal) -> str:
    return f"{supplier_id}|{bill_date.isoformat()}|{amount.quantize(Decimal('0.01'))}"


def find_matching_open_bill(
    *,
    supplier_id: int,
    bill_date: date,
    amount: Decimal,
    fingerprint_key: str = "",
    exclude_bill_id: int | None = None,
) -> Bill | None:
    """Return an open bill matching supplier + bill date + open balance amount."""
    _ = fingerprint_key
    qs = Bill.objects.filter(
        supplier_id=supplier_id,
        bill_date=bill_date,
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
    )
    if exclude_bill_id:
        qs = qs.exclude(pk=exclude_bill_id)
    for bill in qs.order_by("id"):
        balance = Decimal(str(bill.balance_due or "0"))
        if not _open_bill_amount_matches(balance, amount):
            continue
        return bill
    return None


def find_supplier_bill_for_gl_expense_guard(
    *,
    supplier_id: int,
    bill_date: date,
    amount: Decimal,
) -> Bill | None:
    """Return any bill (open or closed) with matching supplier, date, and total."""
    for bill in Bill.objects.filter(supplier_id=supplier_id, bill_date=bill_date).order_by("id"):
        total = Decimal(str(bill.total or "0"))
        if _open_bill_amount_matches(total, amount):
            return bill
    return None


def link_gl_fingerprint_to_bill(bill: Bill, fingerprint_key: str) -> Bill:
    """Append GL fingerprint marker to bill memo when missing."""
    bill.memo = append_qb_gl_memo(bill.memo or "", fingerprint_key)
    bill.save(update_fields=["memo"])
    return bill


def _allocate_gl_bill_no(*, supplier_id: int, base_no: str, fingerprint_key: str) -> str:
    """Return a supplier-unique bill_no; suffix when the base is already taken."""
    base = (base_no or fingerprint_key)[:45].strip() or fingerprint_key[:45]
    if not Bill.objects.filter(supplier_id=supplier_id, bill_no=base).exists():
        return base[:50]
    digest = hashlib.sha256(fingerprint_key.encode("utf-8")).hexdigest()[:6]
    candidate = f"{base}-{digest}"[:50]
    suffix = 2
    while Bill.objects.filter(supplier_id=supplier_id, bill_no=candidate).exists():
        candidate = f"{base}-{digest}-{suffix}"[:50]
        suffix += 1
    return candidate


def _register_gl_keys_on_document(
    *,
    memo: str,
    doc_type: str,
    doc_id: int,
    bucket: set[str],
    doc_index: dict[str, tuple[str, int, str]],
    extra_keys: set[str] | None = None,
) -> None:
    """Extract GL fingerprint keys from memo and register first document per key."""
    keys = _extract_gl_keys_from_memo(memo)
    if extra_keys:
        keys.update(extra_keys)
    for key in keys:
        bucket.add(key)
        if key not in doc_index:
            doc_index[key] = (doc_type, doc_id, memo or "")


def _prefetch_gl_import_catalog() -> tuple[dict[str, frozenset[str]], dict[str, tuple[str, int, str]]]:
    """One DB pass per linked-doc table: keys by type + key→document index for bulk preview."""
    buckets: dict[str, set[str]] = {}
    doc_index: dict[str, tuple[str, int, str]] = {}
    marker = _QB_GL_MEMO_TAG
    for model in _LINKED_DOC_MODELS:
        doc_type = _document_type_for_model(model)
        bucket = buckets.setdefault(doc_type, set())
        if model is Bill:
            for bill_id, memo, balance_due in (
                Bill.objects.filter(memo__icontains=marker)
                .values_list("id", "memo", "balance_due")
                .iterator(chunk_size=500)
            ):
                if Decimal(str(balance_due or "0")) <= 0:
                    continue
                _register_gl_keys_on_document(
                    memo=memo,
                    doc_type=doc_type,
                    doc_id=bill_id,
                    bucket=bucket,
                    doc_index=doc_index,
                )
            continue
        if model is BillPayment:
            for pay_id, memo in (
                BillPayment.objects.filter(Q(memo__icontains=marker) | Q(memo__icontains="QuickBooks import:"))
                .values_list("id", "memo")
                .iterator(chunk_size=500)
            ):
                extra = {match.group(1) for match in _QB_IMPORT_PAYMENT_KEY_RE.finditer(memo or "")}
                _register_gl_keys_on_document(
                    memo=memo,
                    doc_type=doc_type,
                    doc_id=pay_id,
                    bucket=bucket,
                    doc_index=doc_index,
                    extra_keys=extra,
                )
            continue
        for doc_id, memo in model.objects.filter(memo__icontains=marker).values_list("id", "memo").iterator(chunk_size=500):
            _register_gl_keys_on_document(
                memo=memo,
                doc_type=doc_type,
                doc_id=doc_id,
                bucket=bucket,
                doc_index=doc_index,
            )
    keys_by_type = {doc_type: frozenset(keys) for doc_type, keys in buckets.items()}
    return keys_by_type, doc_index


def prefetch_gl_import_duplicate_keys() -> frozenset[str]:
    """Load all QB GL idempotency keys already stored on linked documents (one pass per table)."""
    keys, _ = prefetch_gl_import_state()
    return keys


def prefetch_gl_import_state() -> tuple[frozenset[str], dict[str, tuple[str, int, str]]]:
    """Merged duplicate keys + key→(document_type, document_id, memo) index for bulk GL preview."""
    keys_by_type, doc_index = _prefetch_gl_import_catalog()
    merged: set[str] = set()
    for keys in keys_by_type.values():
        merged.update(keys)
    return frozenset(merged), doc_index


def prefetch_gl_import_keys_by_type() -> dict[str, frozenset[str]]:
    """Map linked document type → GL fingerprint keys stored on that model only."""
    keys_by_type, _ = _prefetch_gl_import_catalog()
    return keys_by_type


def is_gl_import_duplicate(key: str, *, known_keys: frozenset[str] | set[str] | None = None) -> bool:
    if not key:
        return False
    if known_keys is not None:
        return key in known_keys
    marker = qb_gl_memo_marker(key)
    bill = Bill.objects.filter(memo__icontains=marker).only("balance_due").first()
    if bill and _bill_blocks_gl_fingerprint(bill):
        return True
    for model in _LINKED_DOC_MODELS:
        if model is Bill:
            continue
        if model.objects.filter(memo__icontains=marker).exists():
            return True
    if BillPayment.objects.filter(memo__icontains=f"QuickBooks import: {key}").exists():
        return True
    return False


def _document_type_for_model(model) -> str:
    return {
        Expense: "expense",
        JournalEntry: "journal_entry",
        Bill: "bill",
        BillPayment: "bill_payment",
        Invoice: "invoice",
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


def _match_from_doc_index(
    key: str,
    doc_index: dict[str, tuple[str, int, str]],
) -> GlImportMatch | None:
    found = doc_index.get(key)
    if not found:
        return None
    doc_type, doc_id, _ = found
    return GlImportMatch(key=key, match_kind="exact", document_type=doc_type, document_id=doc_id)


def find_gl_import_match(
    row: dict[str, Any],
    *,
    known_keys: frozenset[str] | set[str] | None = None,
    doc_index: dict[str, tuple[str, int, str]] | None = None,
) -> GlImportMatch | None:
    """Resolve an existing linked document for upsert, using full fingerprint then legacy key."""
    full_key = build_gl_row_fingerprint_from_row(row)
    if is_gl_import_duplicate(full_key, known_keys=known_keys):
        if doc_index is not None:
            match = _match_from_doc_index(full_key, doc_index)
            if match:
                return match
        else:
            found = _find_document_by_marker(full_key)
            if found:
                doc_type, doc_id, _ = found
                if doc_type == "bill":
                    bill = Bill.objects.filter(pk=doc_id).only("balance_due").first()
                    if bill and not _bill_blocks_gl_fingerprint(bill):
                        found = None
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
    if doc_index is not None:
        found_tuple = doc_index.get(legacy_key)
        if not found_tuple:
            return None
        doc_type, doc_id, stored_memo = found_tuple
    else:
        found = _find_document_by_marker(legacy_key)
        if not found:
            return None
        doc_type, doc_id, stored_memo = found
        if doc_type == "bill":
            bill = Bill.objects.filter(pk=doc_id).only("balance_due").first()
            if bill and not _bill_blocks_gl_fingerprint(bill):
                return None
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
        "invoice": Invoice,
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
            update_fields = ["memo", "entry_name"]
            meta_kwargs = register_create_kwargs_from_import_row(row)
            if meta_kwargs.get("ref_number"):
                register.ref_number = meta_kwargs["ref_number"]
                update_fields.append("ref_number")
            if meta_kwargs.get("unit_label"):
                register.unit_label = meta_kwargs["unit_label"]
                update_fields.append("unit_label")
            if meta_kwargs.get("qb_extra"):
                from core.register_metadata import merge_qb_extra

                register.qb_extra = merge_qb_extra(getattr(register, "qb_extra", None), meta_kwargs["qb_extra"])
                update_fields.append("qb_extra")
            register.save(update_fields=update_fields)

    return RouteResult(
        status="updated",
        document_type=match.document_type,
        document_id=match.document_id,
        message="Updated existing GL import metadata",
    )


def _alphanumeric_fold(text: str) -> str:
    """Collapse to lowercase alphanumeric only (up scale -> upscale)."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


_supplier_all: list[Supplier] | None = None
_supplier_by_folded: dict[str, list[Supplier]] | None = None
_supplier_by_display_iexact: dict[str, Supplier] | None = None
_supplier_by_company_iexact: dict[str, Supplier] | None = None
_supplier_by_normalized_display: dict[str, Supplier] | None = None
_supplier_by_normalized_company: dict[str, Supplier] | None = None


def clear_supplier_cache() -> None:
    """Clear prefetched supplier lookups (e.g. after tests)."""
    global _supplier_all, _supplier_by_folded, _supplier_by_display_iexact
    global _supplier_by_company_iexact, _supplier_by_normalized_display, _supplier_by_normalized_company
    _supplier_all = None
    _supplier_by_folded = None
    _supplier_by_display_iexact = None
    _supplier_by_company_iexact = None
    _supplier_by_normalized_display = None
    _supplier_by_normalized_company = None


def prefetch_suppliers() -> int:
    """Load active suppliers into memory for fast GL import resolution."""
    global _supplier_all, _supplier_by_folded, _supplier_by_display_iexact
    global _supplier_by_company_iexact, _supplier_by_normalized_display, _supplier_by_normalized_company
    rows = list(Supplier.objects.filter(is_active=True))
    by_folded: dict[str, list[Supplier]] = {}
    by_display: dict[str, Supplier] = {}
    by_company: dict[str, Supplier] = {}
    by_norm_display: dict[str, Supplier] = {}
    by_norm_company: dict[str, Supplier] = {}
    for row in rows:
        for label in (row.display_name, row.company_name):
            if not label:
                continue
            folded = _alphanumeric_fold(label)
            if folded:
                by_folded.setdefault(folded, []).append(row)
        if row.display_name:
            by_display[row.display_name.strip().lower()] = row
            by_norm_display[" ".join(row.display_name.lower().split())] = row
        if row.company_name:
            by_company[row.company_name.strip().lower()] = row
            by_norm_company[" ".join(row.company_name.lower().split())] = row
    _supplier_all = rows
    _supplier_by_folded = by_folded
    _supplier_by_display_iexact = by_display
    _supplier_by_company_iexact = by_company
    _supplier_by_normalized_display = by_norm_display
    _supplier_by_normalized_company = by_norm_company
    return len(rows)


def _resolve_supplier_cached(name: str, supplier_col: str) -> Supplier | None:
    assert _supplier_all is not None
    for label in (supplier_col, name):
        text = (label or "").strip()
        if not text:
            continue
        folded = _alphanumeric_fold(text)
        if folded and _supplier_by_folded:
            matches = _supplier_by_folded.get(folded, [])
            if len(matches) == 1:
                return matches[0]
        key = text.lower()
        if _supplier_by_display_iexact and key in _supplier_by_display_iexact:
            return _supplier_by_display_iexact[key]
        if _supplier_by_company_iexact and key in _supplier_by_company_iexact:
            return _supplier_by_company_iexact[key]
        normalized = " ".join(text.lower().split())
        if _supplier_by_normalized_display and normalized in _supplier_by_normalized_display:
            return _supplier_by_normalized_display[normalized]
        if _supplier_by_normalized_company and normalized in _supplier_by_normalized_company:
            return _supplier_by_normalized_company[normalized]
        text_lower = text.lower()
        icontains_matches = [
            row
            for row in _supplier_all
            if text_lower in (row.display_name or "").lower()
            or (row.company_name and text_lower in row.company_name.lower())
        ]
        if len(icontains_matches) == 1:
            return icontains_matches[0]
        if " - " in text:
            base = text.rsplit(" - ", 1)[0].strip()
            if base and base != text:
                found = _resolve_supplier_cached(base, "")
                if found:
                    return found
    return None


def resolve_supplier(name: str, supplier_col: str) -> Supplier | None:
    """Match supplier by display/company name with normalized and suffix-stripped fallback."""
    if _supplier_all is not None:
        return _resolve_supplier_cached(name, supplier_col)
    for label in (supplier_col, name):
        text = (label or "").strip()
        if not text:
            continue
        folded = _alphanumeric_fold(text)
        if folded:
            matches: list[Supplier] = []
            for row in Supplier.objects.filter(is_active=True):
                if _alphanumeric_fold(row.display_name) == folded:
                    matches.append(row)
                elif row.company_name and _alphanumeric_fold(row.company_name) == folded:
                    matches.append(row)
            if len(matches) == 1:
                return matches[0]
        exact = Supplier.objects.filter(display_name__iexact=text).first() or Supplier.objects.filter(
            company_name__iexact=text
        ).first()
        if exact:
            return exact
        normalized = " ".join(text.lower().split())
        for row in Supplier.objects.filter(is_active=True):
            if " ".join(row.display_name.lower().split()) == normalized:
                return row
            if row.company_name and " ".join(row.company_name.lower().split()) == normalized:
                return row
        icontains_matches = list(
            Supplier.objects.filter(is_active=True)
            .filter(Q(display_name__icontains=text) | Q(company_name__icontains=text))
            .order_by("id")[:2]
        )
        if len(icontains_matches) == 1:
            return icontains_matches[0]
        if " - " in text:
            base = text.rsplit(" - ", 1)[0].strip()
            if base and base != text:
                found = resolve_supplier(base, "")
                if found:
                    return found
    return None


def preview_route(
    row: dict[str, Any],
    *,
    known_keys: frozenset[str] | set[str] | None = None,
    doc_index: dict[str, tuple[str, int, str]] | None = None,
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

    raw_amount = Decimal(str(row.get("amount") or "0"))
    if abs(raw_amount).quantize(Decimal("0.01")) <= 0:
        return {
            "target_document": "skip",
            "linked_summary": "Zero amount row skipped",
            "idempotency_key": "",
            "match_action": "skip",
        }

    key = build_gl_row_fingerprint_from_row(row)
    explicit_target = str(row.get("_target") or "").strip().lower()
    if explicit_target in LINKED_DOCUMENT_TARGETS:
        route_meta = _route_target_for_type(tx_type)
        route_meta["target_document"] = explicit_target
        return {
            **route_meta,
            "idempotency_key": key,
            "match_action": route_meta.get("match_action") or "create",
        }
    match = None
    if skip_duplicates and not update_existing and known_keys and key in known_keys:
        return {
            "target_document": "skip",
            "linked_summary": "Already imported (exact match)",
            "idempotency_key": key,
            "match_action": "skip",
            "skip_reason": "already_exists",
        }
    if update_existing or skip_duplicates:
        match = find_gl_import_match(row, known_keys=known_keys, doc_index=doc_index)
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

    sheet_name = str(row.get("section_account") or row.get("bank_account_code") or "")
    split_label = str(row.get("split_account_raw") or row.get("split_account") or "")
    distribution_account = str(row.get("distribution_account") or "")
    if is_ap_payment_source_row(
        tx_type,
        sheet_name=sheet_name,
        split_label=split_label,
        distribution=distribution_account,
    ):
        route_meta = {
            "target_document": "bill_payment",
            "linked_summary": "Bill Payment → Bills page + register",
        }
    else:
        route_meta = _route_target_for_type(tx_type)
    if route_meta.get("target_document") == "bill" and not is_ap_bill_source_row(tx_type, distribution_account):
        route_meta = _bill_register_only_meta()
    return {**route_meta, "idempotency_key": key, "match_action": route_meta.get("match_action") or "create"}


def _route_target_for_type(tx_type: str) -> dict[str, str]:
    norm = normalize_header(tx_type)
    if norm in {"expense", "credit_card_charge"}:
        target, summary = "expense", "Expense → Expenses page + register"
    elif norm == "cheque":
        target, summary = "expense", "Cheque → Expense (non-AP bank row)"
    elif norm == "journal_entry":
        target, summary = "journal_entry", "Journal Entry → Journals page + register"
    elif norm in {"bill_payment_cheque", "bill_payment"} or "bill payment" in (tx_type or "").lower():
        target, summary = "bill_payment", "Bill Payment → Bills page + register"
    elif norm == "invoice":
        target, summary = "invoice", "Invoice → Invoices page"
    elif norm in {"payment", "receive_payment"}:
        target, summary = "invoice_payment", "Payment → Receive Payment + register"
    elif norm == "deposit":
        target, summary = "invoice_payment", "Deposit → Receive Payment + register"
    elif norm == "transfer":
        target, summary = "transfer", "Transfer → Transfers page + register"
    elif norm == "exchange_gain_or_loss":
        target, summary = "skip", "Exchange gain/loss skipped"
    elif norm == "bill":
        target, summary = "bill", "Bill → Bills page (AP subledger)"
    elif norm in {"vendor_credit", "supplier_credit"}:
        target, summary = "vendor_credit", "Supplier Credit → vendor credit bill (AP)"
    else:
        target, summary = "register_only", f"Unmapped type (register only): {tx_type}"
    return {"target_document": target, "linked_summary": summary}


LINKED_DOCUMENT_TARGETS = frozenset(
    {
        "expense",
        "journal_entry",
        "bill",
        "vendor_credit",
        "bill_payment",
        "invoice",
        "invoice_payment",
        "transfer",
    }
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
    """Prefer preview-resolved split_account_id; fall back to Split then Distribution Account."""
    split_id = row.get("split_account_id")
    if split_id:
        account = BankAccount.objects.filter(pk=int(split_id)).first()
        if account:
            return account, None
    for label_key in ("split_account_raw", "split_account", "distribution_account"):
        split_label = str(row.get(label_key) or "").strip()
        if not split_label:
            continue
        account, err = resolve_split_account(split_label)
        if account:
            return account, err
        account = resolve_bank_account(split_label)
        if account:
            return account, err
    return resolve_split_account(str(row.get("split_account_raw") or row.get("split_account") or ""))


def route_gl_row(
    row: dict[str, Any],
    user,
    *,
    known_keys: frozenset[str] | set[str] | None = None,
    doc_index: dict[str, tuple[str, int, str]] | None = None,
    update_existing: bool = True,
    skip_duplicates: bool = False,
    deferred_payment_match: bool = False,
    post_register: bool = True,
    supplier_fx_index=None,
    register_import: bool = False,
    repair_missing_document: bool = False,
) -> RouteResult:
    preview_meta = preview_route(
        row,
        known_keys=known_keys,
        doc_index=doc_index,
        update_existing=update_existing,
        skip_duplicates=skip_duplicates,
    )
    target = preview_meta["target_document"]
    key = preview_meta.get("idempotency_key") or ""
    match_action = preview_meta.get("match_action") or "create"

    if register_import:
        # Register-page import: every row is new data and must NOT be matched
        # against GL transactions. Use the full-column register fingerprint as
        # the idempotency key so payment/document imports stay unique, and the
        # per-branch GL-collision guards below are bypassed.
        register_key = str(row.get("register_row_fingerprint") or "") or build_register_row_fingerprint(row)
        if register_key:
            key = register_key
        match_action = "create"

    if target == "skip":
        return RouteResult(status="skipped", document_type=target, message=preview_meta.get("linked_summary"))

    if row.get("errors"):
        return RouteResult(status="error", message="; ".join(row["errors"]))

    if match_action == "update":
        match = find_gl_import_match(row, known_keys=known_keys, doc_index=doc_index)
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
    raw_amount = Decimal(str(row.get("amount") or "0"))
    ledger_amount = abs(raw_amount).quantize(Decimal("0.01"))
    if ledger_amount <= 0:
        return RouteResult(status="skipped", document_type="skip", message="Zero amount row skipped")
    amount = ledger_amount

    split_label = str(row.get("split_account_raw") or row.get("split_account") or "")
    split_account, _ = _resolve_row_split(row)
    memo = str(row.get("memo") or "")
    name = str(row.get("entry_name") or "")
    tx_type = str(row.get("transaction_type") or "")
    number = str(row.get("num") or row.get("number") or "")

    from core.supplier_foreign_document_services import resolve_document_amounts_for_supplier

    def _foreign_doc_amounts(supplier_obj) -> tuple[Decimal, int | None, Decimal | None]:
        return resolve_document_amounts_for_supplier(
            supplier_obj,
            ledger_amount=ledger_amount,
            entry_date=entry_date,
            name=name,
            tx_type=tx_type,
            fingerprint_key=key,
            index=supplier_fx_index,
        )

    if target == "register_only":
        return RouteResult(status="error", message=f"No linked document route for transaction type: {tx_type}")

    try:
        if target == "expense":
            if not split_account:
                return RouteResult(status="error", message=f"Split account required for expense: {split_label}")
            if not register_import and not repair_missing_document and key and is_gl_import_duplicate(key, known_keys=known_keys):
                return RouteResult(
                    status="skipped",
                    document_type="expense",
                    message="GL fingerprint already imported",
                )
            supplier = resolve_supplier(name, str(row.get("supplier") or ""))
            if not register_import and supplier and is_gl_duplicate_of_supplier_transaction(
                supplier_id=supplier.id,
                payment_date=entry_date,
                amount=amount,
                document_kind="expense",
            ):
                return RouteResult(
                    status="skipped",
                    document_type="expense",
                    message="Duplicate of Transaction List supplier import",
                )
            if not register_import and supplier and find_supplier_bill_for_gl_expense_guard(
                supplier_id=supplier.id,
                bill_date=entry_date,
                amount=amount,
            ):
                return RouteResult(
                    status="skipped",
                    document_type="expense",
                    message="Matching AP bill exists for vendor+date+amount",
                )
            if not register_import and supplier and Expense.objects.filter(
                supplier_id=supplier.id,
                payment_date=entry_date,
                total=_quantize_amount(amount),
                memo__icontains=_QB_GL_MEMO_TAG,
            ).exists():
                return RouteResult(
                    status="skipped",
                    document_type="expense",
                    message="GL expense already imported for vendor+date+amount",
                )
            project = None
            project_col = str(row.get("project") or "")
            unit_col = str(row.get("unit") or "")
            customer_col = str(row.get("customer") or "")
            project_hint_text = " ".join([project_col, unit_col, customer_col, name, memo])
            if project_col or unit_col or re.search(r"\b(unit|file|fill|فايل)\b", project_hint_text, re.I):
                from core.project_services import resolve_project_from_gl

                project = resolve_project_from_gl(
                    name=name,
                    customer_col=customer_col,
                    memo=memo,
                    project_col=project_col,
                    unit_col=unit_col,
                )
            expense_line: dict[str, Any] = {
                "chart_account_id": split_account.id,
                "description": name or memo or "GL Expense",
                "amount": str(amount),
            }
            if project:
                expense_line["project_id"] = project.id
                expense_line["customer_id"] = project.customer_id
            expense_currency_id = bank_account.currency_id
            expense_amount = amount
            if supplier:
                doc_amount, doc_currency_id, _doc_rate = _foreign_doc_amounts(supplier)
                if doc_currency_id:
                    expense_currency_id = doc_currency_id
                    expense_amount = doc_amount
                expense_line["amount"] = str(expense_amount)
            detail = create_expense(
                {
                    "payment_account_id": bank_account.id,
                    "payment_date": entry_date,
                    "currency_id": expense_currency_id,
                    "supplier_id": supplier.id if supplier else None,
                    "memo": append_qb_gl_memo(memo or name, key),
                    "lines": [expense_line],
                },
                user,
                import_mode=True,
                post_to_register=post_register,
            )
            return RouteResult(status="created", document_type="expense", document_id=detail.get("id"))

        if target == "journal_entry":
            if not split_account:
                return RouteResult(status="error", message=f"Split account required for journal: {split_label}")
            bank_debit = str(amount) if side == SIDE_DEBIT else "0"
            bank_credit = str(amount) if side == SIDE_CREDIT else "0"
            split_debit = str(amount) if side == SIDE_CREDIT else "0"
            split_credit = str(amount) if side == SIDE_DEBIT else "0"
            from core.project_services import resolve_project_from_gl

            project = resolve_project_from_gl(
                name=name,
                customer_col=str(row.get("customer") or ""),
                memo=memo,
                project_col=str(row.get("project") or ""),
                unit_col=str(row.get("unit") or ""),
            )
            split_line: dict[str, Any] = {
                "bank_account_id": split_account.id,
                "debit": split_debit,
                "credit": split_credit,
                "description": memo or name,
            }
            if project:
                split_line["project_id"] = project.id
                split_line["customer_id"] = project.customer_id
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
                        split_line,
                    ],
                },
                user,
                import_mode=True,
                post_to_register=post_register,
            )
            return RouteResult(status="created", document_type="journal_entry", document_id=detail.get("id"))

        if target == "bill":
            explicit_bill_target = str(row.get("_target") or "").lower() == "bill"
            if not explicit_bill_target and not is_ap_bill_source_row(tx_type, str(row.get("distribution_account") or "")):
                return RouteResult(
                    status="skipped",
                    document_type="bill",
                    message="Bill mirror row (register only; AP distribution required)",
                )
            supplier = resolve_supplier(name, str(row.get("supplier") or ""))
            if not supplier:
                return RouteResult(status="error", message=f"Supplier not found for bill: {name or row.get('supplier')}")
            marker = qb_gl_memo_marker(key)
            open_match = find_matching_open_bill(
                supplier_id=supplier.id,
                bill_date=entry_date,
                amount=amount,
                fingerprint_key=key,
            )
            if open_match and not register_import:
                if marker in (open_match.memo or ""):
                    return RouteResult(status="skipped", document_type="bill", message="Bill already imported")
                link_gl_fingerprint_to_bill(open_match, key)
                return RouteResult(
                    status="created",
                    document_type="bill",
                    document_id=open_match.id,
                    message="Linked GL fingerprint to existing open bill",
                )
            bill_no = _allocate_gl_bill_no(
                supplier_id=supplier.id,
                base_no=(number or key)[:50],
                fingerprint_key=key,
            )
            existing = Bill.objects.filter(supplier_id=supplier.id, bill_no=bill_no).first()
            if existing and not register_import:
                if marker in (existing.memo or ""):
                    if existing.balance_due > 0:
                        return RouteResult(status="skipped", document_type="bill", message="Bill already imported")
                    retry_open = find_matching_open_bill(
                        supplier_id=supplier.id,
                        bill_date=entry_date,
                        amount=amount,
                        fingerprint_key=key,
                        exclude_bill_id=existing.id,
                    )
                    if retry_open:
                        link_gl_fingerprint_to_bill(retry_open, key)
                        return RouteResult(
                            status="created",
                            document_type="bill",
                            document_id=retry_open.id,
                            message="Linked GL fingerprint to existing open bill",
                        )
                    bill_no = _allocate_gl_bill_no(
                        supplier_id=supplier.id,
                        base_no=f"{number or key}-R",
                        fingerprint_key=key,
                    )
                elif existing.balance_due > 0:
                    link_gl_fingerprint_to_bill(existing, key)
                    return RouteResult(
                        status="created",
                        document_type="bill",
                        document_id=existing.id,
                        message="Linked GL fingerprint to existing bill",
                    )
                else:
                    bill_no = _allocate_gl_bill_no(
                        supplier_id=supplier.id,
                        base_no=(number or key)[:50],
                        fingerprint_key=key,
                    )
            due_raw = str(row.get("due_date") or "").strip()
            explicit_due = None
            if due_raw:
                try:
                    explicit_due = date.fromisoformat(due_raw[:10])
                except ValueError:
                    explicit_due = None
            due = resolve_bill_due_date(entry_date, supplier, explicit_due=explicit_due)
            chart = split_account
            if not chart:
                chart, _ = resolve_split_account("Opening balance equity")
            from core.project_services import resolve_project_from_gl

            project = resolve_project_from_gl(
                name=name,
                customer_col=str(row.get("customer") or ""),
                memo=memo,
                project_col=str(row.get("project") or ""),
                unit_col=str(row.get("unit") or ""),
            )
            category_line: dict[str, Any] = {
                "chart_account_id": chart.id if chart else None,
                "description": memo or name or "GL Bill",
                "amount": str(amount),
                "tax_rate_id": None,
            }
            if project:
                category_line["project_id"] = project.id
                category_line["customer_id"] = project.customer_id
            bill_currency_id = supplier.currency_id
            bill_amount = amount
            bill_exchange_rate = None
            doc_amount, doc_currency_id, doc_rate = _foreign_doc_amounts(supplier)
            if doc_currency_id:
                bill_currency_id = doc_currency_id
                bill_amount = doc_amount
                bill_exchange_rate = doc_rate
                category_line["amount"] = str(bill_amount)
            detail = create_bill(
                {
                    "supplier_id": supplier.id,
                    "currency_id": bill_currency_id,
                    "exchange_rate": bill_exchange_rate,
                    "bill_date": entry_date,
                    "due_date": due,
                    "payment_term_id": supplier.payment_term_id,
                    "bill_no": bill_no,
                    "memo": append_qb_gl_memo(memo or name or "GL Bill", key),
                    "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
                    "category_lines": [category_line],
                    "item_lines": [],
                },
                user,
                import_mode=True,
                post_to_register=post_register,
            )
            return RouteResult(status="created", document_type="bill", document_id=detail.get("id"))

        if target == "vendor_credit":
            supplier = resolve_supplier(name, str(row.get("supplier") or ""))
            if not supplier:
                return RouteResult(
                    status="error",
                    message=f"Supplier not found for vendor credit: {name or row.get('supplier')}",
                )
            if not register_import and not repair_missing_document and key and is_gl_import_duplicate(key, known_keys=known_keys):
                return RouteResult(
                    status="skipped",
                    document_type="bill",
                    message="GL fingerprint already imported",
                )
            credit_amount = -amount
            if not register_import and is_gl_duplicate_vendor_credit(
                supplier_id=supplier.id,
                bill_date=entry_date,
                amount=credit_amount,
            ):
                return RouteResult(
                    status="skipped",
                    document_type="bill",
                    message="Duplicate vendor credit for supplier/date/amount",
                )
            chart = split_account
            if not chart:
                chart, _ = resolve_split_account("Opening balance equity")
            bill_no = _allocate_gl_bill_no(
                supplier_id=supplier.id,
                base_no=(number or key)[:50],
                fingerprint_key=key,
            )
            from core.accounting_docs_services import create_vendor_credit_bill

            credit_currency_id = supplier.currency_id
            credit_amount_value = credit_amount
            credit_exchange_rate = None
            doc_amount, doc_currency_id, doc_rate = _foreign_doc_amounts(supplier)
            if doc_currency_id:
                credit_currency_id = doc_currency_id
                credit_amount_value = -doc_amount
                credit_exchange_rate = doc_rate
            credit_bill = create_vendor_credit_bill(
                supplier=supplier,
                bill_date=entry_date,
                amount=credit_amount_value,
                currency_id=credit_currency_id,
                exchange_rate=credit_exchange_rate,
                bill_no=bill_no,
                memo=append_qb_gl_memo(memo or name or "GL Supplier Credit", key),
                chart_account_id=chart.id if chart else None,
                user=user,
            )
            link_gl_fingerprint_to_bill(credit_bill, key)
            return RouteResult(status="created", document_type="bill", document_id=credit_bill.id)

        if target == "bill_payment":
            supplier = resolve_supplier(name, str(row.get("supplier") or ""))
            if not supplier:
                return RouteResult(status="error", message=f"Supplier not found for bill payment: {name}")
            if not register_import and not repair_missing_document and key and is_gl_import_duplicate(key, known_keys=known_keys):
                return RouteResult(
                    status="skipped",
                    document_type="bill_payment",
                    message="GL fingerprint already imported",
                )
            if not register_import and is_gl_duplicate_of_supplier_transaction(
                supplier_id=supplier.id,
                payment_date=entry_date,
                amount=amount,
                document_kind="bill_payment",
            ):
                return RouteResult(
                    status="skipped",
                    document_type="bill_payment",
                    message="Duplicate of Transaction List supplier import",
                )
            doc_amount, doc_currency_id, doc_rate = _foreign_doc_amounts(supplier)
            pay_currency_id = bank_account.currency_id
            pay_amount = amount
            if doc_currency_id:
                pay_currency_id = doc_currency_id
                pay_amount = doc_amount
            result = import_bill_payment_from_qb(
                supplier=supplier,
                payment_date=entry_date,
                signed_amount=pay_amount if side == SIDE_CREDIT else -pay_amount,
                payment_account_id=bank_account.id,
                currency_id=pay_currency_id,
                bill_no=number,
                memo=append_qb_gl_memo(memo, key),
                idempotency_key=key,
                user=user,
                allow_surplus_vendor_credit=False,
                import_mode=True,
                payment_account_label=str(row.get("bank_account_code") or bank_account.code or ""),
                deferred_match=deferred_payment_match,
                post_to_register=post_register,
            )
            if not result.get("payment_created"):
                return RouteResult(
                    status="skipped",
                    document_type="bill_payment",
                    message=result.get("reason") or "Duplicate or zero payment",
                )
            payment_row = result.get("payment") or {}
            payment_id = payment_row.get("id")
            if payment_id and doc_rate is not None and doc_currency_id:
                from core.models import BillPayment

                BillPayment.objects.filter(pk=payment_id).update(exchange_rate=doc_rate)
            return RouteResult(status="created", document_type="bill_payment", document_id=payment_row.get("id"))

        if target == "invoice":
            from core.project_services import normalize_gl_customer_unit_label

            unit_label = normalize_gl_customer_unit_label(
                name=name,
                customer_col=str(row.get("customer") or ""),
                memo=memo,
                project_col=str(row.get("project") or ""),
                unit_col=str(row.get("unit") or ""),
            )
            line_amount = str(amount)
            detail = create_invoice(
                {
                    "customer_unit_label": unit_label,
                    "invoice_date": entry_date,
                    "currency_id": bank_account.currency_id,
                    "invoice_no": (number or key)[:50],
                    "memo": append_qb_gl_memo(memo or name or "GL Invoice", key),
                    "lines": [
                        {
                            "description": memo or name or "GL Invoice",
                            "qty": "1",
                            "rate": line_amount,
                            "amount": line_amount,
                        }
                    ],
                },
                user,
                post_to_register=post_register,
            )
            return RouteResult(status="created", document_type="invoice", document_id=detail.get("id"))

        if target == "invoice_payment":
            if not register_import and not repair_missing_document and key and is_gl_import_duplicate(key, known_keys=known_keys):
                return RouteResult(
                    status="skipped",
                    document_type="invoice_payment",
                    message="GL fingerprint already imported",
                )
            customer_label = name.replace("Cash customer EGP:", "").strip() if name else ""
            from core.project_services import normalize_gl_customer_unit_label

            unit_label = normalize_gl_customer_unit_label(
                name=name,
                customer_col=str(row.get("customer") or customer_label),
                memo=memo,
                project_col=str(row.get("project") or ""),
                unit_col=str(row.get("unit") or ""),
            )
            open_invoices = list_open_invoices(
                filters={"customer_unit_label": unit_label or None},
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
            if not payment_lines:
                return RouteResult(
                    status="skipped",
                    document_type="invoice_payment",
                    message="no_open_invoices",
                )
            detail = create_invoice_payment(
                {
                    "customer_unit_label": unit_label[:255],
                    "payment_date": entry_date,
                    "deposit_account_id": bank_account.id,
                    "amount_received": str(amount),
                    "currency_id": bank_account.currency_id,
                    "memo": append_qb_gl_memo(memo or name, key),
                    "lines": payment_lines,
                },
                user,
                post_to_register=post_register,
            )
            return RouteResult(status="created", document_type="invoice_payment", document_id=detail.get("id"))

        if target == "transfer":
            xfer = resolve_transfer_target(
                split_account,
                split_label,
                {"bank_account_id": bank_account_id},
            )
            xfer_target = xfer["target_document"]
            if xfer_target == "error":
                return RouteResult(
                    status="error",
                    message=xfer.get("error_message") or xfer["linked_summary"],
                )
            if xfer_target == "register_only":
                return RouteResult(
                    status="skipped",
                    document_type="register_only",
                    message=xfer["linked_summary"],
                )
            if xfer_target == "journal_entry":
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
                    post_to_register=post_register,
                )
                return RouteResult(status="created", document_type="journal_entry", document_id=detail.get("id"))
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
                post_to_register=post_register,
            )
            return RouteResult(status="created", document_type="transfer", document_id=detail.get("id"))
    except ValueError as exc:
        return RouteResult(status="error", message=str(exc))

    return RouteResult(status="error", message=f"Unhandled route target: {target}")
