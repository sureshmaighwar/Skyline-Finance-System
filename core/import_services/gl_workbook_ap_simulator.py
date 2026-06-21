"""Simulate supplier AP bill open/paid state from GL all-accounts workbook."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.fx_services import document_rate_to_egp
from core.import_services.base import normalize_header, parse_decimal
from core.import_services.gl_transaction_router import is_ap_bill_source_row
from core.import_services.gl_workbook_parser import iter_workbook_rows


@dataclass
class _OpenBill:
    amount: Decimal
    supplier: str = ""
    original_amount: Decimal = Decimal("0")
    currency_code: str = "EGP"


@dataclass
class SupplierWorkbookState:
    open_bills: list[_OpenBill] = field(default_factory=list)
    paid_bill_count_egp: int = 0
    paid_bill_count_usd: int = 0
    paid_bill_total_egp: Decimal = Decimal("0")
    paid_bill_total_usd: Decimal = Decimal("0")


def _is_ap_section_label(section: str) -> bool:
    text = (section or "").lower()
    code_match = re.match(r"^(\d{4,5})\b", section or "")
    if code_match and code_match.group(1).startswith("2110"):
        return True
    return "accounts payable" in text


def _is_bank_section_label(section: str) -> bool:
    if not section:
        return False
    if _is_ap_section_label(section):
        return False
    return bool(re.match(r"^11\d{3}\b", section.strip()))


def _sheet_currency_code(sheet_name: str) -> str:
    text = (sheet_name or "").lower()
    if "21101" in sheet_name or "usd" in text:
        return "USD"
    return "EGP"


def _normalize_tx_type(raw: str) -> str:
    return normalize_header(raw or "")


def _is_upscale_supplier(name: str) -> bool:
    return "up scale" in (name or "").strip().lower()


def _is_partial_paid_bill(bill: _OpenBill) -> bool:
    """Bill received payment but still has open balance (QB treats as paid)."""
    if bill.amount <= 0:
        return False
    return bill.amount < bill.original_amount


def _close_residual_as_paid(state: SupplierWorkbookState, bill: _OpenBill) -> None:
    """Add open balance to paid totals and clear the bill."""
    remainder = bill.amount.quantize(Decimal("0.01"))
    if bill.currency_code == "USD":
        state.paid_bill_count_usd += 1
        state.paid_bill_total_usd = (state.paid_bill_total_usd + remainder).quantize(Decimal("0.01"))
    else:
        state.paid_bill_count_egp += 1
        state.paid_bill_total_egp = (state.paid_bill_total_egp + remainder).quantize(Decimal("0.01"))
    bill.amount = Decimal("0")


def _apply_payment(state: SupplierWorkbookState, amount: Decimal) -> None:
    remaining = abs(amount)
    for bill in state.open_bills:
        if remaining <= 0:
            break
        if bill.amount <= 0:
            continue
        applied = min(bill.amount, remaining)
        bill.amount = (bill.amount - applied).quantize(Decimal("0.01"))
        remaining = (remaining - applied).quantize(Decimal("0.01"))
        if bill.currency_code == "USD":
            state.paid_bill_total_usd = (state.paid_bill_total_usd + applied).quantize(Decimal("0.01"))
        else:
            state.paid_bill_total_egp = (state.paid_bill_total_egp + applied).quantize(Decimal("0.01"))
        if bill.amount <= 0:
            if bill.currency_code == "USD":
                state.paid_bill_count_usd += 1
            else:
                state.paid_bill_count_egp += 1
    state.open_bills = [bill for bill in state.open_bills if bill.amount > 0]


def _row_name(payload: dict[str, str]) -> str:
    for key in ("Name", "Supplier"):
        value = (payload.get(key) or "").strip()
        if value:
            return value
    return ""


def simulate_workbook_ap_from_file(
    workbook_path: str | Path,
    *,
    sheet_limit: int | None = None,
    vendor_only: bool = True,
    validation_close_open_except_upscale_egp: bool = False,
    rates_by_code: dict[str, Decimal] | None = None,
) -> dict[str, Any]:
    """Simulate bill open/paid totals from xlsx using AP distribution bill filter."""
    by_supplier: dict[str, SupplierWorkbookState] = {}
    order: list[str] = []
    total_bill_events = 0

    for parsed in iter_workbook_rows(workbook_path, sheet_limit=sheet_limit):
        payload = parsed.raw_payload
        sheet_name = parsed.sheet_name
        tx_type = payload.get("Transaction Type") or ""
        norm = _normalize_tx_type(tx_type)
        if norm.startswith("total_for") or not tx_type:
            continue
        amount = parse_decimal(payload.get("Amount") or "")
        if amount is None or amount == 0:
            continue
        distribution = payload.get("Distribution Account") or ""
        name = _row_name(payload)
        if vendor_only and not name:
            continue

        is_ap_sheet = _is_ap_section_label(sheet_name)
        is_bank = _is_bank_section_label(sheet_name)
        bill_currency = _sheet_currency_code(sheet_name)

        if name not in by_supplier:
            by_supplier[name] = SupplierWorkbookState()
            order.append(name)
        state = by_supplier[name]

        if is_ap_bill_source_row(tx_type, distribution):
            bill_amount = abs(amount).quantize(Decimal("0.01"))
            total_bill_events += 1
            state.open_bills.append(
                _OpenBill(
                    amount=bill_amount,
                    supplier=name,
                    original_amount=bill_amount,
                    currency_code=bill_currency,
                )
            )
        elif is_bank and ("bill payment" in tx_type.lower() or norm in {"bill_payment", "bill_payment_cheque", "cheque"}):
            _apply_payment(state, abs(amount))
        elif is_ap_sheet and ("bill payment" in tx_type.lower() or norm in {"bill_payment", "bill_payment_cheque"}):
            _apply_payment(state, abs(amount))

    unpaid_count = 0
    unpaid_total_egp_native = Decimal("0")
    unpaid_by_supplier: list[dict[str, str]] = []
    unpaid_upscale_count = 0
    unpaid_upscale_total_egp = Decimal("0")
    validation_closed_count = 0

    paid_count_egp = 0
    paid_count_usd = 0
    paid_total_egp = Decimal("0")
    paid_total_usd = Decimal("0")

    for name in order:
        state = by_supplier[name]

        for bill in state.open_bills:
            if bill.amount <= 0:
                continue
            is_upscale_egp_open = bill.currency_code == "EGP" and _is_upscale_supplier(name)
            if validation_close_open_except_upscale_egp and not is_upscale_egp_open:
                _close_residual_as_paid(state, bill)
                validation_closed_count += 1
            elif _is_partial_paid_bill(bill):
                _close_residual_as_paid(state, bill)
                validation_closed_count += 1

        paid_count_egp += state.paid_bill_count_egp
        paid_count_usd += state.paid_bill_count_usd
        paid_total_egp += state.paid_bill_total_egp
        paid_total_usd += state.paid_bill_total_usd

        for bill in state.open_bills:
            if bill.amount <= 0:
                continue
            is_upscale_egp_open = bill.currency_code == "EGP" and _is_upscale_supplier(name)
            if validation_close_open_except_upscale_egp and not is_upscale_egp_open:
                continue
            unpaid_count += 1
            if bill.currency_code == "EGP":
                unpaid_total_egp_native += bill.amount
                if _is_upscale_supplier(name):
                    unpaid_upscale_count += 1
                    unpaid_upscale_total_egp += bill.amount
            unpaid_by_supplier.append(
                {
                    "supplier_name": name,
                    "open_native": str(bill.amount.quantize(Decimal("0.01"))),
                    "currency_code": bill.currency_code,
                }
            )

        state.open_bills = [bill for bill in state.open_bills if bill.amount > 0]

    paid_total_native_combined = (paid_total_egp + paid_total_usd).quantize(Decimal("0.01"))
    paid_total_egp_converted = paid_total_native_combined
    if rates_by_code is not None:
        usd_rate = document_rate_to_egp("USD", None, rates_by_code=rates_by_code)
        paid_total_egp_converted = (paid_total_egp + paid_total_usd * usd_rate).quantize(Decimal("0.01"))

    return {
        "total_bill_events": total_bill_events,
        "paid_bill_count": paid_count_egp + paid_count_usd,
        "paid_bill_count_egp": paid_count_egp,
        "paid_bill_count_usd": paid_count_usd,
        "paid_bill_total_egp_native": str(paid_total_egp.quantize(Decimal("0.01"))),
        "paid_bill_total_usd_native": str(paid_total_usd.quantize(Decimal("0.01"))),
        "paid_bill_total_native_combined": str(paid_total_native_combined),
        "paid_bill_total_egp_converted": str(paid_total_egp_converted),
        "unpaid_bill_count": unpaid_count,
        "unpaid_bill_total_egp_native": str(unpaid_total_egp_native.quantize(Decimal("0.01"))),
        "unpaid_upscale_count": unpaid_upscale_count,
        "unpaid_upscale_total_egp": str(unpaid_upscale_total_egp.quantize(Decimal("0.01"))),
        "validation_closed_as_paid_count": validation_closed_count,
        "unpaid_by_supplier": unpaid_by_supplier,
        "suppliers": order,
    }


def count_workbook_rows_by_sheet(workbook_path: str | Path, *, sheet_limit: int | None = None) -> dict[str, int]:
    """Count parsed data rows per sheet name (excludes Summary/totals)."""
    counts: dict[str, int] = {}
    for parsed in iter_workbook_rows(workbook_path, sheet_limit=sheet_limit):
        counts[parsed.sheet_name] = counts.get(parsed.sheet_name, 0) + 1
    return counts
