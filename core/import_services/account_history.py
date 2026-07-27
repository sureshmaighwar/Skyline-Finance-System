"""Account History register import from QuickBooks exports."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from core import bank_services
from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.import_services.account_resolve import resolve_bank_account, resolve_split_account
from core.import_services.base import (
    apply_import_balance_policy,
    build_suggested_mapping,
    finalize_import_balance_policy,
    fuzzy_find_header,
    normalize_header,
    parse_decimal,
    parse_import_date,
    parse_register_import_date,
    preview_error_rows,
    preview_slice,
    row_value,
    summarize_preview_rows,
    _looks_like_date_cell,
)
from core.import_services.gl_transaction_router import (
    LINKED_DOCUMENT_TARGETS,
    REGISTER_ROW_FINGERPRINT_PREFIX,
    allows_register_only_receipt,
    build_gl_row_fingerprint,
    build_gl_row_fingerprint_from_row,
    build_register_row_fingerprint,
    effective_gl_options,
    find_gl_import_match,
    is_ap_section_account,
    is_bank_cash_account,
    is_beginning_balance_type,
    is_expense_mirror_section,
    is_general_ledger,
    is_register_historical_import,
    prefetch_gl_import_duplicate_keys,
    prefetch_gl_import_state,
    preview_route,
    requires_linked_document,
    resolve_transfer_target,
    route_gl_row,
)
from core.import_services.qb_label_maps import qb_transaction_kind
from core.models import BankAccount, BankProductService, BankRegisterEntry, BankTransactionType
from core.register_metadata import register_create_kwargs_from_import_row, sync_register_import_metadata

ENTITY = "account_history"

_REGISTER_SOURCE_BY_ROUTE_TARGET = {
    "expense": BankRegisterEntry.SOURCE_EXPENSE,
    "journal_entry": BankRegisterEntry.SOURCE_JOURNAL,
    "bill": BankRegisterEntry.SOURCE_BILL,
    "vendor_credit": BankRegisterEntry.SOURCE_BILL,
    "bill_payment": BankRegisterEntry.SOURCE_BILL_PAYMENT,
    "invoice": BankRegisterEntry.SOURCE_INVOICE,
    "invoice_payment": BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
    "transfer": BankRegisterEntry.SOURCE_TRANSFER,
}

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "entry_date": ("date", "transaction date"),
    "transaction_type": ("transaction type", "txn type"),
    "num": ("num", "no", "ref no", "reference", "number"),
    "name": ("name", "payee", "customer", "supplier"),
    "memo": ("memo/description", "memo", "memo description", "description"),
    "split": ("split account", "split", "category"),
    "debit": ("debit",),
    "credit": ("credit",),
    "amount": ("amount",),
    "balance": ("balance", "running balance"),
    "section_account": ("__section_account__", "account full name", "full name", "account name", "account"),
    "supplier": ("supplier",),
    "customer": ("customer",),
    "number": ("number", "num"),
    "product_service": ("product/service", "product service", "product"),
    "quantity": ("quantity", "qty"),
    "rate": ("rate",),
    "exchange_rate": ("exchange rate", "currency rate", "fx rate"),
    "sales_rep": ("sales rep", "sales representative"),
    "service_date": ("service date",),
    "tax_code": ("tax code",),
    "tax_amount": ("tax amount", "taxable amount line"),
    "unit": ("unit", "unit 5", "unit5", "room"),
    "project": ("project", "customer project"),
    "recorded_at": ("recorded at", "created at"),
}

SYSTEM_FIELDS = [
    {"key": "entry_date", "label": "Date", "required": True},
    {"key": "transaction_type", "label": "Transaction type", "required": True},
    {"key": "name", "label": "Name", "required": False},
    {"key": "memo", "label": "Memo", "required": False},
    {"key": "split", "label": "Split account", "required": False},
    {"key": "amount", "label": "Amount", "required": True},
    {"key": "balance", "label": "Balance (reference)", "required": False},
]

REGISTER_SYSTEM_FIELDS = [
    {"key": "entry_date", "label": "Date", "required": True},
    {"key": "transaction_type", "label": "Transaction type", "required": True},
    {"key": "unit", "label": "Unit", "required": False},
    {"key": "memo", "label": "Memo / description", "required": False},
    {"key": "split", "label": "Category", "required": False},
    {"key": "debit", "label": "Debit", "required": False},
    {"key": "credit", "label": "Credit", "required": False},
    {"key": "amount", "label": "Amount", "required": False},
    {"key": "product_service", "label": "Product / service", "required": False},
    {"key": "recorded_at", "label": "Recorded at", "required": False},
]


def is_register_scoped_import(options: dict[str, Any] | None) -> bool:
    """True when import is opened from a single bank register page."""
    return is_register_historical_import(options)


def effective_register_import_options(options: dict[str, Any]) -> dict[str, Any]:
    """Apply GL defaults, then register-page rules.

    Register-page imports ALWAYS create the linked accounting documents
    (Expense/Bill/Transfer/Invoice/Payment) on their own pages and treat every
    file row as NEW data: they never match/dedup against GL transactions. We
    therefore disable the GL upsert paths (``skip_duplicates=False``,
    ``update_existing=False``) and flag ``register_full_row_dedup=True`` so the
    importer skips only an exact full-column re-import of the same register file.
    ``update_coa_balances`` stays True so the page reflects live balances.
    """
    merged = effective_gl_options(options)
    if is_register_scoped_import(merged):
        merged = dict(merged)
        merged["update_coa_balances"] = True
        merged["create_linked_documents"] = True
        merged["skip_duplicates"] = False
        merged["update_existing"] = False
        merged["register_full_row_dedup"] = True
    return merged


def _account_has_gl_register_rows(bank_account_id: int) -> bool:
    """True when account already has balance-affecting rows from a GL import run."""
    return BankRegisterEntry.objects.filter(
        bank_account_id=bank_account_id,
        affects_balance=True,
        import_run_id__isnull=False,
    ).exists()


def _guard_supplemental_register_import(parsed_rows: list[dict[str, Any]], options: dict[str, Any]) -> str | None:
    """Block supplemental rawdata that would add *raw* register rows on top of GL import.

    Only the raw register-row path is unsafe (it cannot dedup against existing GL
    documents). When ``create_linked_documents`` is enabled the rows are routed
    through ``route_gl_row`` whose ``_register_row_exists`` / ``skip_duplicates``
    guards already prevent double-counting, so the block is unnecessary.
    """
    if not is_register_scoped_import(options):
        return None
    if options.get("create_linked_documents"):
        return None
    if not options.get("update_coa_balances"):
        return None
    if options.get("allow_supplemental_register_import"):
        return None
    bank_id = options.get("bank_account_id")
    if not bank_id or not _account_has_gl_register_rows(int(bank_id)):
        return None
    would_create = sum(
        1
        for row in parsed_rows
        if row.get("action") == "create" and not row.get("errors") and not row.get("skip_reason")
    )
    if would_create > 0:
        return (
            "Account already has GL import register rows. Supplemental rawdata with "
            "'Update COA balances' is blocked. Use records-only mode or set "
            "allow_supplemental_register_import=true."
        )
    return None


def system_fields_for_options(options: dict[str, Any] | None) -> list[dict[str, Any]]:
    if is_register_scoped_import(options):
        return REGISTER_SYSTEM_FIELDS
    return SYSTEM_FIELDS

_SECTION_COLUMNS = (
    "Date",
    "Transaction Type",
    "Num",
    "Name",
    "Memo/Description",
    "Split",
    "Amount",
    "Balance",
)


def suggested_mapping(headers: list[str], options: dict[str, Any] | None = None) -> dict[str, str | None]:
    mapping = build_suggested_mapping(headers, FIELD_ALIASES)
    for header in headers:
        if normalize_header(header) == "date":
            mapping["entry_date"] = header
            break
    recorded_hdr = fuzzy_find_header(headers, ("recorded at", "created at"))
    if recorded_hdr and mapping.get("entry_date") == recorded_hdr:
        mapping["entry_date"] = fuzzy_find_header(
            headers,
            ("date", "transaction date"),
            exclude_recorded_date_headers=True,
        )
    if is_register_scoped_import(options):
        entry_hdr = mapping.get("entry_date")
        if entry_hdr and normalize_header(entry_hdr) in {"recorded_at", "created_at"}:
            mapping["entry_date"] = fuzzy_find_header(
                headers,
                ("date", "transaction date"),
                exclude_recorded_date_headers=True,
            )
        return mapping
    if not mapping.get("name") and len(headers) >= 3:
        date_header = mapping.get("entry_date") or fuzzy_find_header(headers, ("date",))
        tx_header = mapping.get("transaction_type")
        if date_header and tx_header:
            try:
                date_idx = headers.index(date_header)
                tx_idx = headers.index(tx_header)
                name_idx = max(date_idx, tx_idx) + 1
                if name_idx < len(headers) and (headers[name_idx] or "").strip():
                    mapping["name"] = headers[name_idx]
            except ValueError:
                pass
    return mapping


def _resolve_entry_name(name: str, unit_col: str) -> str:
    """Build register NAME column from explicit name or unit column text."""
    explicit = (name or "").strip()
    if explicit:
        return explicit[:500]
    unit_text = (unit_col or "").strip()
    if not unit_text:
        return ""
    if unit_text.lower().startswith("cash customer"):
        return unit_text[:500]
    return unit_text[:500]


def _resolve_product_service(label: str, user) -> BankProductService | None:
    name = (label or "").strip()
    if not name:
        return None
    existing = BankProductService.objects.filter(name__iexact=name).first()
    if existing:
        return existing
    return BankProductService.objects.create(
        name=name[:255],
        is_active=True,
        created_by=user,
        updated_by=user,
    )


def _default_bank_account(options: dict[str, Any]) -> BankAccount | None:
    bank_id = options.get("bank_account_id")
    if bank_id is not None:
        try:
            account = BankAccount.objects.filter(pk=int(bank_id)).first()
            if account:
                return account
        except (TypeError, ValueError):
            pass
    filename = str(options.get("import_filename") or "")
    code_match = re.search(r"\b(\d{4,6})\b", filename)
    if code_match:
        account = resolve_bank_account(code_match.group(1))
        if account:
            return account
    default_label = str(options.get("default_section_account") or "").strip()
    if default_label:
        return resolve_bank_account(default_label)
    return None


def _parse_date(raw: str, *, options: dict[str, Any] | None = None) -> date | None:
    opts = options or {}
    if is_register_scoped_import(opts) or not is_general_ledger(opts):
        return parse_register_import_date(raw)
    return parse_import_date(raw)


def _is_footer_or_total_row(*, date_raw: str, amount_raw: Decimal | None, tx_type: str, memo: str) -> bool:
    upper_date = (date_raw or "").upper()
    upper_tx = (tx_type or "").upper()
    upper_memo = (memo or "").upper()
    if upper_date.startswith("TOTAL") or upper_tx.startswith("TOTAL"):
        return True
    if upper_date.startswith("TOTAL FOR") or upper_tx.startswith("TOTAL FOR"):
        return True
    if "GMT" in upper_date or "GMT" in upper_memo:
        return True
    if not date_raw and amount_raw is None and not tx_type:
        return True
    return False


_ACCOUNT_LABEL_RE = re.compile(r"^\d{4,6}\s+\S")


def _is_gl_section_or_noise_row(
    *,
    row: dict[str, str],
    headers: list[str],
    effective_mapping: dict[str, str | None],
    entry_date_raw: str,
    tx_type_name: str,
) -> bool:
    """Skip GL section headers and other non-transaction rows that slip through the loader."""
    first_col = ""
    if headers and not (headers[0] or "").strip():
        first_col = (row.get(headers[0], "") or "").strip()
    elif row.get("__section_account__") and not entry_date_raw and not tx_type_name:
        first_col = (row.get("__section_account__") or "").strip()

    if first_col and not entry_date_raw and not tx_type_name and not _looks_like_date_cell(first_col):
        return True

    date_candidate = (entry_date_raw or "").strip()
    if date_candidate and _ACCOUNT_LABEL_RE.match(date_candidate) and not _looks_like_date_cell(date_candidate):
        return True

    for token in (entry_date_raw, tx_type_name, first_col):
        if (token or "").strip().upper().startswith("TOTAL FOR"):
            return True
    return False


def _entry_fingerprint(
    bank_account_id: int,
    entry_date: str,
    amount: str,
    memo: str,
    split_id: int | None,
    *,
    entry_name: str = "",
    transaction_type: str = "",
) -> str:
    raw = "|".join(
        [
            str(bank_account_id),
            entry_date,
            amount,
            memo or "",
            str(split_id or ""),
            (entry_name or "").strip(),
            (transaction_type or "").strip(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_register_memo(memo: str) -> str:
    """Collapse whitespace for stable register dedup keys."""
    return re.sub(r"\s+", " ", (memo or "").strip())


def _register_dedup_key(
    bank_account_id: int,
    entry_date: date,
    abs_amount: Decimal,
    memo: str,
    split_account_id: int | None,
    side: str,
) -> tuple[int, date, Decimal, str, int | None, str]:
    return (bank_account_id, entry_date, abs_amount, _normalize_register_memo(memo), split_account_id, side)


def _register_dedup_key_loose(
    bank_account_id: int,
    entry_date: date,
    abs_amount: Decimal,
    side: str,
) -> tuple[int, date, Decimal, str]:
    return (bank_account_id, entry_date, abs_amount, side)


def _load_existing_register_dedup_keys(
    bank_account_ids: set[int],
) -> tuple[set[tuple[int, date, Decimal, str, int | None, str]], set[tuple[int, date, Decimal, str]]]:
    """Preload register rows for bulk duplicate checks during import commit."""
    full_keys: set[tuple[int, date, Decimal, str, int | None, str]] = set()
    loose_keys: set[tuple[int, date, Decimal, str]] = set()
    if not bank_account_ids:
        return full_keys, loose_keys
    rows = BankRegisterEntry.objects.filter(bank_account_id__in=bank_account_ids).values_list(
        "bank_account_id",
        "entry_date",
        "amount",
        "memo",
        "chart_account_id",
        "side",
    )
    for bank_id, entry_date, amount, memo, chart_id, side in rows:
        full_keys.add(
            _register_dedup_key(int(bank_id), entry_date, amount, memo or "", chart_id, side)
        )
        loose_keys.add(_register_dedup_key_loose(int(bank_id), entry_date, amount, side))
    return full_keys, loose_keys


def _load_gl_register_fingerprints(bank_account_ids: set[int]) -> set[str]:
    """Fingerprints of register rows created by GL import runs (for re-import dedup)."""
    if not bank_account_ids:
        return set()
    return set(
        BankRegisterEntry.objects.filter(
            bank_account_id__in=bank_account_ids,
            import_run_id__isnull=False,
        )
        .exclude(raw_row_fingerprint__isnull=True)
        .exclude(raw_row_fingerprint="")
        .values_list("raw_row_fingerprint", flat=True)
    )


def _load_register_full_fingerprints(bank_account_ids: set[int]) -> set[str]:
    """Full-column fingerprints from prior register-page imports (exact re-import dedup).

    Only ``QB-REG-`` namespaced fingerprints are considered, so register imports
    never match against GL-imported rows.
    """
    if not bank_account_ids:
        return set()
    return set(
        BankRegisterEntry.objects.filter(
            bank_account_id__in=bank_account_ids,
            raw_row_fingerprint__startswith=REGISTER_ROW_FINGERPRINT_PREFIX,
        ).values_list("raw_row_fingerprint", flat=True)
    )


def _register_row_matches_gl_import(
    bank_account: BankAccount,
    *,
    entry_date: date,
    abs_amount: Decimal,
    side: str,
) -> bool:
    """True when a GL-imported register row already exists for this movement."""
    return BankRegisterEntry.objects.filter(
        bank_account=bank_account,
        entry_date=entry_date,
        amount=abs_amount,
        side=side,
        import_run_id__isnull=False,
        affects_balance=True,
    ).exists()


def _register_row_exists(
    bank_account: BankAccount,
    *,
    entry_date: date,
    abs_amount: Decimal,
    memo: str,
    side: str,
    split_account_id: int | None = None,
    existing_full_keys: set[tuple[int, date, Decimal, str, int | None, str]] | None = None,
    existing_loose_keys: set[tuple[int, date, Decimal, str]] | None = None,
) -> bool:
    """True when a register row already matches this import line (re-import dedup)."""
    if existing_full_keys is not None and existing_loose_keys is not None:
        if memo:
            return (
                _register_dedup_key(bank_account.id, entry_date, abs_amount, memo, split_account_id, side)
                in existing_full_keys
            )
        return _register_dedup_key_loose(bank_account.id, entry_date, abs_amount, side) in existing_loose_keys
    bank_account_id = getattr(bank_account, "id", bank_account)
    qs = BankRegisterEntry.objects.filter(
        bank_account_id=bank_account_id,
        entry_date=entry_date,
        amount=abs_amount,
        side=side,
    )
    if memo:
        qs = qs.filter(memo=memo)
    if split_account_id:
        qs = qs.filter(chart_account_id=split_account_id)
    return qs.exists()


def _preview_apply_upsert_match(
    row: dict[str, Any],
    *,
    bank_account: BankAccount,
    amount_raw: Decimal,
    side: str,
    update_existing: bool,
    skip_duplicates: bool,
    create_linked_documents: bool,
    existing_hashes: set[str],
    fp: str,
    gl_known_keys: frozenset[str] | set[str] | None,
    gl_doc_index: dict[str, tuple[str, int, str]] | None = None,
    options: dict[str, Any] | None = None,
    register_full_row_dedup: bool = False,
    register_fingerprints: set[str] | None = None,
) -> None:
    """Set create/update/skip based on full fingerprint upsert rules."""
    if row.get("action") not in {"create", "update"}:
        return
    entry_date = _parse_date(str(row.get("entry_date") or ""), options=options)
    if entry_date is None:
        return
    if register_full_row_dedup:
        # Register-page import: never consult GL data. Skip ONLY an exact
        # full-column re-import of a row from a prior register import; every
        # new or changed row is created as its own transaction.
        register_fp = build_register_row_fingerprint(row)
        row["register_row_fingerprint"] = register_fp
        if register_fingerprints and register_fp in register_fingerprints:
            row["action"] = "skip"
            row["skip_reason"] = "reimport_duplicate"
        elif _register_row_exists(
            bank_account,
            entry_date=entry_date,
            abs_amount=amount_raw,
            memo=str(row.get("memo") or ""),
            side=side,
            split_account_id=row.get("split_account_id"),
        ):
            row["action"] = "skip"
            row["skip_reason"] = "already_exists"
        return
    if fp in existing_hashes:
        if update_existing:
            row["action"] = "update"
            row["skip_reason"] = "duplicate_in_file"
        elif skip_duplicates:
            row["action"] = "skip"
            row["skip_reason"] = "duplicate_in_file"
        return

    if create_linked_documents and update_existing:
        match = find_gl_import_match(row, known_keys=gl_known_keys, doc_index=gl_doc_index)
        if match:
            row["action"] = "update"
            row["skip_reason"] = "already_exists"
            row["matched_document_id"] = match.document_id
            row["matched_document_type"] = match.document_type
            return

    if skip_duplicates and create_linked_documents:
        full_key = build_gl_row_fingerprint_from_row(row)
        if gl_known_keys and full_key in gl_known_keys:
            row["action"] = "skip"
            row["skip_reason"] = "already_exists"
            return
        match = find_gl_import_match(row, known_keys=gl_known_keys, doc_index=gl_doc_index)
        if match:
            row["action"] = "skip"
            row["skip_reason"] = "already_exists"
            return
        if _register_row_exists(
            bank_account,
            entry_date=entry_date,
            abs_amount=amount_raw,
            memo=str(row.get("memo") or ""),
            side=side,
            split_account_id=row.get("split_account_id"),
        ):
            row["action"] = "skip"
            row["skip_reason"] = "already_exists"
            return

    if skip_duplicates and not create_linked_documents:
        if _register_row_exists(
            bank_account,
            entry_date=entry_date,
            abs_amount=amount_raw,
            memo=str(row.get("memo") or ""),
            side=side,
            split_account_id=row.get("split_account_id"),
        ):
            row["action"] = "skip"
            row["skip_reason"] = "already_exists"
            return
        if is_register_scoped_import(options) and _register_row_matches_gl_import(
            bank_account,
            entry_date=entry_date,
            abs_amount=amount_raw,
            side=side,
        ):
            row["action"] = "skip"
            row["skip_reason"] = "gl_register_exists"


def _side_and_amount(raw_amount: Decimal) -> tuple[str, Decimal]:
    if raw_amount >= 0:
        return SIDE_DEBIT, raw_amount
    return SIDE_CREDIT, abs(raw_amount)


def _resolve_amount_and_side(
    row: dict[str, str],
    mapping: dict[str, str | None],
) -> tuple[str | None, Decimal | None]:
    debit = parse_decimal(row_value(row, mapping, "debit"))
    credit = parse_decimal(row_value(row, mapping, "credit"))
    amount = parse_decimal(row_value(row, mapping, "amount"))
    if debit is not None and debit > 0:
        return SIDE_DEBIT, debit
    if credit is not None and credit > 0:
        return SIDE_CREDIT, credit
    if amount is not None:
        return _side_and_amount(amount)
    return None, None


def _row_from_section_parts(row: dict[str, str], current_account: str, parts: list[str]) -> dict[str, str]:
    if len(parts) >= len(_SECTION_COLUMNS):
        return {
            "__section_account__": current_account,
            "Date": parts[0],
            "Transaction Type": parts[1] if len(parts) > 1 else "",
            "Num": parts[2] if len(parts) > 2 else "",
            "Name": parts[3] if len(parts) > 3 else "",
            "Memo/Description": parts[4] if len(parts) > 4 else "",
            "Split": parts[5] if len(parts) > 5 else "",
            "Amount": parts[6] if len(parts) > 6 else "",
            "Balance": parts[7] if len(parts) > 7 else "",
        }
    cols = [row.get(f"col_{i}", "") for i in range(len(_SECTION_COLUMNS))]
    if any(cols):
        return {
            "__section_account__": current_account,
            "Date": cols[0],
            "Transaction Type": cols[1],
            "Num": cols[2],
            "Name": cols[3],
            "Memo/Description": cols[4],
            "Split": cols[5],
            "Amount": cols[6],
            "Balance": cols[7],
        }
    return {
        "__section_account__": current_account,
        "Date": parts[0] if parts else "",
        "Transaction Type": parts[1] if len(parts) > 1 else "",
        "Num": parts[2] if len(parts) > 2 else "",
        "Name": parts[3] if len(parts) > 3 else "",
        "Memo/Description": parts[4] if len(parts) > 4 else "",
        "Split": parts[5] if len(parts) > 5 else "",
        "Amount": parts[6] if len(parts) > 6 else "",
        "Balance": parts[7] if len(parts) > 7 else "",
    }


def _expand_section_rows(rows: list[dict[str, str]], headers: list[str]) -> list[dict[str, str]]:
    if "__section_account__" not in headers and not any(k.startswith("__") for k in headers):
        return rows
    expanded: list[dict[str, str]] = []
    current_account = ""
    for row in rows:
        if row.get("__section_account__"):
            current_account = row["__section_account__"]
        if row.get("__raw__"):
            parts = [p.strip() for p in row["__raw__"].split("|")]
            if fuzzy_find_header(parts, ("date",)) or normalize_header(parts[0]) == "date":
                continue
            pseudo = _row_from_section_parts(row, current_account, parts)
            if _is_footer_or_total_row(
                date_raw=pseudo.get("Date", ""),
                amount_raw=parse_decimal(pseudo.get("Amount", "")),
                tx_type=pseudo.get("Transaction Type", ""),
                memo=pseudo.get("Memo/Description", ""),
            ):
                continue
            expanded.append(pseudo)
        else:
            row = dict(row)
            if current_account and not row.get("__section_account__"):
                row["__section_account__"] = current_account
            expanded.append(row)
    return expanded


def _sort_rows_chronologically(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        rows,
        key=lambda row: (
            row.get("bank_account_id") or 0,
            str(row.get("entry_date") or ""),
            str(row.get("num") or row.get("number") or ""),
            row.get("row") or 0,
        ),
    )


def _build_effective_mapping(
    headers: list[str],
    rows: list[dict[str, str]],
    mapping: dict[str, str | None],
) -> dict[str, str | None]:
    effective_mapping = mapping or suggested_mapping(headers)
    if "__section_account__" in headers or any(r.get("__section_account__") for r in rows):
        effective_mapping = dict(effective_mapping)
        effective_mapping["section_account"] = "__section_account__"
    elif effective_mapping.get("section_account") is None and fuzzy_find_header(headers, ("account",)):
        effective_mapping = dict(effective_mapping)
        effective_mapping["section_account"] = fuzzy_find_header(headers, ("account", "account name"))
    return effective_mapping


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    options = effective_register_import_options(options)
    skip_duplicates = options.get("skip_duplicates", True) is not False
    update_existing = options.get("update_existing", True) is not False
    update_coa_balances = options.get("update_coa_balances", False) is True
    bank_sections_only = options.get("bank_sections_only", False) is not False and is_general_ledger(options)
    import_ap_sections = options.get("import_ap_sections") is not False and is_general_ledger(options)
    strict_balance_check = (
        options.get("strict_balance_check", False) is not False
        and is_general_ledger(options)
        and update_coa_balances
    )
    create_linked_documents = options.get("create_linked_documents", False) is not False
    allow_balance_mismatch = options.get("allow_balance_mismatch", False) is True
    ap_backfill_scan = options.get("ap_backfill_scan", False) is True

    gl_known_keys: frozenset[str] | set[str] | None = None
    gl_doc_index: dict[str, tuple[str, int, str]] | None = None
    if options.get("gl_known_keys") is not None:
        gl_known_keys = options["gl_known_keys"]
    should_prefetch_gl_duplicates = (
        gl_known_keys is None
        and create_linked_documents
        and (update_existing or skip_duplicates)
        and not options.get("bank_account_id")
    )
    if should_prefetch_gl_duplicates:
        gl_known_keys, gl_doc_index = prefetch_gl_import_state()
    elif gl_known_keys is None and create_linked_documents and (update_existing or skip_duplicates):
        # For register-scoped imports, avoid global duplicate prefetch/DB scans in preview.
        gl_known_keys = frozenset()

    rows = _expand_section_rows(rows, headers)
    effective_mapping = _build_effective_mapping(headers, rows, mapping)
    default_account = _default_bank_account(options)
    account_cache: dict[str, BankAccount | None] = {}

    def get_account(label: str) -> BankAccount | None:
        key = (label or "").strip()
        if not key:
            return None
        if key not in account_cache:
            account_cache[key] = resolve_bank_account(key)
        return account_cache[key]

    file_rows_loaded = len(rows)
    skipped_section_headers = 0
    skipped_non_bank_sections = 0
    parsed_transaction_rows = 0
    beginning_balance_rows_count = 0

    staged: list[dict[str, Any]] = []
    missing_accounts: set[str] = set()
    bb_seed_by_section: dict[str, Decimal] = {}

    for idx, row in enumerate(rows, start=1):
        section = row_value(row, effective_mapping, "section_account") or row.get("__section_account__", "")
        entry_date_raw = row_value(row, effective_mapping, "entry_date")
        if not entry_date_raw and headers and not (headers[0] or "").strip():
            fallback = row.get(headers[0], "") if headers else ""
            if _looks_like_date_cell(fallback):
                entry_date_raw = fallback
        side, abs_amount = _resolve_amount_and_side(row, effective_mapping)
        amount_raw = abs_amount
        tx_type_name = row_value(row, effective_mapping, "transaction_type")
        memo = row_value(row, effective_mapping, "memo")
        name = row_value(row, effective_mapping, "name")
        split_raw = row_value(row, effective_mapping, "split")
        supplier_col = row_value(row, effective_mapping, "supplier")
        customer_col = row_value(row, effective_mapping, "customer")
        num = row_value(row, effective_mapping, "num") or row_value(row, effective_mapping, "number")
        product_col = row_value(row, effective_mapping, "product_service")
        quantity_col = row_value(row, effective_mapping, "quantity")
        rate_col = row_value(row, effective_mapping, "rate")
        exchange_rate_col = row_value(row, effective_mapping, "exchange_rate")
        sales_rep_col = row_value(row, effective_mapping, "sales_rep")
        service_date_col = row_value(row, effective_mapping, "service_date")
        tax_code_col = row_value(row, effective_mapping, "tax_code")
        tax_amount_col = row_value(row, effective_mapping, "tax_amount")
        unit_col = row_value(row, effective_mapping, "unit")
        project_col = row_value(row, effective_mapping, "project")
        resolved_name = _resolve_entry_name(name, unit_col)

        if _is_gl_section_or_noise_row(
            row=row,
            headers=headers,
            effective_mapping=effective_mapping,
            entry_date_raw=entry_date_raw,
            tx_type_name=tx_type_name,
        ):
            skipped_section_headers += 1
            continue

        if _is_footer_or_total_row(
            date_raw=entry_date_raw,
            amount_raw=amount_raw,
            tx_type=tx_type_name,
            memo=memo,
        ):
            continue
        if not entry_date_raw and amount_raw is None and not tx_type_name:
            continue

        parsed_transaction_rows += 1
        if is_beginning_balance_type(tx_type_name):
            beginning_balance_rows_count += 1

        errors: list[str] = []
        warnings: list[str] = []
        action = "create"

        entry_date = _parse_date(entry_date_raw, options=options)
        bank_account = get_account(section)
        used_default_account = False
        if not bank_account and default_account:
            bank_account = default_account
            used_default_account = True
            if not section:
                section = f"{default_account.code} {default_account.name}"
        elif (
            default_account
            and bank_account
            and bank_account.id != default_account.id
            and options.get("bank_account_id")
        ):
            warnings.append(
                f"Row uses section account {bank_account.code}, not register page account {default_account.code}."
            )

        if bank_sections_only and bank_account:
            is_bank = is_bank_cash_account(bank_account)
            is_ap = import_ap_sections and is_ap_section_account(bank_account)
            if not is_bank and not is_ap:
                skipped_non_bank_sections += 1
                continue

        split_account, split_warning = resolve_split_account(split_raw)
        if not split_account and default_account and is_register_scoped_import(options):
            split_account = default_account
        ref_balance = parse_decimal(row_value(row, effective_mapping, "balance"))

        if is_beginning_balance_type(tx_type_name):
            action = "skip"
            if section and ref_balance is not None:
                bb_seed_by_section[section] = ref_balance
            if bank_account and ref_balance is not None:
                skyline_opening = bank_services.compute_account_balance(bank_account)
                delta = (skyline_opening - ref_balance).quantize(Decimal("0.01"))
                if abs(delta) > Decimal("0.01"):
                    msg = (
                        f"Beginning Balance {ref_balance.quantize(Decimal('0.01'))} differs from "
                        f"Skyline ending {skyline_opening} (delta {delta})."
                    )
                    if strict_balance_check and not allow_balance_mismatch:
                        errors.append(msg)
                    else:
                        warnings.append(msg)
        else:
            if not entry_date:
                errors.append("Invalid or missing date.")
            if amount_raw is None or side is None:
                errors.append("Invalid or missing amount.")
            if not bank_account:
                errors.append(
                    f"Bank account not found: {section or '(missing section — import from register page or name file with account code)'}"
                )
                if section:
                    missing_accounts.add(section)
            if not tx_type_name:
                errors.append("Missing transaction type.")
            if split_warning:
                warnings.append(split_warning)

        route_meta: dict[str, Any] = {}
        route_row = {
            "transaction_type": tx_type_name,
            "bank_account_code": bank_account.code if bank_account else "",
            "bank_account_id": bank_account.id if bank_account else None,
            "entry_date": entry_date.isoformat() if entry_date else entry_date_raw,
            "amount": str(amount_raw) if amount_raw is not None else "",
            "side": side or "",
            "num": num,
            "number": num,
            "split_account_id": split_account.id if split_account else None,
            "split_account_raw": split_raw,
            "entry_name": resolved_name,
            "memo": memo,
            "supplier": supplier_col,
            "customer": customer_col,
            "product_service": product_col,
            "quantity": quantity_col,
            "rate": rate_col,
            "exchange_rate": exchange_rate_col,
            "sales_rep": sales_rep_col,
            "service_date": service_date_col,
            "tax_code": tax_code_col,
            "tax_amount": tax_amount_col,
            "unit": unit_col,
            "project": project_col,
            "errors": errors,
        }
        fingerprint_key = build_gl_row_fingerprint(
            bank_code=bank_account.code if bank_account else "",
            entry_date=entry_date.isoformat() if entry_date else entry_date_raw,
            tx_type=tx_type_name,
            number=num,
            amount=str(amount_raw) if amount_raw is not None else "",
            side=side or "",
            entry_name=resolved_name,
            memo=memo,
            split_account_raw=split_raw,
        )
        register_receipt = allows_register_only_receipt(tx_type_name, options)
        if register_receipt and bank_account:
            route_meta = {
                "target_document": "register_only",
                "linked_summary": "Payment/Deposit → register history row",
                "idempotency_key": fingerprint_key,
                "match_action": "create",
            }
        elif create_linked_documents and not is_beginning_balance_type(tx_type_name):
            route_meta = preview_route(
                route_row,
                known_keys=gl_known_keys,
                doc_index=gl_doc_index,
                update_existing=update_existing,
                skip_duplicates=skip_duplicates,
            )
            tx_norm = normalize_header(tx_type_name)
            if bank_account and import_ap_sections and is_ap_section_account(bank_account):
                if tx_norm in {"bill_payment", "bill_payment_cheque"} or "bill payment" in (tx_type_name or "").lower():
                    route_meta = {
                        "target_document": "skip",
                        "linked_summary": "Bill payment imported from bank/cash section only",
                        "match_action": "skip",
                        "skip_reason": "ap_mirror_payment",
                    }
            elif bank_account and import_ap_sections and is_expense_mirror_section(bank_account):
                if tx_norm == "bill" or "bill payment" in (tx_type_name or "").lower():
                    route_meta = {
                        "target_document": "skip",
                        "linked_summary": "Mirror AP row skipped (bill accrual from AP section)",
                        "match_action": "skip",
                        "skip_reason": "expense_mirror_dedup",
                    }
            match_action = route_meta.get("match_action") or "create"
            if route_meta.get("target_document") == "skip" and not errors:
                action = "skip"
            elif match_action == "update" and not errors:
                action = "update"
            elif match_action == "skip" and not errors:
                action = "skip"
                row_skip_reason = route_meta.get("skip_reason")
                if row_skip_reason:
                    pass  # applied after staged append via route_meta
        elif not create_linked_documents and not is_beginning_balance_type(tx_type_name) and bank_account:
            route_meta = {
                "target_document": "register_only",
                "linked_summary": f"Register row ({tx_type_name})",
                "idempotency_key": fingerprint_key,
                "match_action": "create",
            }
        elif used_default_account and create_linked_documents and requires_linked_document(tx_type_name, options):
            warnings.append(
                f"Routable type '{tx_type_name}' assigned to default register account {bank_account.code if bank_account else '?'} — verify section/account column."
            )

        if (
            create_linked_documents
            and normalize_header(tx_type_name) == "transfer"
            and not errors
        ):
            xfer = resolve_transfer_target(split_account, split_raw, options)
            xfer_target = xfer["target_document"]
            if xfer_target == "error":
                errors.append(xfer.get("error_message") or xfer["linked_summary"])
                action = "error"
            else:
                route_meta["target_document"] = xfer_target
                route_meta["linked_summary"] = xfer["linked_summary"]

        staged_row = {
            "row": idx,
            "action": "error" if errors else action,
            "section_account": section,
            "bank_account_code": bank_account.code if bank_account else "",
            "bank_account_id": bank_account.id if bank_account else None,
            "entry_date": entry_date.isoformat() if entry_date else entry_date_raw,
            "transaction_type": tx_type_name,
            "num": num,
            "entry_name": resolved_name,
            "memo": memo,
            "supplier": supplier_col,
            "customer": customer_col,
            "product_service": product_col,
            "quantity": quantity_col,
            "rate": rate_col,
            "exchange_rate": exchange_rate_col,
            "sales_rep": sales_rep_col,
            "service_date": service_date_col,
            "tax_code": tax_code_col,
            "tax_amount": tax_amount_col,
            "unit": unit_col,
            "project": project_col,
            "split_account": split_account.code if split_account else split_raw,
            "split_account_raw": split_raw,
            "split_account_id": split_account.id if split_account else None,
            "side": side or "",
            "amount": str(amount_raw) if amount_raw is not None else "",
            "reference_balance": str(ref_balance) if ref_balance is not None else "",
            "target_document": route_meta.get("target_document", ""),
            "linked_summary": route_meta.get("linked_summary", ""),
            "idempotency_key": route_meta.get("idempotency_key", fingerprint_key),
            "match_action": route_meta.get("match_action", ""),
            "matched_document_id": route_meta.get("matched_document_id"),
            "matched_document_type": route_meta.get("matched_document_type"),
            "skip_reason": route_meta.get("skip_reason", ""),
            "errors": errors,
            "warnings": warnings,
        }
        if ap_backfill_scan:
            target_doc = str(route_meta.get("target_document") or "")
            if target_doc in {"bill", "bill_payment"} and staged_row["action"] == "create" and not errors:
                staged.append(staged_row)
            continue
        staged.append(staged_row)

    if ap_backfill_scan:
        return {
            "entity": ENTITY,
            "ap_backfill_scan": True,
            "parsed_rows": staged,
            "summary": {
                "file_rows_loaded": file_rows_loaded,
                "skipped_section_headers": skipped_section_headers,
                "skipped_non_bank_sections": skipped_non_bank_sections,
                "parsed_transaction_rows": parsed_transaction_rows,
                "beginning_balance_rows": beginning_balance_rows_count,
            },
        }

    preview: list[dict[str, Any]] = []
    running_by_section: dict[str, Decimal] = {}
    qb_ending_by_section: dict[str, Decimal] = {}
    existing_hashes: set[str] = set()
    register_full_row_dedup = options.get("register_full_row_dedup", False) is True
    register_fingerprints: set[str] = set()
    if register_full_row_dedup:
        reg_bank_ids: set[int] = set()
        for staged_row in staged:
            acct = get_account(str(staged_row.get("section_account") or ""))
            if not acct and staged_row.get("bank_account_id"):
                acct = get_account(str(staged_row.get("bank_account_code") or ""))
            if acct:
                reg_bank_ids.add(acct.id)
        register_fingerprints = _load_register_full_fingerprints(reg_bank_ids)
    doc_summary = {
        "expenses": 0,
        "journal_entries": 0,
        "bills": 0,
        "bill_payments": 0,
        "invoice_payments": 0,
        "transfers": 0,
        "balance_errors": 0,
    }

    for row in _sort_rows_chronologically(staged):
        section = str(row.get("section_account") or "")
        bank_account_id = row.get("bank_account_id")
        bank_account = get_account(section)
        if not bank_account and bank_account_id:
            bank_account = get_account(str(row.get("bank_account_code") or section))
        side = str(row.get("side") or "")
        amount_raw = parse_decimal(str(row.get("amount") or ""))
        ref_balance = parse_decimal(str(row.get("reference_balance") or ""))
        signed_amount = amount_raw if side == SIDE_DEBIT else (amount_raw * -1 if amount_raw is not None else None)
        computed_running: Decimal | None = None
        balance_delta: Decimal | None = None

        if (
            signed_amount is not None
            and section
            and ref_balance is not None
            and not is_beginning_balance_type(str(row.get("transaction_type") or ""))
        ):
            start = running_by_section.get(section)
            if start is None:
                if section in bb_seed_by_section:
                    start = bb_seed_by_section[section]
                else:
                    start = (
                        Decimal(str(bank_account.starting_balance or "0"))
                        if bank_account
                        else Decimal("0")
                    )
            elif not isinstance(start, Decimal):
                start = Decimal(str(start))
            computed_running = (start + signed_amount).quantize(Decimal("0.01"))
            running_by_section[section] = computed_running
            qb_ending_by_section[section] = ref_balance
            balance_delta = (computed_running - ref_balance).quantize(Decimal("0.01"))
            if abs(balance_delta) > Decimal("0.01"):
                msg = (
                    f"Running balance {computed_running} differs from QuickBooks balance "
                    f"{ref_balance.quantize(Decimal('0.01'))}."
                )
                if strict_balance_check and not allow_balance_mismatch:
                    row["errors"] = [*row.get("errors", []), msg]
                    row["action"] = "error"
                    doc_summary["balance_errors"] += 1
                else:
                    row["warnings"] = [*row.get("warnings", []), msg]

        if row.get("action") in {"create", "update"} and bank_account and amount_raw is not None and row.get("entry_date"):
            fp = _entry_fingerprint(
                bank_account.id,
                str(row.get("entry_date")),
                str(amount_raw),
                str(row.get("memo") or ""),
                row.get("split_account_id"),
                entry_name=str(row.get("entry_name") or ""),
                transaction_type=str(row.get("transaction_type") or ""),
            )
            _preview_apply_upsert_match(
                row,
                bank_account=bank_account,
                amount_raw=amount_raw,
                side=side,
                update_existing=update_existing,
                skip_duplicates=skip_duplicates,
                create_linked_documents=create_linked_documents,
                existing_hashes=existing_hashes,
                fp=fp,
                gl_known_keys=gl_known_keys,
                gl_doc_index=gl_doc_index,
                options=options,
                register_full_row_dedup=register_full_row_dedup,
                register_fingerprints=register_fingerprints,
            )
            existing_hashes.add(fp)

        target = str(row.get("target_document") or "")
        if row.get("action") in {"create", "update"}:
            if target == "expense":
                doc_summary["expenses"] += 1
            elif target == "journal_entry":
                doc_summary["journal_entries"] += 1
            elif target == "bill":
                doc_summary["bills"] += 1
            elif target == "bill_payment":
                doc_summary["bill_payments"] += 1
            elif target == "invoice_payment":
                doc_summary["invoice_payments"] += 1
            elif target == "transfer":
                doc_summary["transfers"] += 1

        preview.append(
            {
                **row,
                "computed_running_balance": str(computed_running) if computed_running is not None else "",
                "balance_delta": str(balance_delta) if balance_delta is not None else "",
                "creates": row.get("linked_summary") or row.get("target_document") or "register",
            }
        )

    balance_reconciliation: list[dict[str, str]] = []
    for section, qb_ending in qb_ending_by_section.items():
        account = get_account(section)
        if not account:
            continue
        skyline_ending = bank_services.compute_account_balance(account)
        balance_reconciliation.append(
            {
                "account_code": account.code,
                "account_name": getattr(account, "name", "") or str(section),
                "qb_ending_balance": str(qb_ending.quantize(Decimal("0.01"))),
                "skyline_ending_balance": str(skyline_ending),
                "difference": str((skyline_ending - qb_ending).quantize(Decimal("0.01"))),
            }
        )

    summary = summarize_preview_rows(preview)
    summary.update(doc_summary)
    summary["file_rows_loaded"] = file_rows_loaded
    summary["skipped_section_headers"] = skipped_section_headers
    summary["skipped_non_bank_sections"] = skipped_non_bank_sections
    summary["parsed_transaction_rows"] = parsed_transaction_rows
    summary["beginning_balance_rows"] = beginning_balance_rows_count
    if missing_accounts:
        summary["missing_accounts"] = len(missing_accounts)

    supplemental_block = _guard_supplemental_register_import(preview, options)
    if supplemental_block:
        summary["supplemental_import_blocked"] = supplemental_block

    return {
        "entity": ENTITY,
        "system_fields": system_fields_for_options(options),
        "suggested_mapping": suggested_mapping(headers, options),
        "column_mapping": effective_mapping,
        "rows": preview_slice(preview),
        "error_rows": preview_error_rows(preview),
        "total_rows": len(preview),
        "summary": summary,
        "parsed_rows": preview,
        "missing_accounts": sorted(missing_accounts),
        "balance_reconciliation": balance_reconciliation,
        "is_general_ledger": is_general_ledger(options),
        "records_only_mode": not update_coa_balances,
        "register_import_mode": is_register_scoped_import(options),
    }


def _sync_linked_register_metadata(row: dict[str, Any], result) -> None:
    """Persist GL column metadata on register rows created from linked documents."""
    if result.status != "created" or not result.document_id:
        return
    source_map = {
        "expense": BankRegisterEntry.SOURCE_EXPENSE,
        "journal_entry": BankRegisterEntry.SOURCE_JOURNAL,
        "bill_payment": BankRegisterEntry.SOURCE_BILL_PAYMENT,
        "invoice_payment": BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
        "transfer": BankRegisterEntry.SOURCE_TRANSFER,
    }
    source_type = source_map.get(result.document_type or "")
    if source_type:
        sync_register_import_metadata(row, source_type, int(result.document_id))


def _get_or_create_tx_type(name: str, user) -> BankTransactionType:
    label = (name or "Other").strip()[:100] or "Other"
    existing = BankTransactionType.objects.filter(name__iexact=label).first()
    if existing:
        return existing
    return BankTransactionType.objects.create(
        name=label,
        kind=qb_transaction_kind(label),
        created_by=user,
        updated_by=user,
    )


def _fallback_register_source_type(row: dict[str, Any]) -> str:
    target = str(row.get("target_document") or "")
    if not target:
        try:
            target = str(
                preview_route(
                    row,
                    update_existing=False,
                    skip_duplicates=False,
                ).get("target_document")
                or ""
            )
        except Exception:
            target = ""
    return _REGISTER_SOURCE_BY_ROUTE_TARGET.get(target, BankRegisterEntry.SOURCE_MANUAL)


def _build_balance_reconciliation(account_ids: set[int], qb_ending_by_account: dict[int, Decimal]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for account_id in sorted(account_ids):
        account = BankAccount.objects.filter(pk=account_id).first()
        if not account:
            continue
        skyline_ending = bank_services.compute_account_balance(account)
        qb_ending = qb_ending_by_account.get(account_id)
        qb_decimal = Decimal(str(qb_ending)) if qb_ending is not None else None
        rows.append(
            {
                "account_code": account.code,
                "account_name": account.name,
                "qb_ending_balance": str(qb_decimal.quantize(Decimal("0.01"))) if qb_decimal is not None else "",
                "skyline_ending_balance": str(skyline_ending),
                "difference": str((skyline_ending - qb_decimal).quantize(Decimal("0.01"))) if qb_decimal is not None else "",
            }
        )
    return rows


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    options = effective_register_import_options(options)
    supplemental_block = _guard_supplemental_register_import(parsed_rows, options)
    if supplemental_block:
        raise ValueError(supplemental_block)
    skip_duplicates = options.get("skip_duplicates", True) is not False
    update_existing = options.get("update_existing", True) is not False
    create_linked_documents = options.get("create_linked_documents", False) is not False
    watermark, freeze_balances = apply_import_balance_policy(options)

    gl_duplicate_keys: set[str] | None = None
    gl_doc_index: dict[str, tuple[str, int, str]] | None = None
    if create_linked_documents and (update_existing or skip_duplicates):
        keys_frozen, gl_doc_index = prefetch_gl_import_state()
        gl_duplicate_keys = set(keys_frozen)

    register_full_keys: set[tuple[int, date, Decimal, str, int | None, str]] | None = None
    register_loose_keys: set[tuple[int, date, Decimal, str]] | None = None
    gl_register_fingerprints: set[str] | None = None
    if skip_duplicates:
        bank_ids = {
            int(row["bank_account_id"])
            for row in parsed_rows
            if row.get("bank_account_id") is not None
        }
        register_full_keys, register_loose_keys = _load_existing_register_dedup_keys(bank_ids)
        if is_register_scoped_import(options):
            gl_register_fingerprints = _load_gl_register_fingerprints(bank_ids)

    # Register-page import: treat every row as new data. Pass an EMPTY known-keys
    # set to route_gl_row so it never short-circuits on GL duplicate markers, and
    # dedup only against full-column fingerprints from prior register imports.
    register_full_row_dedup = options.get("register_full_row_dedup", False) is True
    register_fingerprints: set[str] = set()
    if register_full_row_dedup:
        gl_duplicate_keys = set()
        reg_bank_ids = {
            int(row["bank_account_id"])
            for row in parsed_rows
            if row.get("bank_account_id") is not None
        }
        register_fingerprints = _load_register_full_fingerprints(reg_bank_ids)

    tx_type_cache: dict[str, BankTransactionType] = {}

    def cached_tx_type(name: str) -> BankTransactionType:
        label = (name or "Other").strip()[:100] or "Other"
        cached = tx_type_cache.get(label)
        if cached is not None:
            return cached
        created = _get_or_create_tx_type(label, user)
        tx_type_cache[label] = created
        return created

    created = updated = skipped = errors = 0
    error_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    affected_accounts: dict[int, int] = {}
    qb_ending_by_account: dict[int, Decimal] = {}
    doc_counts = {
        "expenses_created": 0,
        "journals_created": 0,
        "bills_created": 0,
        "bill_payments_created": 0,
        "invoice_payments_created": 0,
        "transfers_created": 0,
        "expenses_updated": 0,
        "journals_updated": 0,
        "bills_updated": 0,
        "bill_payments_updated": 0,
        "invoice_payments_updated": 0,
        "transfers_updated": 0,
    }

    for row in parsed_rows:
        ref_balance = parse_decimal(str(row.get("reference_balance") or ""))
        bank_account_id = row.get("bank_account_id")
        if ref_balance is not None and bank_account_id:
            qb_ending_by_account[int(bank_account_id)] = ref_balance

    for row in _sort_rows_chronologically(parsed_rows):
        if row.get("action") == "skip":
            skipped += 1
            continue
        if row.get("errors"):
            errors += 1
            error_rows.append(row)
            continue

        if is_beginning_balance_type(str(row.get("transaction_type") or "")):
            skipped += 1
            continue

        if register_full_row_dedup:
            register_fp = str(row.get("register_row_fingerprint") or "") or build_register_row_fingerprint(row)
            if register_fp in register_fingerprints:
                skipped += 1
                continue
            # Stamp so the created register row persists its full-column identity
            # for exact re-import dedup. Do NOT add to register_fingerprints here:
            # identical lines within the same fresh import must all be created.
            row["raw_row_fingerprint"] = register_fp

        tx_type_name = str(row.get("transaction_type") or "")
        if row.get("action") == "update" and create_linked_documents and not allows_register_only_receipt(tx_type_name, options) and row.get("target_document") != "register_only":
            result = route_gl_row(
                row,
                user,
                known_keys=gl_duplicate_keys,
                doc_index=gl_doc_index,
                update_existing=update_existing,
                skip_duplicates=skip_duplicates,
                register_import=register_full_row_dedup,
            )
            if result.status == "updated":
                updated += 1
                key = str(row.get("idempotency_key") or "")
                if key and gl_duplicate_keys is not None:
                    gl_duplicate_keys.add(key)
                doc_type = result.document_type or ""
                if doc_type == "expense":
                    doc_counts["expenses_updated"] += 1
                elif doc_type == "journal_entry":
                    doc_counts["journals_updated"] += 1
                elif doc_type == "bill":
                    doc_counts["bills_updated"] += 1
                elif doc_type == "bill_payment":
                    doc_counts["bill_payments_updated"] += 1
                elif doc_type == "invoice_payment":
                    doc_counts["invoice_payments_updated"] += 1
                elif doc_type == "transfer":
                    doc_counts["transfers_updated"] += 1
            elif result.status == "error":
                errors += 1
                error_rows.append({**row, "errors": [result.message or "Update failed."]})
            else:
                skipped += 1
            continue
        if create_linked_documents and not allows_register_only_receipt(tx_type_name, options) and row.get("target_document") != "register_only":
            bank_account = None
            bank_account_id = row.get("bank_account_id")
            if bank_account_id:
                bank_account = BankAccount.objects.filter(pk=int(bank_account_id)).first()
            if not bank_account:
                bank_account = resolve_bank_account(str(row.get("section_account") or row.get("bank_account_code") or ""))
            entry_date = _parse_date(str(row.get("entry_date") or ""), options=options)
            side = str(row.get("side") or SIDE_DEBIT)
            abs_amount = parse_decimal(str(row.get("amount") or ""))
            if (
                skip_duplicates
                and not update_existing
                and bank_account
                and entry_date
                and abs_amount is not None
                and _register_row_exists(
                    bank_account,
                    entry_date=entry_date,
                    abs_amount=abs_amount,
                    memo=str(row.get("memo") or ""),
                    side=side,
                    split_account_id=row.get("split_account_id"),
                    existing_full_keys=register_full_keys,
                    existing_loose_keys=register_loose_keys,
                )
            ):
                skipped += 1
                continue
            result = route_gl_row(
                row,
                user,
                known_keys=gl_duplicate_keys,
                doc_index=gl_doc_index,
                update_existing=update_existing,
                skip_duplicates=skip_duplicates,
                register_import=register_full_row_dedup,
            )
            if result.status == "skipped":
                skipped += 1
                continue
            if result.status == "updated":
                updated += 1
                idempotency_key = str(row.get("idempotency_key") or "")
                if idempotency_key and gl_duplicate_keys is not None:
                    gl_duplicate_keys.add(idempotency_key)
                doc_type = result.document_type or ""
                if doc_type == "expense":
                    doc_counts["expenses_updated"] += 1
                elif doc_type == "journal_entry":
                    doc_counts["journals_updated"] += 1
                elif doc_type == "bill":
                    doc_counts["bills_updated"] += 1
                elif doc_type == "bill_payment":
                    doc_counts["bill_payments_updated"] += 1
                elif doc_type == "invoice_payment":
                    doc_counts["invoice_payments_updated"] += 1
                elif doc_type == "transfer":
                    doc_counts["transfers_updated"] += 1
                continue
            if result.status == "error":
                errors += 1
                error_rows.append({**row, "errors": [result.message or "Route failed."]})
                continue
            created += 1
            _sync_linked_register_metadata(row, result)
            idempotency_key = str(row.get("idempotency_key") or "")
            if idempotency_key and gl_duplicate_keys is not None:
                gl_duplicate_keys.add(idempotency_key)
            bank_account_id = row.get("bank_account_id")
            if bank_account_id:
                affected_accounts[int(bank_account_id)] = affected_accounts.get(int(bank_account_id), 0) + 1
            doc_type = result.document_type or ""
            if doc_type == "expense":
                doc_counts["expenses_created"] += 1
            elif doc_type == "journal_entry":
                doc_counts["journals_created"] += 1
            elif doc_type == "bill":
                doc_counts["bills_created"] += 1
            elif doc_type == "bill_payment":
                doc_counts["bill_payments_created"] += 1
            elif doc_type == "invoice_payment":
                doc_counts["invoice_payments_created"] += 1
            elif doc_type == "transfer":
                doc_counts["transfers_created"] += 1
            continue

        bank_account = None
        bank_account_id = row.get("bank_account_id")
        if bank_account_id:
            bank_account = BankAccount.objects.filter(pk=int(bank_account_id)).first()
        if not bank_account:
            bank_account = resolve_bank_account(str(row.get("section_account") or row.get("bank_account_code") or ""))
        if not bank_account:
            errors += 1
            error_rows.append({**row, "errors": ["Bank account not found on commit."]})
            continue
        entry_date = _parse_date(str(row.get("entry_date") or ""), options=options)
        side = str(row.get("side") or SIDE_DEBIT)
        abs_amount = parse_decimal(str(row.get("amount") or ""))
        if not entry_date or abs_amount is None:
            errors += 1
            error_rows.append(row)
            continue

        split_label = str(row.get("split_account_raw") or row.get("split_account") or "")
        split_account, _ = resolve_split_account(split_label)
        if not split_account and is_register_scoped_import(options):
            split_account = bank_account
        memo = str(row.get("memo") or "")
        fp = _entry_fingerprint(
            bank_account.id,
            entry_date.isoformat(),
            str(abs_amount),
            memo,
            split_account.id if split_account else None,
            entry_name=str(row.get("entry_name") or ""),
            transaction_type=str(row.get("transaction_type") or ""),
        )
        if row.get("action") == "update":
            register = BankRegisterEntry.objects.filter(
                bank_account=bank_account,
                entry_date=entry_date,
                amount=abs_amount,
                side=side,
            ).first()
            if register:
                register.memo = memo[:5000]
                register.entry_name = str(row.get("entry_name") or "")[:500]
                meta_kwargs = register_create_kwargs_from_import_row(row)
                update_fields = ["memo", "entry_name"]
                if meta_kwargs.get("ref_number"):
                    register.ref_number = meta_kwargs["ref_number"]
                    update_fields.append("ref_number")
                if meta_kwargs.get("unit_label"):
                    register.unit_label = meta_kwargs["unit_label"]
                    update_fields.append("unit_label")
                if meta_kwargs.get("qb_extra"):
                    register.qb_extra = meta_kwargs["qb_extra"]
                    update_fields.append("qb_extra")
                register.save(update_fields=update_fields)
                updated += 1
                seen.add(fp)
                continue
        if skip_duplicates and (
            fp in seen
            or _register_row_exists(
                bank_account,
                entry_date=entry_date,
                abs_amount=abs_amount,
                memo=memo,
                side=side,
                split_account_id=split_account.id if split_account else None,
                existing_full_keys=register_full_keys,
                existing_loose_keys=register_loose_keys,
            )
            or (
                is_register_scoped_import(options)
                and _register_row_matches_gl_import(
                    bank_account,
                    entry_date=entry_date,
                    abs_amount=abs_amount,
                    side=side,
                )
            )
        ):
            skipped += 1
            seen.add(fp)
            continue
        if (
            skip_duplicates
            and is_register_scoped_import(options)
            and gl_register_fingerprints is not None
        ):
            gl_fp = build_gl_row_fingerprint_from_row(
                {
                    "bank_account_code": bank_account.code,
                    "entry_date": str(entry_date),
                    "transaction_type": str(row.get("transaction_type") or ""),
                    "num": str(row.get("num") or row.get("number") or ""),
                    "amount": str(abs_amount if side == SIDE_DEBIT else -abs_amount),
                    "side": side,
                    "entry_name": str(row.get("entry_name") or ""),
                    "memo": memo,
                    "split_account_raw": split_label,
                }
            )
            if gl_fp in gl_register_fingerprints:
                skipped += 1
                seen.add(fp)
                continue
        seen.add(fp)

        tx_type = cached_tx_type(str(row.get("transaction_type") or "Other"))
        meta_kwargs = register_create_kwargs_from_import_row(row)
        product_service = _resolve_product_service(str(row.get("product_service") or ""), user)
        create_kwargs: dict[str, Any] = {
            "bank_account": bank_account,
            "entry_date": entry_date,
            "transaction_type": tx_type,
            "entry_name": str(row.get("entry_name") or "")[:500],
            "memo": memo,
            "chart_account": split_account,
            "side": side,
            "amount": abs_amount,
            "source_type": _fallback_register_source_type(row),
            "created_by": user,
            **meta_kwargs,
        }
        if product_service:
            create_kwargs["product_service"] = product_service
        import_rate = parse_decimal(str(row.get("exchange_rate") or ""))
        if import_rate is not None and import_rate > 0:
            create_kwargs["exchange_rate"] = import_rate
        BankRegisterEntry.objects.create(**create_kwargs)
        if register_full_keys is not None and register_loose_keys is not None:
            register_full_keys.add(
                _register_dedup_key(
                    bank_account.id,
                    entry_date,
                    abs_amount,
                    memo,
                    split_account.id if split_account else None,
                    side,
                )
            )
            register_loose_keys.add(_register_dedup_key_loose(bank_account.id, entry_date, abs_amount, side))
        created += 1
        affected_accounts[bank_account.id] = affected_accounts.get(bank_account.id, 0) + 1

    frozen_register_rows = finalize_import_balance_policy(watermark=watermark, freeze=freeze_balances)
    bank_services._RECEPTIONIST_TOTAL_CACHE.clear()
    balance_reconciliation = _build_balance_reconciliation(set(affected_accounts.keys()), qb_ending_by_account)

    return {
        "entity": ENTITY,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "error_rows": preview_slice(error_rows, 100),
        "affected_account_ids": sorted(affected_accounts.keys()),
        "affected_accounts": [
            {"bank_account_id": account_id, "entries_created": count}
            for account_id, count in sorted(affected_accounts.items())
        ],
        "balance_reconciliation": balance_reconciliation,
        "frozen_register_rows": frozen_register_rows,
        "coa_balances_unchanged": freeze_balances,
        **doc_counts,
    }


def template_csv() -> str:
    return """Account,Date,Transaction Type,Num,Name,Memo/Description,Split,Amount,Balance
11201 NBE EGP,2026-01-15,Deposit,,Guest payment,Opening deposit,Opening balance equity,1000.00,1000.00
"""


def register_template_csv() -> str:
    return """Date,Transaction Type,unit 5,Memo/Description,Category,Product,Debit,Credit,Amount,Recorded At
02/06/2026,Payment,Cash customer EGP: Unit8,Booking payment,,,800,,800,07/06/2026 11:32:07
"""
