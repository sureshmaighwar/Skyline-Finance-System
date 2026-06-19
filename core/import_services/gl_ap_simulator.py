"""Simulate supplier open AP from QuickBooks General Ledger AP sections."""

from __future__ import annotations

import csv
import gc
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.fx_services import amount_to_egp, document_rate_to_egp
from core.import_services.base import normalize_header, parse_decimal


@dataclass
class _OpenBill:
    amount: Decimal
    supplier: str = ""


@dataclass
class SupplierGLState:
    currency_code: str = "EGP"
    open_bills: list[_OpenBill] = field(default_factory=list)


def _is_ap_section_label(section: str) -> bool:
    text = (section or "").lower()
    code_match = re.match(r"^(\d{4,5})\b", section or "")
    if code_match and code_match.group(1).startswith("2110"):
        return True
    return "accounts payable" in text


def _normalize_tx_type(raw: str) -> str:
    return normalize_header(raw or "")


def _apply_payment(state: SupplierGLState, amount: Decimal) -> None:
    remaining = abs(amount)
    for bill in state.open_bills:
        if remaining <= 0:
            break
        if bill.amount <= 0:
            continue
        applied = min(bill.amount, remaining)
        bill.amount = (bill.amount - applied).quantize(Decimal("0.01"))
        remaining = (remaining - applied).quantize(Decimal("0.01"))
    state.open_bills = [bill for bill in state.open_bills if bill.amount > 0]


def _iter_gl_csv_rows(csv_path: Path):
    """Stream GL CSV rows without building a full in-memory copy of the file."""
    with csv_path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        headers: list[str] | None = None
        current_section = ""
        for idx, row in enumerate(reader):
            if headers is None:
                if idx > 8:
                    return
                joined = " ".join(cell.lower() for cell in row if cell)
                if "transaction date" in joined or "transaction type" in joined:
                    headers = [str(cell or "").strip() for cell in row]
                continue
            if not row or not any(str(cell or "").strip() for cell in row):
                continue
            col0 = str(row[0] or "").strip()
            if col0 and "total for" not in col0.lower():
                if not re.match(r"^\d{1,2}[/-]\d", col0) and (re.match(r"^\d{4,5}\s", col0) or _is_ap_section_label(col0)):
                    current_section = col0
            row_dict = {headers[i]: str(row[i] or "").strip() if i < len(row) else "" for i in range(len(headers))}
            row_dict["__section__"] = current_section
            yield row_dict


def _load_gl_csv_rows(csv_path: Path) -> list[dict[str, str]]:
    """Legacy helper — prefer _iter_gl_csv_rows for large GL files."""
    return list(_iter_gl_csv_rows(csv_path))


def _row_value(row: dict[str, str], *keys: str) -> str:
    for key in keys:
        for header, value in row.items():
            if normalize_header(header) == normalize_header(key):
                return str(value or "").strip()
    return ""


def _is_customer_noise_name(name: str) -> bool:
    """Skip AR/customer labels that appear in GL AP sections but are not vendors."""
    text = (name or "").strip().lower()
    if not text:
        return True
    if text.startswith("cash customer"):
        return True
    if text.startswith("omrah:client"):
        return True
    return False


def simulate_gl_ap_from_files(
    csv_paths: list[Path],
    *,
    rates_by_code: dict[str, Decimal] | None = None,
    vendor_only: bool = True,
    match_supplier_master: bool = False,
) -> dict[str, Any]:
    """Simulate open AP from GL AP sections (21100/21101) + bank bill payments."""
    from core.accounting_docs_services import _currency_rates_map
    from core.models import Supplier

    rates = rates_by_code or _currency_rates_map()
    supplier_names: set[str] | None = None
    if match_supplier_master:
        supplier_names = {row.display_name.strip().lower() for row in Supplier.objects.filter(is_active=True)}
    by_supplier: dict[str, SupplierGLState] = {}
    order: list[str] = []

    for csv_path in csv_paths:
        for row in _iter_gl_csv_rows(csv_path):
            section = row.get("__section__") or ""
            tx_type = _row_value(row, "Transaction type", "transaction type")
            norm = _normalize_tx_type(tx_type)
            if norm.startswith("total_for") or not tx_type:
                continue
            name = _row_value(row, "Name", "Supplier", "supplier")
            amount_raw = _row_value(row, "Amount", "amount")
            amount = parse_decimal(amount_raw)
            if amount is None or amount == 0:
                continue
            is_ap = _is_ap_section_label(section)
            is_bank = section and not is_ap and re.match(r"^11\d{3}\b", section)
            if not name:
                continue
            supplier_key = name.strip()
            if vendor_only and _is_customer_noise_name(supplier_key):
                continue
            if supplier_names is not None and supplier_key.lower() not in supplier_names:
                continue
            if supplier_key not in by_supplier:
                by_supplier[supplier_key] = SupplierGLState()
                order.append(supplier_key)
            state = by_supplier[supplier_key]
            if "usd" in section.lower() or "21101" in section:
                state.currency_code = "USD"
            elif "21100" in section or "egp" in section.lower():
                state.currency_code = "EGP"
            if is_ap and norm == "bill":
                state.open_bills.append(_OpenBill(amount=abs(amount), supplier=supplier_key))
            elif is_bank and ("bill payment" in tx_type.lower() or norm in {"bill_payment", "bill_payment_cheque"}):
                _apply_payment(state, abs(amount))
        gc.collect()

    vendors: list[dict[str, Any]] = []
    bills_owed_egp_native = Decimal("0")
    for name in order:
        state = by_supplier[name]
        native = sum((bill.amount for bill in state.open_bills), Decimal("0")).quantize(Decimal("0.01"))
        code = state.currency_code or "EGP"
        rate = document_rate_to_egp(code, None, rates_by_code=rates)
        egp = amount_to_egp(native, code, rate) if native > 0 else Decimal("0")
        if code == "EGP" and native > 0:
            bills_owed_egp_native += native
        vendors.append(
            {
                "supplier_name": name,
                "expected_open_native": str(native),
                "expected_open_egp": str(egp.quantize(Decimal("0.01"))),
                "currency_code": code,
            }
        )

    return {
        "vendors": vendors,
        "expected_bills_owed_egp_native": str(bills_owed_egp_native.quantize(Decimal("0.01"))),
    }
