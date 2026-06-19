"""Simulate supplier open AP from parsed QuickBooks Transaction List rows."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from core.fx_services import amount_to_egp, document_rate_to_egp
from core.import_services.supplier_transactions import normalize_amount_for_tx_type


@dataclass
class _OpenBill:
    amount: Decimal
    memo: str = ""
    ref: str = ""
    source_row: int = 0


@dataclass
class _PendingPayment:
    amount: Decimal
    memo: str = ""
    ref: str = ""
    source_row: int = 0
    currency_code: str = "EGP"


@dataclass
class SupplierAPState:
    currency_code: str = "EGP"
    open_bills: list[_OpenBill] = field(default_factory=list)
    pending_payments: list[_PendingPayment] = field(default_factory=list)
    unapplied_orphans: list[_PendingPayment] = field(default_factory=list)
    payments_deferred_applied: int = 0


def _quantize(value: Decimal | int | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def pending_eligible_for_bill(
    pending: list[_PendingPayment],
    bill_source_row: int,
) -> list[_PendingPayment]:
    """Only payments immediately before this bill in CSV (row N pays row N+1 bill)."""
    target = bill_source_row - 1
    if target <= 0:
        return []
    return [payment for payment in pending if payment.source_row == target]


def _match_bill_index(state: SupplierAPState, pay_amount: Decimal, memo: str, ref: str) -> int | None:
    """Match open bills for inline payments (bill already exists): amount, memo, ref, then FIFO."""
    for idx, bill in enumerate(state.open_bills):
        if bill.amount > 0 and bill.amount == pay_amount:
            return idx
    memo_l = (memo or "").strip().lower()
    if memo_l:
        for idx, bill in enumerate(state.open_bills):
            if bill.amount > 0 and memo_l in (bill.memo or "").lower():
                return idx
    ref_clean = (ref or "").strip()
    if ref_clean:
        for idx, bill in enumerate(state.open_bills):
            if bill.amount > 0 and ref_clean in (bill.ref or ""):
                return idx
    for idx, bill in enumerate(state.open_bills):
        if bill.amount > 0:
            return idx
    return None


def _apply_payment_to_bills(
    state: SupplierAPState,
    pay_amount: Decimal,
    *,
    memo: str = "",
    ref: str = "",
) -> Decimal:
    """Apply payment to open bills; return unapplied remainder."""
    remaining = _quantize(abs(pay_amount))
    while remaining > 0:
        idx = _match_bill_index(state, remaining, memo, ref)
        if idx is None:
            break
        bill = state.open_bills[idx]
        apply_amt = min(remaining, bill.amount)
        bill.amount = _quantize(bill.amount - apply_amt)
        remaining = _quantize(remaining - apply_amt)
        if bill.amount <= 0:
            state.open_bills.pop(idx)
    return remaining


def _apply_payment_to_bill_source_row(
    state: SupplierAPState,
    pay_amount: Decimal,
    bill_source_row: int,
) -> Decimal:
    """Apply deferred payment only to the bill created on this CSV source row."""
    remaining = _quantize(abs(pay_amount))
    for idx, bill in enumerate(state.open_bills):
        if bill.source_row != bill_source_row or bill.amount <= 0:
            continue
        apply_amt = min(remaining, bill.amount)
        bill.amount = _quantize(bill.amount - apply_amt)
        remaining = _quantize(remaining - apply_amt)
        if bill.amount <= 0:
            state.open_bills.pop(idx)
        break
    return remaining


def _try_apply_pending(state: SupplierAPState, bill_source_row: int) -> None:
    eligible = pending_eligible_for_bill(state.pending_payments, bill_source_row)
    if not eligible:
        return
    target_row = bill_source_row - 1
    still_pending = [payment for payment in state.pending_payments if payment.source_row != target_row]
    for pending in eligible:
        remainder = _apply_payment_to_bill_source_row(state, pending.amount, bill_source_row)
        if remainder <= 0:
            state.payments_deferred_applied += 1
        else:
            still_pending.append(
                _PendingPayment(
                    amount=remainder,
                    memo=pending.memo,
                    ref=pending.ref,
                    source_row=pending.source_row,
                    currency_code=pending.currency_code,
                )
            )
    state.pending_payments = still_pending


def _apply_credit(state: SupplierAPState, credit_amount: Decimal) -> None:
    """Apply vendor credit/deposit (negative normalized amount) against open bills FIFO."""
    remaining = _quantize(abs(credit_amount))
    for bill in state.open_bills:
        if remaining <= 0:
            break
        if bill.amount <= 0:
            continue
        apply_amt = min(bill.amount, remaining)
        bill.amount = _quantize(bill.amount - apply_amt)
        remaining = _quantize(remaining - apply_amt)
    state.open_bills = [bill for bill in state.open_bills if bill.amount != 0]
    if remaining > 0:
        state.open_bills.append(_OpenBill(amount=-remaining))


def _open_balance_native(state: SupplierAPState) -> Decimal:
    if not state.open_bills:
        return Decimal("0.00")
    return _quantize(sum((bill.amount for bill in state.open_bills), Decimal("0")))


def _process_row(state: SupplierAPState, row: dict[str, Any]) -> None:
    tx_type = row.get("tx_type") or ""
    if tx_type in {"exchange", "other"} or row.get("action") == "skip":
        return
    if row.get("errors"):
        return

    raw_amount = Decimal(str(row.get("amount") or "0"))
    amount = normalize_amount_for_tx_type(tx_type, raw_amount) or Decimal("0")
    if amount == 0:
        return

    memo = str(row.get("memo") or "")
    ref = str(row.get("number") or "")
    source_row = int(row.get("source_row") or 0)
    currency_code = str(row.get("currency_code") or state.currency_code or "EGP")
    state.currency_code = currency_code

    if tx_type == "bill":
        state.open_bills.append(_OpenBill(amount=_quantize(amount), memo=memo, ref=ref, source_row=source_row))
        _try_apply_pending(state, source_row)
    elif tx_type in {"supplier_credit", "deposit"}:
        _apply_credit(state, amount)
    elif tx_type == "bill_payment":
        remainder = _apply_payment_to_bills(state, amount, memo=memo, ref=ref)
        if remainder > 0 and not any(bill.amount > 0 for bill in state.open_bills):
            state.pending_payments.append(
                _PendingPayment(
                    amount=remainder,
                    memo=memo,
                    ref=ref,
                    source_row=source_row,
                    currency_code=currency_code,
                )
            )
        elif remainder > 0:
            state.unapplied_orphans.append(
                _PendingPayment(
                    amount=remainder,
                    memo=memo,
                    ref=ref,
                    source_row=source_row,
                    currency_code=currency_code,
                )
            )


def flush_supplier_orphans(state: SupplierAPState) -> None:
    """Move remaining deferred payments to true orphan list."""
    state.unapplied_orphans.extend(state.pending_payments)
    state.pending_payments.clear()


def simulate_supplier_ap_from_rows(
    parsed_rows: list[dict[str, Any]],
    *,
    rates_by_code: dict[str, Decimal] | None = None,
) -> dict[str, Any]:
    """Simulate per-vendor open AP using adjacent-pair deferral (matches import commit logic)."""
    from core.accounting_docs_services import _currency_rates_map

    rates = rates_by_code or _currency_rates_map()
    by_supplier: dict[str, SupplierAPState] = {}
    order: list[str] = []

    sorted_rows = sorted(
        parsed_rows,
        key=lambda row: (
            row.get("supplier_name") or "",
            int(row.get("source_row") or 0),
        ),
    )
    current_supplier = None
    for row in sorted_rows:
        supplier_name = str(row.get("supplier_name") or "").strip()
        if not supplier_name:
            continue
        if supplier_name != current_supplier:
            if current_supplier and current_supplier in by_supplier:
                flush_supplier_orphans(by_supplier[current_supplier])
            current_supplier = supplier_name
        if supplier_name not in by_supplier:
            by_supplier[supplier_name] = SupplierAPState()
            order.append(supplier_name)
        currency_code = row.get("currency_code")
        if currency_code:
            by_supplier[supplier_name].currency_code = str(currency_code)
        _process_row(by_supplier[supplier_name], row)

    if current_supplier and current_supplier in by_supplier:
        flush_supplier_orphans(by_supplier[current_supplier])

    vendors: list[dict[str, Any]] = []
    bills_owed_egp = Decimal("0")
    total_deferred_applied = 0
    total_orphans = 0

    for name in order:
        state = by_supplier[name]
        native = _open_balance_native(state)
        code = state.currency_code or "EGP"
        rate = document_rate_to_egp(code, None, rates_by_code=rates)
        egp = amount_to_egp(native, code, rate) if native > 0 else Decimal("0")
        if native > 0:
            bills_owed_egp += egp
        total_deferred_applied += state.payments_deferred_applied
        total_orphans += len(state.unapplied_orphans)
        vendors.append(
            {
                "supplier_name": name,
                "expected_open_native": str(native),
                "expected_open_egp": str(_quantize(egp)),
                "currency_code": code,
                "payments_deferred_applied": state.payments_deferred_applied,
                "unapplied_orphan_count": len(state.unapplied_orphans),
            }
        )

    return {
        "vendors": vendors,
        "expected_bills_owed_egp": str(_quantize(bills_owed_egp)),
        "payments_deferred_applied": total_deferred_applied,
        "unapplied_orphan_count": total_orphans,
    }
