"""Shared helpers for QuickBooks-style bulk imports."""

from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any

from django.core.cache import cache

MAX_IMPORT_FILE_BYTES = 10 * 1024 * 1024
MAX_IMPORT_ROWS = 5000
PREVIEW_CACHE_TTL = 900
IDEMPOTENCY_CACHE_TTL = 86400
PREVIEW_CACHE_PREFIX = "import_preview:"
IDEMPOTENCY_CACHE_PREFIX = "import_commit:"

_DATE_LIKE_RE = re.compile(r"^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$")
_US_EXCEL_DATE_FORMAT_RE = re.compile(
    r"^\s*m{1,2}[/.\-]d{1,2}(?:[/.\-]|$)",
    re.IGNORECASE,
)
_EU_EXCEL_DATE_FORMAT_RE = re.compile(
    r"^\s*d{1,2}[/.\-]m{1,2}(?:[/.\-]|$)",
    re.IGNORECASE,
)
_DATE_ALIAS_KEYS = frozenset({"date", "transaction_date"})
_DATE_HEADER_EXCLUDE_SUBSTRINGS = ("recorded", "created")
# QuickBooks GL exports occasionally omit the dot before csv (e.g. MARCH.2026csv).
_TABULAR_CSV_EXT_RE = re.compile(r"(?:\.csv|\.?\d{4}csv)$", re.IGNORECASE)

# Normalized header tokens used to locate the column header row in tabular imports.
TABULAR_HEADER_MARKERS: tuple[str, ...] = (
    "number",
    "full_name",
    "type",
    "date",
    "vendor",
    "supplier",
    "display_name",
    "transaction_type",
    "company_name",
    "email",
    "phone",
    "open_balance",
    "street_address",
)

# QuickBooks currency labels → Skyline ISO codes (shared across import entities).
QB_CURRENCY_LABEL_TO_CODE: dict[str, str] = {
    "EURO": "EUR",
    "US$": "USD",
    "USD": "USD",
    "UNITED STATES DOLLAR": "USD",
    "US DOLLAR": "USD",
    "EGP": "EGP",
    "EGYPTIAN POUND": "EGP",
    "DHS": "AED",
    "DH": "AED",
    "AED": "AED",
    "UNITED ARAB EMIRATES DIRHAM": "AED",
    "SAR": "SAR",
    "SAUDI RIYAL": "SAR",
    "EUR": "EUR",
}


def resolve_import_currency_code(raw: str) -> str:
    """Map QuickBooks currency label or ISO code to Skyline currency code."""
    token = (raw or "EGP").strip().upper() or "EGP"
    return QB_CURRENCY_LABEL_TO_CODE.get(token, token)


def normalize_header(value: str) -> str:
    """Normalize a header cell for fuzzy matching."""
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def _is_us_excel_date_format(number_format: str) -> bool:
    """True when Excel cell format stores month before day (US / QuickBooks export style)."""
    fmt = (number_format or "").split(";")[0].strip()
    if not fmt or fmt.lower() == "general":
        return False
    if _EU_EXCEL_DATE_FORMAT_RE.search(fmt):
        return False
    return bool(_US_EXCEL_DATE_FORMAT_RE.search(fmt))


def _correct_account_history_excel_date(value: datetime | date, *, number_format: str = "") -> date:
    """Swap month/day when QuickBooks saved Egyptian D/M dates in US Excel order."""
    dt = value.date() if isinstance(value, datetime) else value
    if not _is_us_excel_date_format(number_format):
        return dt
    if 1 <= dt.month <= 12 and 1 <= dt.day <= 12 and dt.month != dt.day:
        try:
            return date(dt.year, dt.day, dt.month)
        except ValueError:
            return dt
    return dt


def _strip_import_time_suffix(value: str) -> str:
    if " " in value and ":" in value.split(None, 1)[-1]:
        return value.split(None, 1)[0].strip()
    return value


def parse_register_import_date(raw: str) -> date | None:
    """Parse bank register import dates using strict DD/MM (Egypt/QB convention)."""
    value = _strip_import_time_suffix((raw or "").strip())
    if not value:
        return None
    if re.fullmatch(r"\d+\.?\d*", value):
        return None
    if _DATE_LIKE_RE.match(value):
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
        return None
    if len(value) >= 10 and value[4:5] == "-" and value[7:8] == "-":
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            pass
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def parse_import_date(raw: str, *, day_first: bool = True) -> date | None:
    """Parse QB/register import dates; default DD/MM/YYYY (middle segment = month)."""
    value = (raw or "").strip()
    if not value:
        return None
    if re.fullmatch(r"\d+\.?\d*", value):
        return None
    value = _strip_import_time_suffix(value)
    if len(value) >= 10 and value[4:5] == "-" and value[7:8] == "-":
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            pass
    if day_first:
        formats = (
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%d/%m/%y",
            "%d-%m-%y",
            "%m/%d/%Y",
            "%m-%d-%Y",
            "%m/%d/%y",
            "%m-%d-%y",
            "%Y-%m-%d",
        )
    else:
        formats = (
            "%m/%d/%Y",
            "%m-%d-%Y",
            "%m/%d/%y",
            "%m-%d-%y",
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%d/%m/%y",
            "%d-%m-%y",
            "%Y-%m-%d",
        )
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def fuzzy_find_header(
    headers: list[str],
    candidates: tuple[str, ...],
    *,
    exclude_recorded_date_headers: bool = False,
) -> str | None:
    """Return the original header matching any candidate alias (exact match first)."""
    normalized = {normalize_header(h): h for h in headers if (h or "").strip()}
    for candidate in candidates:
        key = normalize_header(candidate)
        if key in normalized:
            return normalized[key]
    for candidate in candidates:
        key = normalize_header(candidate)
        if not key:
            continue
        for norm, original in normalized.items():
            if norm == key:
                return original
    for candidate in candidates:
        key = normalize_header(candidate)
        if not key or len(key) < 4:
            continue
        for norm, original in normalized.items():
            if (
                exclude_recorded_date_headers
                and key in _DATE_ALIAS_KEYS
                and any(part in norm for part in _DATE_HEADER_EXCLUDE_SUBSTRINGS)
            ):
                continue
            if key in norm and norm != key:
                return original
    return None


def resolve_tabular_extension(filename: str) -> str:
    """Resolve file extension; tolerate QuickBooks typos like MARCH.2026csv."""
    lower = (filename or "").strip().lower()
    if _TABULAR_CSV_EXT_RE.search(lower):
        return "csv"
    if lower.endswith("csv"):
        return "csv"
    if "." in lower:
        ext = lower.rsplit(".", 1)[-1]
        if ext in {"xls", "xlsx"}:
            return ext
        if ext.endswith("csv"):
            return "csv"
    return "csv"


def read_upload_bytes(uploaded) -> tuple[bytes, str]:
    """Read uploaded file with size guard; return bytes and lower filename."""
    name = (getattr(uploaded, "name", "") or "upload.csv").strip()
    chunks: list[bytes] = []
    total = 0
    for chunk in uploaded.chunks():
        total += len(chunk)
        if total > MAX_IMPORT_FILE_BYTES:
            raise ValueError("File exceeds 10 MB import limit.")
        chunks.append(chunk)
    return b"".join(chunks), name.lower()


def load_tabular_rows(
    file_bytes: bytes,
    filename: str,
    entity: str | None = None,
) -> tuple[list[str], list[dict[str, str]]]:
    """Load CSV/XLS/XLSX into header list and row dicts keyed by original headers."""
    if entity == "supplier_transactions":
        from core.import_services.supplier_transactions import load_supplier_report_rows

        return load_supplier_report_rows(file_bytes)
    if entity == "projects":
        from core.import_services.projects import load_projects_rows

        return load_projects_rows(file_bytes)
    ext = resolve_tabular_extension(filename)
    if ext == "csv":
        return _load_csv_rows(file_bytes, entity=entity)
    if ext == "xls":
        return _load_xls_rows(file_bytes, entity=entity)
    if ext == "xlsx":
        return _load_xlsx_rows(file_bytes, entity=entity)
    raise ValueError("Unsupported file type. Upload CSV, XLS, or XLSX.")


def _looks_like_date_cell(value: str) -> bool:
    return bool(_DATE_LIKE_RE.match((value or "").strip()))


def _is_balance_footer_row(row: list[str]) -> bool:
    if not row:
        return True
    first = (row[0] or "").strip().upper()
    return first in {"STARTING BALANCE", "ENDING BALANCE", "TOTAL"}


def _detect_register_header_row_index(raw_rows: list[list[str]]) -> int | None:
    """Detect bank register export headers (Transaction Type + Amount/Debit/Credit)."""
    for idx, row in enumerate(raw_rows[:20]):
        norms = {normalize_header(cell) for cell in row if cell}
        has_tx = "transaction_type" in norms
        has_amount = "amount" in norms
        has_debit_credit = "debit" in norms and "credit" in norms
        if has_tx and (has_amount or has_debit_credit):
            return idx
    return None


def _repair_blank_date_header(headers: list[str], raw_rows: list[list[str]], header_idx: int) -> list[str]:
    if headers and not (headers[0] or "").strip():
        if header_idx + 1 < len(raw_rows) and raw_rows[header_idx + 1]:
            if _looks_like_date_cell(raw_rows[header_idx + 1][0]):
                repaired = list(headers)
                repaired[0] = "Date"
                return repaired
    return headers


def _is_qb_gl_multi_section_format(headers: list[str]) -> bool:
    """True for QuickBooks General Ledger CSV with blank first column and section headers."""
    if not headers or (headers[0] or "").strip():
        return False
    norms = {normalize_header(h) for h in headers if (h or "").strip()}
    has_tx_date = "transaction_date" in norms
    has_gl_account = "full_name" in norms or "account_full_name" in norms
    return has_tx_date and has_gl_account


def _is_gl_csv_footer_row(first: str, row_text: str) -> bool:
    upper_first = (first or "").strip().upper()
    upper_text = (row_text or "").upper()
    if upper_first.startswith("TOTAL FOR") or upper_first.startswith("TOTAL"):
        return True
    if "GMT" in upper_text:
        return True
    return False


def _gl_csv_date_column_index(headers: list[str]) -> int | None:
    matched = fuzzy_find_header(headers, ("transaction date", "date"))
    if matched:
        try:
            return headers.index(matched)
        except ValueError:
            pass
    return None


def _gl_csv_tx_type_column_index(headers: list[str]) -> int | None:
    matched = fuzzy_find_header(headers, ("transaction type", "txn type"))
    if matched:
        try:
            return headers.index(matched)
        except ValueError:
            pass
    return None


def _gl_csv_account_full_name_header(headers: list[str]) -> str | None:
    return fuzzy_find_header(headers, ("account full name", "full name", "account name"))


def _load_gl_csv_section_rows(
    raw_rows: list[list[str]],
    header_idx: int,
    headers: list[str],
) -> tuple[list[str], list[dict[str, str]]]:
    """Parse QB General Ledger CSV with per-account section headers in column 0."""
    date_idx = _gl_csv_date_column_index(headers)
    tx_idx = _gl_csv_tx_type_column_index(headers)
    account_full_name_header = _gl_csv_account_full_name_header(headers)
    out_headers = ["__section_account__", *headers]
    expanded: list[dict[str, str]] = []
    current_section = ""

    for row in raw_rows[header_idx + 1 :]:
        if len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))
        first = (row[0] or "").strip()
        row_text = " | ".join(row)
        if _is_gl_csv_footer_row(first, row_text) or _is_balance_footer_row(row):
            continue

        date_val = (row[date_idx] if date_idx is not None and date_idx < len(row) else "").strip()
        tx_type = (row[tx_idx] if tx_idx is not None and tx_idx < len(row) else "").strip()

        if first and not date_val and not tx_type and not _looks_like_date_cell(first):
            current_section = first
            continue

        if not date_val or not tx_type:
            continue

        record: dict[str, str] = {}
        for i, header in enumerate(headers):
            key = header or f"col_{i}"
            record[key] = row[i] if i < len(row) else ""

        section_account = current_section
        if account_full_name_header:
            row_account = (record.get(account_full_name_header) or "").strip()
            if row_account:
                section_account = row_account
        record["__section_account__"] = section_account
        expanded.append(record)

    if not expanded:
        raise ValueError("No General Ledger transaction rows found after parsing sections.")
    if len(expanded) > MAX_IMPORT_ROWS:
        raise ValueError(f"Import exceeds {MAX_IMPORT_ROWS} row limit.")
    return out_headers, expanded


def _load_csv_rows(file_bytes: bytes, entity: str | None = None) -> tuple[list[str], list[dict[str, str]]]:
    text = file_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    raw_rows = [[(cell or "").strip() for cell in row] for row in reader if any((cell or "").strip() for cell in row)]
    header_idx = _detect_header_row_index(
        raw_rows,
        required_any=TABULAR_HEADER_MARKERS,
    )
    if header_idx is None and entity == "account_history":
        header_idx = _detect_register_header_row_index(raw_rows)
    if header_idx is None:
        raise ValueError("Could not locate a header row in the CSV.")
    headers = _repair_blank_date_header(raw_rows[header_idx], raw_rows, header_idx)
    if entity == "account_history" and _is_qb_gl_multi_section_format(headers):
        return _load_gl_csv_section_rows(raw_rows, header_idx, headers)
    rows: list[dict[str, str]] = []
    for row in raw_rows[header_idx + 1 :]:
        if entity == "account_history" and _is_balance_footer_row(row):
            continue
        if len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))
        rows.append({headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))})
    if not rows:
        raise ValueError("No data rows found after the header row.")
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"Import exceeds {MAX_IMPORT_ROWS} row limit.")
    return headers, rows


def _detect_header_row_index(raw_rows: list[list[str]], *, required_any: tuple[str, ...]) -> int | None:
    required_norm = {normalize_header(item) for item in required_any}
    for idx, row in enumerate(raw_rows[:20]):
        norms = {normalize_header(cell) for cell in row if cell}
        if norms & required_norm:
            return idx
    return None


def _format_xls_cell(sheet, row_idx: int, col_idx: int, *, account_history: bool = False) -> str:
    """Convert xlrd cell to import-friendly string (dates as ISO, numbers as decimals)."""
    import xlrd

    cell = sheet.cell(row_idx, col_idx)
    if cell.ctype == xlrd.XL_CELL_DATE:
        try:
            dt = xlrd.xldate.xldate_as_datetime(cell.value, sheet.book.datemode)
            if account_history:
                corrected = _correct_account_history_excel_date(dt, number_format="mm-dd-yy")
                return corrected.strftime("%d/%m/%Y")
            return dt.strftime("%Y-%m-%d")
        except (ValueError, xlrd.XLDateError):
            return str(cell.value).strip()
    if cell.ctype == xlrd.XL_CELL_NUMBER:
        value = float(cell.value)
        if value == int(value):
            return str(int(value))
        return f"{value:.2f}".rstrip("0").rstrip(".")
    if cell.ctype == xlrd.XL_CELL_EMPTY:
        return ""
    return str(cell.value).strip()


class _HtmlTableParser(HTMLParser):
    """Extract the first HTML table from QuickBooks HTML-as-XLS exports."""

    def __init__(self) -> None:
        super().__init__()
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._cell_parts: list[str] = []
        self._current_row: list[str] = []
        self.rows: list[list[str]] = []
        self._table_done = False

    def handle_starttag(self, tag: str, attrs) -> None:  # type: ignore[no-untyped-def]
        if self._table_done:
            return
        if tag == "table" and not self._in_table:
            self._in_table = True
        elif tag == "tr" and self._in_table:
            self._in_row = True
            self._current_row = []
        elif tag in {"td", "th"} and self._in_row:
            self._in_cell = True
            self._cell_parts = []

    def handle_endtag(self, tag: str) -> None:
        if self._table_done:
            return
        if tag in {"td", "th"} and self._in_cell:
            self._in_cell = False
            self._current_row.append("".join(self._cell_parts).strip())
        elif tag == "tr" and self._in_row:
            self._in_row = False
            if any(cell.strip() for cell in self._current_row):
                self.rows.append(self._current_row)
        elif tag == "table" and self._in_table:
            self._in_table = False
            self._table_done = True

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)


def _looks_like_html_spreadsheet(file_bytes: bytes) -> bool:
    sample = file_bytes[:4096].decode("utf-8-sig", errors="ignore").strip().lower()
    return sample.startswith("<html") or sample.startswith("<?xml") or "<table" in sample


def _load_html_xls_rows(file_bytes: bytes) -> tuple[list[str], list[dict[str, str]]]:
    """Parse QuickBooks HTML table saved with .xls extension."""
    text = file_bytes.decode("utf-8-sig", errors="replace")
    parser = _HtmlTableParser()
    parser.feed(text)
    raw_rows = [[cell.strip() for cell in row] for row in parser.rows if any(cell.strip() for cell in row)]
    if not raw_rows:
        raise ValueError("Could not parse HTML table from XLS file.")
    return _build_tabular_from_raw_rows(raw_rows)


def _build_tabular_from_raw_rows(raw_rows: list[list[str]]) -> tuple[list[str], list[dict[str, str]]]:
    header_idx = _detect_header_row_index(
        raw_rows,
        required_any=TABULAR_HEADER_MARKERS,
    )
    if header_idx is None:
        return _load_xls_sections(raw_rows)
    headers = raw_rows[header_idx]
    rows: list[dict[str, str]] = []
    for row in raw_rows[header_idx + 1 :]:
        if _is_balance_footer_row(row):
            continue
        if len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))
        rows.append({headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))})
    if not rows:
        raise ValueError("No data rows found after the header row.")
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"Import exceeds {MAX_IMPORT_ROWS} row limit.")
    return headers, rows


def _load_xls_rows(file_bytes: bytes, *, entity: str | None = None) -> tuple[list[str], list[dict[str, str]]]:
    if _looks_like_html_spreadsheet(file_bytes):
        return _load_html_xls_rows(file_bytes)
    try:
        import xlrd
    except ImportError as exc:
        raise ValueError("XLS import requires xlrd on the server.") from exc
    try:
        book = xlrd.open_workbook(file_contents=file_bytes)
    except Exception:
        if _looks_like_html_spreadsheet(file_bytes):
            return _load_html_xls_rows(file_bytes)
        raise ValueError("Could not parse XLS file. Export from QuickBooks as CSV or a valid Excel file.") from None
    sheet = book.sheet_by_index(0)
    account_history = entity == "account_history"
    raw_rows: list[list[str]] = []
    for r in range(sheet.nrows):
        row = [_format_xls_cell(sheet, r, c, account_history=account_history) for c in range(sheet.ncols)]
        if any(row):
            raw_rows.append(row)
    return _build_tabular_from_raw_rows(raw_rows)


def _load_xls_sections(raw_rows: list[list[str]]) -> tuple[list[str], list[dict[str, str]]]:
    """Flatten multi-section sheets (Account History) into pseudo-rows."""
    headers = ["__section_account__", "__raw__"]
    rows: list[dict[str, str]] = []
    current_account = ""
    for row in raw_rows:
        cells = [c for c in row if c]
        if not cells:
            continue
        joined = " | ".join(row)
        if len(cells) == 1 and not any(normalize_header(c) in {"date", "transaction_type", "num"} for c in row):
            current_account = cells[0]
            continue
        rows.append({"__section_account__": current_account, "__raw__": joined, **{f"col_{i}": row[i] for i in range(len(row))}})
    if not rows:
        raise ValueError("Could not parse XLS sections.")
    return headers, rows


def _xlsx_cell_to_str(cell, *, account_history: bool = False) -> str:
    """Convert openpyxl cell to import string; dates as DD/MM/YYYY text for day-first parsing."""
    if cell is None:
        return ""
    value = getattr(cell, "value", cell)
    if value is None:
        return ""
    number_format = getattr(cell, "number_format", "") or ""
    if isinstance(value, datetime):
        if account_history:
            value = _correct_account_history_excel_date(value, number_format=number_format)
        return value.strftime("%d/%m/%Y")
    if isinstance(value, date) and not isinstance(value, datetime):
        if account_history:
            value = _correct_account_history_excel_date(value, number_format=number_format)
        return value.strftime("%d/%m/%Y")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            from openpyxl.utils.datetime import from_excel

            if 20_000 <= float(value) <= 80_000:
                converted = from_excel(float(value))
                if isinstance(converted, datetime):
                    if account_history:
                        converted = _correct_account_history_excel_date(converted, number_format=number_format)
                    return converted.strftime("%d/%m/%Y")
                if isinstance(converted, date):
                    if account_history:
                        converted = _correct_account_history_excel_date(converted, number_format=number_format)
                    return converted.strftime("%d/%m/%Y")
        except (ValueError, TypeError, OverflowError):
            pass
    return str(value).strip()


def _load_xlsx_rows(file_bytes: bytes, *, entity: str | None = None) -> tuple[list[str], list[dict[str, str]]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError("XLSX import requires openpyxl on the server.") from exc
    account_history = entity == "account_history"
    wb = load_workbook(
        filename=io.BytesIO(file_bytes),
        read_only=not account_history,
        data_only=True,
    )
    sheet = wb.active
    sheet_rows = list(sheet.iter_rows())
    preview_rows: list[list[str]] = [
        ["" if cell.value is None else str(cell.value).strip() for cell in row] for row in sheet_rows
    ]
    register_header_idx = _detect_register_header_row_index(preview_rows) if account_history else None
    raw_rows: list[list[str]] = []
    for row in sheet_rows:
        if account_history:
            values = [_xlsx_cell_to_str(cell, account_history=True) for cell in row]
        else:
            values = ["" if cell.value is None else str(cell.value).strip() for cell in row]
        if any(values):
            raw_rows.append(values)
    header_idx = register_header_idx
    if header_idx is None:
        header_idx = _detect_header_row_index(
            raw_rows,
            required_any=TABULAR_HEADER_MARKERS,
        )
    if header_idx is None:
        return _load_xls_sections(raw_rows)
    headers = raw_rows[header_idx]
    rows: list[dict[str, str]] = []
    for row in raw_rows[header_idx + 1 :]:
        if len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))
        rows.append({headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))})
    if len(rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"Import exceeds {MAX_IMPORT_ROWS} row limit.")
    return headers, rows


def parse_decimal(value: str | None, *, default: Decimal | None = None) -> Decimal | None:
    if value is None:
        return default
    raw = str(value).strip().replace(",", "")
    raw = re.sub(r"[^0-9.\-]", "", raw)
    if not raw or raw in {"-", "."}:
        return default
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return default


def parse_bool_yes(value: str | None) -> bool:
    return (value or "").strip().lower() in {"yes", "y", "true", "1"}


def build_suggested_mapping(headers: list[str], field_aliases: dict[str, tuple[str, ...]]) -> dict[str, str | None]:
    """Map system field → source header name."""
    mapping: dict[str, str | None] = {}
    used_headers: set[str] = set()
    for field, aliases in field_aliases.items():
        available = [header for header in headers if header not in used_headers]
        matched = fuzzy_find_header(available, aliases)
        mapping[field] = matched
        if matched:
            used_headers.add(matched)
    return mapping


def row_value(row: dict[str, str], mapping: dict[str, str | None], field: str) -> str:
    header = mapping.get(field)
    if not header:
        return ""
    return (row.get(header) or "").strip()


def summarize_preview_rows(rows: list[dict[str, Any]]) -> dict[str, int]:
    summary = {
        "create": 0,
        "update": 0,
        "skip": 0,
        "error": 0,
        "warning": 0,
        "already_exists": 0,
        "skip_other": 0,
    }
    for row in rows:
        action = row.get("action") or "create"
        if action in summary:
            summary[action] += 1
        elif row.get("errors"):
            summary["error"] += 1
        if row.get("warnings"):
            summary["warning"] += 1
        if action == "skip":
            if row.get("skip_reason") == "already_exists":
                summary["already_exists"] += 1
            else:
                summary["skip_other"] += 1
    return summary


def store_preview(*, user_id: int, entity: str, payload: dict[str, Any]) -> str:
    token = str(uuid.uuid4())
    cache.set(
        f"{PREVIEW_CACHE_PREFIX}{token}",
        {"user_id": user_id, "entity": entity, **payload},
        PREVIEW_CACHE_TTL,
    )
    return token


def load_preview(token: str, user_id: int) -> dict[str, Any]:
    data = cache.get(f"{PREVIEW_CACHE_PREFIX}{token}")
    if not data or data.get("user_id") != user_id:
        raise ValueError("Preview expired or invalid. Upload the file again.")
    return data


def load_idempotent_result(key: str) -> dict[str, Any] | None:
    if not key:
        return None
    result = cache.get(f"{IDEMPOTENCY_CACHE_PREFIX}{key}")
    return result if isinstance(result, dict) else None


def store_idempotent_result(key: str, result: dict[str, Any]) -> None:
    if not key:
        return
    cache.set(f"{IDEMPOTENCY_CACHE_PREFIX}{key}", result, IDEMPOTENCY_CACHE_TTL)


def _is_preview_error_row(row: dict[str, Any]) -> bool:
    return row.get("action") == "error" or bool(row.get("errors"))


def preview_slice(rows: list[dict[str, Any]], limit: int = 50) -> list[dict[str, Any]]:
    """Return up to `limit` rows, prioritizing error rows first."""
    error_rows = [row for row in rows if _is_preview_error_row(row)]
    other_rows = [row for row in rows if not _is_preview_error_row(row)]
    return (error_rows + other_rows)[:limit]


def preview_error_rows(rows: list[dict[str, Any]], limit: int = 100) -> list[dict[str, Any]]:
    return [row for row in rows if _is_preview_error_row(row)][:limit]


def apply_import_balance_policy(options: dict[str, Any]) -> tuple[int, bool]:
    """Capture register watermark and whether new rows should skip COA balance updates."""
    from django.db.models import Max

    from core.models import BankRegisterEntry

    update_balances = options.get("update_coa_balances", False) is True
    watermark = BankRegisterEntry.objects.aggregate(m=Max("id"))["m"] or 0
    return watermark, not update_balances


def finalize_import_balance_policy(*, watermark: int, freeze: bool) -> int:
    """Mark register rows created during this import as non-balance-affecting when requested."""
    if not freeze:
        return 0
    from core.models import BankRegisterEntry

    return BankRegisterEntry.objects.filter(id__gt=watermark).update(affects_balance=False)


def resolve_import_mode(entity: str, options: dict[str, Any]) -> dict[str, bool]:
    """Normalize import option flags for entity-scoped local vs linked routing."""
    _ = entity
    create_linked = options.get("create_linked_documents", False) is not False
    post_coa_balance = options.get("update_coa_balances", False) is True
    return {
        "create_linked_documents": create_linked,
        "post_coa_balance": post_coa_balance,
        "local_only": not create_linked,
        "freeze_register_balances": not post_coa_balance,
    }


def merge_import_options(cached: dict[str, Any] | None, request: dict[str, Any] | None) -> dict[str, Any]:
    """Merge cached preview options with commit-time overrides (commit wins)."""
    return {**(cached or {}), **(request or {})}


# Options that change parsed row actions when toggled between preview and commit.
_PREVIEW_MUTATING_OPTION_KEYS: frozenset[str] = frozenset(
    {
        "skip_duplicates",
        "bank_sections_only",
        "strict_balance_check",
        "create_linked_documents",
        "allow_balance_mismatch",
        "bank_account_id",
        "is_general_ledger",
        "default_section_account",
        "update_existing",
        "import_inactive",
        "import_balances",
        "balance_mode",
        "balance_as_of_date",
        "update_coa_balances",
    }
)

_PREVIEW_OPTION_DEFAULTS: dict[str, Any] = {
    "skip_duplicates": True,
    "bank_sections_only": True,
    "strict_balance_check": False,
    "create_linked_documents": False,
    "allow_balance_mismatch": False,
    "update_coa_balances": False,
    "update_existing": False,
    "import_inactive": False,
    "import_balances": False,
}


def _preview_option_value(options: dict[str, Any], key: str) -> Any:
    if key in options:
        return options[key]
    return _PREVIEW_OPTION_DEFAULTS.get(key)


def _normalize_preview_options(entity: str, options: dict[str, Any]) -> dict[str, Any]:
    """Normalize options the same way preview handlers do before comparing snapshots."""
    normalized = dict(options or {})
    if entity == "account_history":
        from core.import_services.gl_transaction_router import effective_gl_options

        normalized = effective_gl_options(normalized)
    picked: dict[str, Any] = {}
    for key in _PREVIEW_MUTATING_OPTION_KEYS:
        value = _preview_option_value(normalized, key)
        if value is not None:
            picked[key] = value
    return picked


def commit_requires_preview_refresh(
    *,
    entity: str,
    cached_options: dict[str, Any] | None,
    commit_options: dict[str, Any],
) -> bool:
    """True when parsed_rows must be rebuilt because preview-affecting options changed."""
    return _normalize_preview_options(entity, cached_options or {}) != _normalize_preview_options(entity, commit_options)


def refresh_parsed_rows_for_commit(
    *,
    handler: dict[str, Any],
    payload: dict[str, Any],
    options: dict[str, Any],
) -> list[dict[str, Any]]:
    """Re-run preview with final options so checkbox changes apply before commit."""
    cached_rows = payload.get("parsed_rows") or []
    entity = str(payload.get("entity") or "")
    cached_options = payload.get("options") or {}
    if cached_rows and not commit_requires_preview_refresh(
        entity=entity,
        cached_options=cached_options,
        commit_options=options,
    ):
        return cached_rows

    source_rows = payload.get("source_rows")
    headers = payload.get("headers")
    if not source_rows or not headers:
        return cached_rows
    mapping = payload.get("column_mapping") or {}
    preview = handler["preview_rows"](source_rows, headers, mapping, options)
    csv_text = preview.get("csv_text") or payload.get("csv_text")
    if csv_text:
        options["csv_text"] = csv_text
    return preview.get("parsed_rows") or []
