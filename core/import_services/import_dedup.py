"""Cross-source idempotency for QuickBooks bulk imports."""

from __future__ import annotations

from core.import_services.gl_transaction_router import _QB_GL_MEMO_TAG, qb_gl_memo_marker
from core.models import BillPayment, Expense, JournalEntry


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
