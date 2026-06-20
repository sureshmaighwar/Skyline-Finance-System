"""Read QuickBooks reference export files (CSV / XLS) for balance sync."""

from __future__ import annotations

import csv
from pathlib import Path


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        headers = list(reader.fieldnames or [])
        rows = [{k: (v or "").strip() for k, v in row.items()} for row in reader]
    return headers, rows


def read_xls_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        import xlrd
    except ImportError as exc:
        raise RuntimeError("xlrd required for .xls files. pip install xlrd") from exc

    book = xlrd.open_workbook(str(path))
    sheet = book.sheet_by_index(0)
    if sheet.nrows < 1:
        return [], []
    headers = [str(sheet.cell_value(0, col)).strip() for col in range(sheet.ncols)]
    rows: list[dict[str, str]] = []
    for row_idx in range(1, sheet.nrows):
        row_dict: dict[str, str] = {}
        for col_idx, header in enumerate(headers):
            if not header:
                continue
            cell = sheet.cell(row_idx, col_idx)
            row_dict[header] = str(cell.value).strip()
        rows.append(row_dict)
    return headers, rows
