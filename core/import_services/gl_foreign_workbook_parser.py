"""Parser for foreign-currency GL enrichment workbooks (FX columns + v2 header layout)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from core.import_services.base import normalize_header
from core.import_services.gl_workbook_parser import (
    VERBATIM_COLUMNS,
    _as_text,
    _extract_payload,
    _is_summary_sheet,
    _is_totals_row,
    compute_source_file_hash,
)

try:
    import openpyxl
except Exception:  # pragma: no cover
    openpyxl = None  # type: ignore[assignment]

FX_VERBATIM_COLUMNS = (
    "Exchange Rate",
    "Foreign Credit",
    "Foreign Debit",
    "Foreign Amount",
    "Line Currency",
)

_FX_HEADER_ALIASES: dict[str, str] = {
    "no": "Num",
    "no.": "Num",
    "number": "Num",
    "description": "Memo/Description",
    "memo": "Memo/Description",
    "exchange_rate": "Exchange Rate",
    "foreign_credit": "Foreign Credit",
    "foreign_debit": "Foreign Debit",
    "foreign_amount": "Foreign Amount",
    "line_currency": "Line Currency",
    "distribution_account": "Distribution Account",
    "account": "Account",
    "transaction_date": "Date",
    "date": "Date",
    "transaction_type": "Transaction Type",
    "product_service": "Product/Service",
}


@dataclass(frozen=True)
class ParsedForeignWorkbookRow:
    sheet_name: str
    source_row_number: int
    raw_payload: dict[str, str]
    fx_payload: dict[str, str]


@dataclass(frozen=True)
class ParsedSummaryAccountRow:
    account_code: str
    account_label: str
    ending_foreign_balance: str
    ending_amount_balance: str


def _foreign_header_index_map(values: list[object]) -> dict[str, int]:
    normalized: dict[str, int] = {}
    for index, value in enumerate(values):
        key = normalize_header(_as_text(value))
        if key:
            normalized.setdefault(key, index)
    out: dict[str, int] = {}
    all_columns = tuple(VERBATIM_COLUMNS) + FX_VERBATIM_COLUMNS
    for col in all_columns:
        key = normalize_header(col)
        if key in normalized:
            out[col] = normalized[key]
    for alias, canonical in _FX_HEADER_ALIASES.items():
        if alias in normalized and canonical not in out:
            out[canonical] = normalized[alias]
    return out


def _is_foreign_header_row(values: list[object]) -> bool:
    idx_map = _foreign_header_index_map(values)
    return "Date" in idx_map and "Transaction Type" in idx_map and "Amount" in idx_map


def _extract_fx_payload(values: list[object], idx_map: dict[str, int]) -> dict[str, str]:
    payload: dict[str, str] = {}
    for col in FX_VERBATIM_COLUMNS:
        idx = idx_map.get(col)
        payload[col] = _as_text(values[idx]) if idx is not None and idx < len(values) else ""
    return payload


def sheet_account_code(sheet_name: str) -> str:
    """First token of sheet name is usually the COA account code."""
    token = (sheet_name or "").strip().split()[0] if sheet_name else ""
    return token


def iter_foreign_workbook_rows(
    workbook_path: str | Path,
    *,
    sheet_limit: int | None = None,
) -> Iterator[ParsedForeignWorkbookRow]:
    """Yield transaction rows from account sheets (skips Summary)."""
    if openpyxl is None:
        raise ValueError("openpyxl is required to parse foreign-currency GL workbooks.")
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
                    if _is_foreign_header_row(values):
                        header_map = _foreign_header_index_map(values)
                    continue
                base_payload = _extract_payload(values, header_map)
                if _is_totals_row(base_payload):
                    continue
                if not base_payload.get("Date") and not base_payload.get("Transaction Type") and not base_payload.get("Amount"):
                    continue
                fx_payload = _extract_fx_payload(values, header_map)
                merged = {**base_payload, **fx_payload}
                yield ParsedForeignWorkbookRow(
                    sheet_name=sheet_name,
                    source_row_number=row_number,
                    raw_payload=merged,
                    fx_payload=fx_payload,
                )
            sheets_processed += 1
    finally:
        wb.close()


def validate_foreign_workbook_structure(workbook_path: str | Path) -> dict[str, object]:
    """Dry structure check for CLI validate command."""
    required_fx = set(FX_VERBATIM_COLUMNS)
    sheet_stats: list[dict[str, object]] = []
    total_rows = 0
    missing_fx_headers: list[str] = []
    wb = openpyxl.load_workbook(filename=Path(workbook_path), read_only=True, data_only=True)
    try:
        has_summary = any(_is_summary_sheet(name) for name in wb.sheetnames)
        for sheet_name in wb.sheetnames:
            if _is_summary_sheet(sheet_name):
                continue
            ws = wb[sheet_name]
            header_map: dict[str, int] | None = None
            row_count = 0
            for row in ws.iter_rows(values_only=True):
                values = list(row or ())
                if not values or not any(_as_text(v) for v in values):
                    continue
                if header_map is None:
                    if _is_foreign_header_row(values):
                        header_map = _foreign_header_index_map(values)
                        found = {col for col in FX_VERBATIM_COLUMNS if col in header_map}
                        if not missing_fx_headers and found != required_fx:
                            missing_fx_headers = sorted(required_fx - found)
                    continue
                base = _extract_payload(values, header_map)
                if _is_totals_row(base):
                    continue
                if not base.get("Date") and not base.get("Transaction Type") and not base.get("Amount"):
                    continue
                row_count += 1
            total_rows += row_count
            sheet_stats.append({"sheet": sheet_name, "rows": row_count, "code": sheet_account_code(sheet_name)})
    finally:
        wb.close()
    return {
        "has_summary": has_summary,
        "sheet_count": len(sheet_stats),
        "transaction_rows": total_rows,
        "missing_fx_headers": missing_fx_headers,
        "sheets": sheet_stats[:10],
    }


def iter_summary_validation_rows(workbook_path: str | Path) -> Iterator[ParsedSummaryAccountRow]:
    """Parse Summary sheet for validation cross-check only (never writes COA balances)."""
    if openpyxl is None:
        raise ValueError("openpyxl is required.")
    wb = openpyxl.load_workbook(filename=Path(workbook_path), read_only=True, data_only=True)
    try:
        summary_name = next((n for n in wb.sheetnames if _is_summary_sheet(n)), None)
        if not summary_name:
            return
        ws = wb[summary_name]
        for row in ws.iter_rows(values_only=True):
            values = [_as_text(v) for v in (row or ())]
            if len(values) < 2:
                continue
            code = values[0]
            if not code or not code[0].isdigit():
                continue
            yield ParsedSummaryAccountRow(
                account_code=code,
                account_label=values[1] if len(values) > 1 else "",
                ending_foreign_balance=values[-2] if len(values) > 2 else "",
                ending_amount_balance=values[-1] if len(values) > 1 else "",
            )
    finally:
        wb.close()
