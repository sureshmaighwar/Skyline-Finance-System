"""Shared purge of QuickBooks-imported supplier AP documents."""

from __future__ import annotations

from typing import TypedDict

from django.db.models import Q

from core.models import BankRegisterEntry, Bill, BillPayment, BillPaymentLine, Expense


class QbApPurgeStats(TypedDict):
    register_rows: int
    bills: int
    bill_payments: int
    bill_payment_lines: int
    expenses: int


def purge_qb_supplier_ap() -> QbApPurgeStats:
    """Delete QB-tagged bills, payments, expenses, and related register rows.

    Supplier master records are not touched.
    """
    qb_bills = Bill.objects.filter(
        Q(bill_no__startswith="QB-") | Q(memo__icontains="QuickBooks vendor open balance")
    )
    bill_ids = list(qb_bills.values_list("id", flat=True))
    payment_ids = list(BillPayment.objects.filter(memo__icontains="QuickBooks import").values_list("id", flat=True))

    register_filter = Q(memo__icontains="QuickBooks import")
    if payment_ids:
        register_filter |= Q(source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT, source_id__in=payment_ids)
    register_count, _ = BankRegisterEntry.objects.filter(register_filter).delete()

    line_filter = Q(bill_payment_id__in=payment_ids)
    if bill_ids:
        line_filter |= Q(bill_id__in=bill_ids)
    payment_line_count, _ = BillPaymentLine.objects.filter(line_filter).delete()
    payment_count, _ = BillPayment.objects.filter(id__in=payment_ids).delete()
    bill_count, _ = qb_bills.delete()
    expense_count, _ = Expense.objects.filter(memo__startswith="[QB:").delete()

    return {
        "register_rows": register_count,
        "bills": bill_count,
        "bill_payments": payment_count,
        "bill_payment_lines": payment_line_count,
        "expenses": expense_count,
    }
