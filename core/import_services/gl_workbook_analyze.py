"""Analyze GL all-accounts workbook rows by account and transaction type."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.import_services.base import normalize_header, parse_decimal
from core.import_services.gl_workbook_parser import iter_workbook_rows


@dataclass
class WorkbookAnalysis:
    total_rows: int = 0
    rows_by_sheet: dict[str, int] = field(default_factory=dict)
    net_by_sheet: dict[str, Decimal] = field(default_factory=dict)
    types_global: Counter[str] = field(default_factory=Counter)
    types_by_sheet: dict[str, Counter[str]] = field(default_factory=dict)
    rows_with_customer: int = 0
    rows_with_supplier: int = 0
    customer_name_counts: Counter[str] = field(default_factory=Counter)
    supplier_name_counts: Counter[str] = field(default_factory=Counter)
    customer_type_counts: Counter[str] = field(default_factory=Counter)
    supplier_type_counts: Counter[str] = field(default_factory=Counter)


def analyze_workbook(workbook_path: str | Path, *, sheet_limit: int | None = None) -> WorkbookAnalysis:
    """Scan workbook: per-sheet counts, global type totals, customer/supplier linkage."""
    analysis = WorkbookAnalysis()
    path = Path(workbook_path)

    for parsed in iter_workbook_rows(path, sheet_limit=sheet_limit):
        payload = parsed.raw_payload
        sheet = parsed.sheet_name
        analysis.total_rows += 1
        analysis.rows_by_sheet[sheet] = analysis.rows_by_sheet.get(sheet, 0) + 1

        amount = parse_decimal(payload.get("Amount") or "")
        if amount is not None:
            analysis.net_by_sheet[sheet] = analysis.net_by_sheet.get(sheet, Decimal("0")) + amount

        tx_type = (payload.get("Transaction Type") or "").strip()
        norm_type = normalize_header(tx_type) or "unknown"
        analysis.types_global[norm_type] += 1
        sheet_types = analysis.types_by_sheet.setdefault(sheet, Counter())
        sheet_types[norm_type] += 1

        customer = (payload.get("Customer") or "").strip()
        supplier = (payload.get("Supplier") or "").strip()
        name = (payload.get("Name") or "").strip()

        if customer:
            analysis.rows_with_customer += 1
            analysis.customer_name_counts[customer] += 1
            analysis.customer_type_counts[norm_type] += 1
        if supplier:
            analysis.rows_with_supplier += 1
            analysis.supplier_name_counts[supplier] += 1
            analysis.supplier_type_counts[norm_type] += 1
        elif name and norm_type in {"bill", "bill_payment", "bill_payment_cheque", "expense", "cheque"}:
            analysis.rows_with_supplier += 1
            analysis.supplier_name_counts[name] += 1
            analysis.supplier_type_counts[norm_type] += 1

    return analysis
