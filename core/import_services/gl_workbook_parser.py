"""Streaming parser for GL all-accounts workbooks."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from core.import_services.base import normalize_header

try:
    import openpyxl
except Exception:  # pragma: no cover
    openpyxl = None  # type: ignore[assignment]


VERBATIM_COLUMNS = (
    "Date",
    "Transaction Type",
    "Num",
    "Name",
    "Memo/Description",
    "Split",
    "Debit",
    "Credit",
    "Amount",
    "Balance",
    "Customer",
    "Supplier",
    "Product/Service",
    "Distribution Account",
    "Account",
)

# QuickBooks GL all-accounts export headers -> canonical VERBATIM_COLUMNS keys.
_HEADER_ALIASES: dict[str, str] = {
    "transaction_date": "Date",
    "date": "Date",
    "transaction_type": "Transaction Type",
    "number": "Num",
    "num": "Num",
    "description": "Memo/Description",
    "memo_description": "Memo/Description",
    "memo": "Memo/Description",
    "distribution_account": "Distribution Account",
    "account": "Account",
    "product_service": "Product/Service",
}


@dataclass(frozen=True)
class ParsedWorkbookRow:
    sheet_name: str
    source_row_number: int
    raw_payload: dict[str, str]


def compute_source_file_hash(file_bytes: bytes) -> str:
    return hashlib.sha256(file_bytes).hexdigest()


def _as_text(value: object) -> str:
    return str(value).strip() if value is not None else ""


def _header_index_map(values: list[object]) -> dict[str, int]:
    normalized: dict[str, int] = {}
    for index, value in enumerate(values):
        key = normalize_header(_as_text(value))
        if key:
            normalized.setdefault(key, index)
    out: dict[str, int] = {}
    for col in VERBATIM_COLUMNS:
        key = normalize_header(col)
        if key in normalized:
            out[col] = normalized[key]
    for alias, canonical in _HEADER_ALIASES.items():
        if alias in normalized and canonical not in out:
            out[canonical] = normalized[alias]
    return out


def _is_header_row(values: list[object]) -> bool:
    idx_map = _header_index_map(values)
    has_date = "Date" in idx_map
    has_type = "Transaction Type" in idx_map
    has_amount = "Amount" in idx_map
    return has_date and has_type and has_amount


def _is_summary_sheet(name: str) -> bool:
    return normalize_header(name or "").startswith("summary")


def _extract_payload(values: list[object], idx_map: dict[str, int]) -> dict[str, str]:
    payload: dict[str, str] = {}
    for col in VERBATIM_COLUMNS:
        idx = idx_map.get(col)
        payload[col] = _as_text(values[idx]) if idx is not None and idx < len(values) else ""
    if not payload.get("Distribution Account") and payload.get("Account"):
        payload["Distribution Account"] = payload["Account"]
    return payload


def _is_totals_row(payload: dict[str, str]) -> bool:
    date_col = (payload.get("Date") or "").upper()
    tx_col = (payload.get("Transaction Type") or "").upper()
    memo_col = (payload.get("Memo/Description") or "").upper()
    return date_col.startswith("TOTAL") or tx_col.startswith("TOTAL") or memo_col.startswith("TOTAL")


def iter_workbook_rows(workbook_path: str | Path, *, sheet_limit: int | None = None) -> Iterator[ParsedWorkbookRow]:
    if openpyxl is None:
        raise ValueError("openpyxl is required to parse GL workbook imports.")
    wb = openpyxl.load_workbook(filename=Path(workbook_path), read_only=True, data_only=True)
    try:
        sheets_processed = 0
        for sheet_name in wb.sheetnames:
            if sheet_limit is not None and sheets_processed >= sheet_limit:
                break
            if _is_summary_sheet(sheet_name):
                continue
            ws = wb[sheet_name]
            header_map: dict[str, int] | None = None
            for row_number, row in enumerate(ws.iter_rows(values_only=True), start=1):
                values = list(row or ())
                if not values or not any(_as_text(v) for v in values):
                    continue
                if header_map is None:
                    if _is_header_row(values):
                        header_map = _header_index_map(values)
                    continue
                payload = _extract_payload(values, header_map)
                if _is_totals_row(payload):
                    continue
                if not payload["Date"] and not payload["Transaction Type"] and not payload["Amount"]:
                    continue
                yield ParsedWorkbookRow(
                    sheet_name=sheet_name,
                    source_row_number=row_number,
                    raw_payload=payload,
                )
            sheets_processed += 1
    finally:
        wb.close()

