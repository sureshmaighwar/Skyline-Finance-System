"""Detect QuickBooks export type from file headers and title rows."""

from __future__ import annotations

import csv
import io
from typing import Any

from core.import_services.base import normalize_header

EXPORT_CHART_OF_ACCOUNTS = "chart_of_accounts"
EXPORT_ACCOUNT_HISTORY = "account_history"
EXPORT_SUPPLIERS = "suppliers"
EXPORT_JOURNAL = "journal_entries"
EXPORT_EXPENSES = "expenses"
EXPORT_BILLS = "bills"
EXPORT_TRANSFERS = "transfers"
EXPORT_SUPPLIER_TRANSACTIONS = "supplier_transactions"
EXPORT_UNKNOWN = "unknown"

ENTITY_LABELS: dict[str, str] = {
    EXPORT_CHART_OF_ACCOUNTS: "QuickBooks Account List",
    EXPORT_ACCOUNT_HISTORY: "QuickBooks Account History",
    EXPORT_SUPPLIERS: "QuickBooks Suppliers",
    EXPORT_SUPPLIER_TRANSACTIONS: "QuickBooks Transaction List by Supplier",
    EXPORT_JOURNAL: "Journal entries CSV",
    EXPORT_EXPENSES: "QuickBooks Expenses",
    EXPORT_BILLS: "QuickBooks Bills",
    EXPORT_TRANSFERS: "QuickBooks Transfers",
}

IMPORT_ENTITY_TO_EXPORT: dict[str, str] = {
    "chart_of_accounts": EXPORT_CHART_OF_ACCOUNTS,
    "account_history": EXPORT_ACCOUNT_HISTORY,
    "suppliers": EXPORT_SUPPLIERS,
    "supplier_transactions": EXPORT_SUPPLIER_TRANSACTIONS,
    "journal_entries": EXPORT_JOURNAL,
    "expenses": EXPORT_EXPENSES,
    "bills": EXPORT_BILLS,
    "transfers": EXPORT_TRANSFERS,
}

IMPORT_BUTTON_HINTS: dict[str, str] = {
    EXPORT_CHART_OF_ACCOUNTS: "Chart of Accounts → Import accounts (Account List)",
    EXPORT_ACCOUNT_HISTORY: "Chart of Accounts → Import account history (register)",
    EXPORT_SUPPLIERS: "Suppliers → Import",
    EXPORT_SUPPLIER_TRANSACTIONS: "Suppliers → Import transactions",
    EXPORT_JOURNAL: "Journal Entries → Import from file",
    EXPORT_EXPENSES: "Expenses → Import",
    EXPORT_BILLS: "Bills → Import",
    EXPORT_TRANSFERS: "Transfers → Import",
}


def _header_set(headers: list[str]) -> set[str]:
    return {normalize_header(h) for h in headers if (h or "").strip()}


_OLE_MAGIC = b"\xd0\xcf\x11\xe0"


def _is_binary_spreadsheet(file_bytes: bytes) -> bool:
    """True for binary BIFF/OLE spreadsheets (must not be parsed as CSV text)."""
    if not file_bytes:
        return False
    if file_bytes.startswith(_OLE_MAGIC):
        return True
    return b"\x00" in file_bytes[:512]


def _read_title_hints(file_bytes: bytes) -> list[str]:
    if _is_binary_spreadsheet(file_bytes):
        return []
    text = file_bytes.decode("utf-8-sig", errors="replace")
    hints: list[str] = []
    try:
        reader = csv.reader(io.StringIO(text))
    except csv.Error:
        return []
    try:
        for row in reader:
            cells = [(cell or "").strip() for cell in row if (cell or "").strip()]
            if not cells:
                continue
            hints.extend(cells)
            if len(hints) >= 6:
                break
    except csv.Error:
        return []
    return hints


def detect_export_type(*, headers: list[str], file_bytes: bytes | None = None) -> str:
    """Return best-matching QuickBooks export type for headers (and optional title rows)."""
    norms = _header_set(headers)
    title_text = " ".join(_read_title_hints(file_bytes) if file_bytes else []).lower()

    has_number = "number" in norms
    has_full_name = "full_name" in norms
    has_type = "type" in norms
    has_detail_type = "detail_type" in norms
    has_total_balance = "total_balance" in norms
    has_date = "date" in norms
    has_tx_type = "transaction_type" in norms
    has_amount = "amount" in norms
    has_split = "split" in norms
    has_vendor = "vendor" in norms or "supplier" in norms
    has_debit = "debit" in norms
    has_credit = "credit" in norms
    has_journal_no = "journal_no" in norms or "journal_number" in norms
    has_from_account = "from_account" in norms or "transfer_from" in norms
    has_to_account = "to_account" in norms or "transfer_to" in norms
    has_bill_no = "bill_no" in norms or "bill_number" in norms

    if "account list" in title_text and has_number and has_full_name:
        return EXPORT_CHART_OF_ACCOUNTS

    if any(
        phrase in title_text
        for phrase in (
            "transaction list by supplier",
            "purchases by supplier detail",
            "supplier balance detail",
        )
    ) and has_date and has_tx_type and has_amount:
        return EXPORT_SUPPLIER_TRANSACTIONS

    if "general ledger" in title_text and has_date and has_tx_type and (has_amount or (has_debit and has_credit)):
        return EXPORT_ACCOUNT_HISTORY

    if has_date and has_tx_type and has_amount:
        return EXPORT_ACCOUNT_HISTORY

    if has_tx_type and (has_amount or (has_debit and has_credit)):
        return EXPORT_ACCOUNT_HISTORY

    if has_number and has_full_name and has_type and (has_detail_type or has_total_balance):
        if not (has_date and has_amount and has_tx_type):
            return EXPORT_CHART_OF_ACCOUNTS

    if has_vendor and not (has_number and has_full_name and has_type):
        return EXPORT_SUPPLIERS

    if has_journal_no or (has_debit and has_credit and has_date):
        return EXPORT_JOURNAL

    if has_from_account and has_to_account and has_date and has_amount:
        return EXPORT_TRANSFERS

    if has_bill_no and has_vendor and has_date:
        return EXPORT_BILLS

    if has_date and has_amount and (has_vendor or "payee" in norms) and not has_tx_type:
        if "payment_account" in norms or "account" in norms:
            return EXPORT_EXPENSES

    if has_date and has_amount and has_split:
        return EXPORT_ACCOUNT_HISTORY

    if has_vendor:
        return EXPORT_SUPPLIERS

    return EXPORT_UNKNOWN


def analyze_export_match(*, selected_entity: str, headers: list[str], file_bytes: bytes | None = None) -> dict[str, Any]:
    """Compare selected import entity with detected QuickBooks export type."""
    detected = detect_export_type(headers=headers, file_bytes=file_bytes)
    expected = IMPORT_ENTITY_TO_EXPORT.get(selected_entity, selected_entity)
    mismatch = detected not in {expected, EXPORT_UNKNOWN}
    message = ""
    suggested_entity = selected_entity
    title_text = " ".join(_read_title_hints(file_bytes) if file_bytes else []).lower()
    detected_label = ENTITY_LABELS.get(detected, detected.replace("_", " "))
    if detected == EXPORT_ACCOUNT_HISTORY and "general ledger" in title_text:
        detected_label = "QuickBooks General Ledger"
    if mismatch:
        suggested_entity = _entity_for_export(detected) or selected_entity
        expected_label = ENTITY_LABELS.get(expected, expected.replace("_", " "))
        hint = IMPORT_BUTTON_HINTS.get(detected, "")
        message = (
            f"This file looks like {detected_label}, not {expected_label}. "
            f"Use {hint} instead."
        )
    return {
        "detected_export_type": detected,
        "detected_export_label": detected_label,
        "selected_entity": selected_entity,
        "expected_export_type": expected,
        "export_mismatch": mismatch,
        "export_mismatch_message": message,
        "suggested_entity": suggested_entity if mismatch else selected_entity,
    }


def _entity_for_export(export_type: str) -> str | None:
    for entity, export in IMPORT_ENTITY_TO_EXPORT.items():
        if export == export_type:
            return entity
    return None
