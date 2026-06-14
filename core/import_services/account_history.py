"""Account History register import from QuickBooks exports."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.import_services.account_resolve import resolve_bank_account, resolve_split_account
from core.import_services.base import (
    build_suggested_mapping,
    fuzzy_find_header,
    normalize_header,
    parse_decimal,
    preview_error_rows,
    preview_slice,
    row_value,
    summarize_preview_rows,
)
from core.import_services.qb_label_maps import qb_transaction_kind
from core.models import BankAccount, BankRegisterEntry, BankTransactionType

ENTITY = "account_history"

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "entry_date": ("date",),
    "transaction_type": ("transaction type", "txn type"),
    "num": ("num", "no", "ref no", "reference"),
    "name": ("name", "payee", "customer"),
    "memo": ("memo/description", "memo", "memo description"),
    "split": ("split", "split account", "category"),
    "debit": ("debit",),
    "credit": ("credit",),
    "amount": ("amount",),
    "balance": ("balance", "running balance"),
    "section_account": ("__section_account__", "account", "account name"),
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


def suggested_mapping(headers: list[str]) -> dict[str, str | None]:
    mapping = build_suggested_mapping(headers, FIELD_ALIASES)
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


def _parse_date(raw: str) -> date | None:
    value = (raw or "").strip()
    if not value:
        return None
    if re.fullmatch(r"\d+\.?\d*", value):
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _is_footer_or_total_row(*, date_raw: str, amount_raw: Decimal | None, tx_type: str, memo: str) -> bool:
    upper_date = (date_raw or "").upper()
    upper_tx = (tx_type or "").upper()
    upper_memo = (memo or "").upper()
    if upper_date.startswith("TOTAL") or upper_tx.startswith("TOTAL"):
        return True
    if "GMT" in upper_date or "GMT" in upper_memo:
        return True
    if not date_raw and amount_raw is None and not tx_type:
        return True
    return False


def _entry_fingerprint(
    bank_account_id: int,
    entry_date: str,
    amount: str,
    memo: str,
    split_id: int | None,
) -> str:
    raw = f"{bank_account_id}|{entry_date}|{amount}|{memo}|{split_id or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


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
    """Build a pseudo-row from pipe-split or col_N fallback."""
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


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    skip_duplicates = options.get("skip_duplicates", True) is not False
    rows = _expand_section_rows(rows, headers)
    effective_mapping = mapping or suggested_mapping(headers)
    if "__section_account__" in headers or any(r.get("__section_account__") for r in rows):
        effective_mapping = dict(effective_mapping)
        effective_mapping["section_account"] = "__section_account__"
    elif effective_mapping.get("section_account") is None and fuzzy_find_header(headers, ("account",)):
        effective_mapping = dict(effective_mapping)
        effective_mapping["section_account"] = fuzzy_find_header(headers, ("account", "account name"))

    elif effective_mapping.get("section_account") is None and fuzzy_find_header(headers, ("account",)):
        effective_mapping = dict(effective_mapping)
        effective_mapping["section_account"] = fuzzy_find_header(headers, ("account", "account name"))

    default_account = _default_bank_account(options)
    existing_hashes: set[str] = set()
    preview: list[dict[str, Any]] = []
    missing_accounts: set[str] = set()
    running_by_section: dict[str, Decimal] = {}

    for idx, row in enumerate(rows, start=1):
        section = row_value(row, effective_mapping, "section_account") or row.get("__section_account__", "")
        entry_date_raw = row_value(row, effective_mapping, "entry_date")
        if not entry_date_raw and headers and not (headers[0] or "").strip():
            entry_date_raw = row.get(headers[0], "") if headers else ""
        side, abs_amount = _resolve_amount_and_side(row, effective_mapping)
        amount_raw = abs_amount
        tx_type_name = row_value(row, effective_mapping, "transaction_type")
        memo = row_value(row, effective_mapping, "memo")
        name = row_value(row, effective_mapping, "name")
        split_raw = row_value(row, effective_mapping, "split")

        if _is_footer_or_total_row(
            date_raw=entry_date_raw,
            amount_raw=amount_raw,
            tx_type=tx_type_name,
            memo=memo,
        ):
            continue
        if not entry_date_raw and amount_raw is None and not tx_type_name:
            continue

        entry_date = _parse_date(entry_date_raw)
        bank_account = resolve_bank_account(section) if section else None
        if not bank_account and default_account:
            bank_account = default_account
            if not section:
                section = f"{default_account.code} {default_account.name}"
        split_account, split_warning = resolve_split_account(split_raw)

        errors: list[str] = []
        warnings: list[str] = []
        if not entry_date:
            errors.append("Invalid or missing date.")
        if amount_raw is None or side is None:
            errors.append("Invalid or missing amount.")
        if not bank_account:
            errors.append(f"Bank account not found: {section or '(missing section — import from register page or name file with account code)'}")
            if section:
                missing_accounts.add(section)
        if not tx_type_name:
            errors.append("Missing transaction type.")
        if split_warning:
            warnings.append(split_warning)

        action = "create"
        if bank_account and entry_date and amount_raw is not None and side is not None:
            fp = _entry_fingerprint(
                bank_account.id,
                entry_date.isoformat(),
                str(amount_raw),
                memo,
                split_account.id if split_account else None,
            )
            if skip_duplicates and fp in existing_hashes:
                action = "skip"
            elif skip_duplicates and BankRegisterEntry.objects.filter(
                bank_account=bank_account,
                entry_date=entry_date,
                amount=amount_raw,
                memo=memo,
                chart_account=split_account,
                side=side,
            ).exists():
                action = "skip"
            existing_hashes.add(fp)

        ref_balance = parse_decimal(row_value(row, effective_mapping, "balance"))
        signed_amount = amount_raw if side == SIDE_DEBIT else (amount_raw * -1 if amount_raw is not None else None)
        if signed_amount is not None and section and ref_balance is not None:
            start = running_by_section.get(section)
            if start is None:
                start = bank_account.starting_balance if bank_account else Decimal("0")
            running = start + signed_amount
            running_by_section[section] = running
            if abs(running - ref_balance) > Decimal("0.01"):
                warnings.append(
                    f"Running balance {running.quantize(Decimal('0.01'))} differs from QuickBooks balance {ref_balance}."
                )

        preview.append(
            {
                "row": idx,
                "action": "error" if errors else action,
                "section_account": section,
                "bank_account_code": bank_account.code if bank_account else "",
                "bank_account_id": bank_account.id if bank_account else None,
                "entry_date": entry_date.isoformat() if entry_date else entry_date_raw,
                "transaction_type": tx_type_name,
                "entry_name": name,
                "memo": memo,
                "split_account": split_account.code if split_account else split_raw,
                "split_account_raw": split_raw,
                "side": side or "",
                "amount": str(amount_raw) if amount_raw is not None else "",
                "reference_balance": str(ref_balance) if ref_balance is not None else "",
                "errors": errors,
                "warnings": warnings,
            }
        )

    summary = summarize_preview_rows(preview)
    if missing_accounts:
        summary["missing_accounts"] = len(missing_accounts)

    return {
        "entity": ENTITY,
        "system_fields": SYSTEM_FIELDS,
        "suggested_mapping": suggested_mapping(headers),
        "column_mapping": effective_mapping,
        "rows": preview_slice(preview),
        "error_rows": preview_error_rows(preview),
        "total_rows": len(preview),
        "summary": summary,
        "parsed_rows": preview,
        "missing_accounts": sorted(missing_accounts),
    }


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


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    skip_duplicates = options.get("skip_duplicates", True) is not False
    created = skipped = errors = 0
    error_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    affected_accounts: dict[int, int] = {}

    for row in parsed_rows:
        if row.get("action") == "skip":
            skipped += 1
            continue
        if row.get("errors"):
            errors += 1
            error_rows.append(row)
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
        entry_date = _parse_date(str(row.get("entry_date") or ""))
        side = str(row.get("side") or SIDE_DEBIT)
        abs_amount = parse_decimal(str(row.get("amount") or ""))
        if not entry_date or abs_amount is None:
            errors += 1
            error_rows.append(row)
            continue

        split_label = str(row.get("split_account_raw") or row.get("split_account") or "")
        split_account, _ = resolve_split_account(split_label)
        memo = str(row.get("memo") or "")
        fp = _entry_fingerprint(
            bank_account.id,
            entry_date.isoformat(),
            str(abs_amount),
            memo,
            split_account.id if split_account else None,
        )
        if skip_duplicates and (
            fp in seen
            or BankRegisterEntry.objects.filter(
                bank_account=bank_account,
                entry_date=entry_date,
                amount=abs_amount,
                memo=memo,
                chart_account=split_account,
                side=side,
            ).exists()
        ):
            skipped += 1
            seen.add(fp)
            continue
        seen.add(fp)

        tx_type = _get_or_create_tx_type(str(row.get("transaction_type") or "Other"), user)
        BankRegisterEntry.objects.create(
            bank_account=bank_account,
            entry_date=entry_date,
            transaction_type=tx_type,
            entry_name=str(row.get("entry_name") or "")[:500],
            memo=memo,
            chart_account=split_account,
            side=side,
            amount=abs_amount,
            source_type=BankRegisterEntry.SOURCE_MANUAL,
            created_by=user,
        )
        created += 1
        affected_accounts[bank_account.id] = affected_accounts.get(bank_account.id, 0) + 1

    return {
        "entity": ENTITY,
        "created": created,
        "skipped": skipped,
        "errors": errors,
        "error_rows": preview_slice(error_rows, 100),
        "affected_account_ids": sorted(affected_accounts.keys()),
        "affected_accounts": [
            {"bank_account_id": account_id, "entries_created": count}
            for account_id, count in sorted(affected_accounts.items())
        ],
    }


def template_csv() -> str:
    return """Account,Date,Transaction Type,Num,Name,Memo/Description,Split,Amount,Balance
11201 NBE EGP,2026-01-15,Deposit,,Guest payment,Opening deposit,Opening balance equity,1000.00,1000.00
"""
