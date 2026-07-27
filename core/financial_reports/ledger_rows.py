"""Shared ledger row collection for GL and transaction list reports."""

from __future__ import annotations

import logging
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.financial_reports.account_scope import account_scope_codes, filter_register_queryset
from core.financial_reports.schemas import BaseReportParams
from core.models import BankRegisterEntry, JournalEntryLine

logger = logging.getLogger(__name__)
TWO = Decimal("0.01")


def _quantize(value: Decimal | int | str | None) -> Decimal:
    return Decimal(str(value or "0")).quantize(TWO, rounding=ROUND_HALF_UP)


def _register_row(entry: BankRegisterEntry) -> dict[str, Any]:
    debit = _quantize(entry.amount) if entry.side == SIDE_DEBIT else Decimal("0")
    credit = _quantize(entry.amount) if entry.side == SIDE_CREDIT else Decimal("0")
    description = entry.memo or entry.entry_name or ""
    transaction_type = entry.transaction_type.name if entry.transaction_type_id else ""
    return {
        "entry_date": entry.entry_date.isoformat(),
        "source": entry.source_type or "register",
        "transaction_type": transaction_type or entry.get_source_type_display() or "Register",
        "reference": str(entry.id),
        "account_id": entry.bank_account_id,
        "account_code": entry.bank_account.code if entry.bank_account_id else "",
        "account_name": entry.bank_account.name if entry.bank_account_id else "",
        "description": description,
        "memo": entry.memo or "",
        "journal_no": "",
        "debit": str(debit),
        "credit": str(credit),
        "balance": "",
        "_sort_date": entry.entry_date,
        "_sort_id": entry.id,
        "_sort_source": 0,
    }


def _journal_row(line: JournalEntryLine) -> dict[str, Any]:
    je = line.journal_entry
    description = line.description or je.memo or ""
    return {
        "entry_date": je.journal_date.isoformat(),
        "source": "journal",
        "transaction_type": "Journal Entry",
        "reference": f"JE-{je.journal_no}",
        "account_id": line.bank_account_id,
        "account_code": line.bank_account.code if line.bank_account_id else "",
        "account_name": line.bank_account.name if line.bank_account_id else "",
        "description": description,
        "memo": je.memo or line.description or "",
        "journal_no": str(je.journal_no or ""),
        "debit": str(_quantize(Decimal(str(line.debit or "0")))),
        "credit": str(_quantize(Decimal(str(line.credit or "0")))),
        "balance": "",
        "_sort_date": je.journal_date,
        "_sort_id": line.id,
        "_sort_source": 1,
    }


def _supplement_receptionist_rows(
    params: BaseReportParams,
    posted_receptionist_ids: set[int],
) -> list[dict[str, Any]]:
    """Add virtual receptionist rows not yet posted to BankRegisterEntry."""
    from core.bank_services import _receptionist_register_rows
    from core.receptionist_register_services import _receptionist_target_account

    account = _receptionist_target_account()
    if not account:
        return []

    supplemental: list[dict[str, Any]] = []
    for rec in _receptionist_register_rows(date_from=params.from_date, date_to=params.to_date):
        raw_id = str(rec.get("id") or "")
        if not raw_id.startswith("r-"):
            continue
        try:
            txn_id = int(raw_id.replace("r-", ""))
        except ValueError:
            continue
        if txn_id in posted_receptionist_ids:
            continue
        entry_d = date.fromisoformat(str(rec["entry_date"]))
        debit = Decimal(str(rec.get("debit") or "0"))
        credit = Decimal(str(rec.get("credit") or "0"))
        supplemental.append(
            {
                "entry_date": entry_d.isoformat(),
                "source": "receptionist",
                "transaction_type": "Receptionist Payment",
                "reference": raw_id,
                "account_code": account.code,
                "account_name": account.name,
                "description": rec.get("name") or rec.get("memo") or "Receptionist payment",
                "memo": rec.get("memo") or "",
                "journal_no": "",
                "debit": str(_quantize(debit)),
                "credit": str(_quantize(credit)),
                "balance": "",
                "_sort_date": entry_d,
                "_sort_id": txn_id,
                "_sort_source": 2,
            }
        )
    return supplemental


def _matches_search(row: dict[str, Any], search: str) -> bool:
    if not search:
        return True
    fields = (
        "description",
        "account_code",
        "account_name",
        "transaction_type",
        "source",
        "reference",
    )
    return any(search in str(row.get(field) or "").lower() for field in fields)


def _matches_transaction_type(row: dict[str, Any], transaction_type: str) -> bool:
    if not transaction_type:
        return True
    needle = transaction_type.strip().lower()
    if not needle:
        return True
    return needle in {
        str(row.get("source") or "").lower(),
        str(row.get("transaction_type") or "").lower().replace(" ", "_"),
    }


def collect_ledger_rows(params: BaseReportParams) -> list[dict[str, Any]]:
    """Merge register entries, journal lines, and supplemental receptionist activity."""
    rows: list[dict[str, Any]] = []
    account_filter = params.account_id
    scope_codes = account_scope_codes(params)
    search = (params.filters.get("search") or "").strip().lower()
    transaction_type_filter = str(params.filters.get("transaction_type") or "").strip().lower()
    posted_receptionist_ids: set[int] = set()

    register_qs = (
        BankRegisterEntry.objects.filter(
            entry_date__gte=params.from_date,
            entry_date__lte=params.to_date,
        )
        .select_related("bank_account", "transaction_type")
        .order_by("entry_date", "id")
    )
    if account_filter:
        register_qs = register_qs.filter(bank_account_id=account_filter)
    register_qs = filter_register_queryset(register_qs, params)

    for entry in register_qs:
        if entry.source_type == BankRegisterEntry.SOURCE_RECEPTIONIST and entry.source_id:
            posted_receptionist_ids.add(int(entry.source_id))
        row = _register_row(entry)
        if not _matches_search(row, search):
            continue
        if not _matches_transaction_type(row, transaction_type_filter):
            continue
        rows.append(row)

    journal_qs = (
        JournalEntryLine.objects.filter(
            journal_entry__journal_date__gte=params.from_date,
            journal_entry__journal_date__lte=params.to_date,
            journal_entry__voided_at__isnull=True,
        )
        .select_related("journal_entry", "bank_account")
        .order_by("journal_entry__journal_date", "line_no", "id")
    )
    if account_filter:
        journal_qs = journal_qs.filter(bank_account_id=account_filter)
    if scope_codes:
        journal_qs = journal_qs.filter(bank_account__code__in=scope_codes)

    for line in journal_qs:
        row = _journal_row(line)
        if not _matches_search(row, search):
            continue
        if not _matches_transaction_type(row, transaction_type_filter):
            continue
        rows.append(row)

    if not account_filter and (not scope_codes or "11107" in scope_codes):
        try:
            rows.extend(
                row
                for row in _supplement_receptionist_rows(params, posted_receptionist_ids)
                if _matches_search(row, search)
                and _matches_transaction_type(row, transaction_type_filter)
            )
        except Exception:  # noqa: BLE001 - supplemental rows must never break the report
            logger.exception("Receptionist supplement failed; continuing without it.")

    return rows


def apply_ledger_sort(rows: list[dict[str, Any]], sort_by: str | None, sort_dir: str) -> list[dict[str, Any]]:
    if not sort_by:
        rows.sort(key=lambda item: (item["_sort_date"], item["_sort_source"], item["_sort_id"]))
        return rows
    reverse = sort_dir == "desc"

    def key(item: dict[str, Any]) -> tuple[Any, ...]:
        if sort_by in {"debit", "credit", "balance"}:
            return (Decimal(item.get(sort_by) or "0"), item.get("entry_date", ""))
        return (str(item.get(sort_by, "")).lower(), item.get("entry_date", ""))

    return sorted(rows, key=key, reverse=reverse)


def strip_ledger_sort_keys(rows: list[dict[str, Any]]) -> None:
    for row in rows:
        row.pop("_sort_date", None)
        row.pop("_sort_id", None)
        row.pop("_sort_source", None)
