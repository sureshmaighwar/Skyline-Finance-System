"""Cross-source idempotency for QuickBooks bulk imports."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from core.models import Bill, BillPayment, BillPaymentLine, Expense, JournalEntry

_QB_GL_MEMO_TAG = "[QB:GL:"


def qb_gl_memo_marker(key: str) -> str:
    return f"{_QB_GL_MEMO_TAG}{key}]"


def supplier_import_marker(idempotency_key: str) -> str:
    return f"QuickBooks import: {idempotency_key}"


def is_supplier_import_duplicate(idempotency_key: str) -> bool:
    if not idempotency_key:
        return False
    marker = supplier_import_marker(idempotency_key)
    if BillPayment.objects.filter(memo__icontains=idempotency_key).exists():
        return True
    if BillPayment.objects.filter(memo__icontains=marker).exists():
        return True
    if Expense.objects.filter(memo__startswith=f"[QB:{idempotency_key}]").exists():
        return True
    return False


def is_cross_import_duplicate(*, supplier_key: str = "", gl_key: str = "") -> bool:
    if supplier_key and is_supplier_import_duplicate(supplier_key):
        return True
    if gl_key:
        marker = qb_gl_memo_marker(gl_key)
        if Expense.objects.filter(memo__icontains=marker).exists():
            return True
        if JournalEntry.objects.filter(memo__icontains=marker).exists():
            return True
        if BillPayment.objects.filter(memo__icontains=marker).exists():
            return True
    if supplier_key and gl_key:
        if BillPayment.objects.filter(memo__icontains=supplier_key).filter(memo__icontains=_QB_GL_MEMO_TAG).exists():
            return True
    return False


def is_gl_duplicate_of_supplier_transaction(
    *,
    supplier_id: int | None,
    payment_date: date,
    amount: Decimal,
    document_kind: str,
) -> bool:
    """Skip GL linked docs when Transaction List import already created the same supplier event."""
    if not supplier_id or amount <= 0:
        return False
    qty_amount = _quantize_amount(amount)
    if document_kind == "expense":
        return Expense.objects.filter(
            supplier_id=supplier_id,
            payment_date=payment_date,
            total=qty_amount,
            memo__startswith="[QB:",
        ).exists()
    if document_kind == "bill_payment":
        payment_ids = (
            BillPaymentLine.objects.filter(bill__supplier_id=supplier_id, bill_payment__payment_date=payment_date)
            .values_list("bill_payment_id", flat=True)
            .distinct()
        )
        for payment in BillPayment.objects.filter(pk__in=payment_ids):
            if _quantize_amount(payment.total_amount) != qty_amount:
                continue
            memo = payment.memo or ""
            if "QuickBooks import:" in memo and "[QB:GL:" not in memo:
                return True
        return False
    return False


def is_gl_duplicate_vendor_credit(
    *,
    supplier_id: int,
    bill_date: date,
    amount: Decimal,
) -> bool:
    """Skip GL vendor credit when an open credit bill already exists for the same business key."""
    if not supplier_id or amount >= 0:
        return False
    target = _quantize_amount(abs(amount))
    for bill in Bill.objects.filter(
        supplier_id=supplier_id,
        bill_date=bill_date,
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__lt=0,
    ):
        if _quantize_amount(abs(Decimal(str(bill.balance_due or "0")))) == target:
            return True
    return False


def _quantize_amount(value: Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))
