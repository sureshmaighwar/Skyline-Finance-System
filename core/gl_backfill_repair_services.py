"""Repair GL backfill bill payments that closed bills anachronistically."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import F

from core.accounting_docs_services import _quantize
from core.models import BankRegisterEntry, Bill, BillPayment, BillPaymentLine

_GL_PAYMENT_MARKER = "QB-GL-"


@dataclass
class _RemovedLine:
    line_id: int
    bill_id: int
    payment_id: int
    payment_date: str
    bill_date: str
    amount: str


def _recalculate_bill_balance(bill: Bill) -> Decimal:
    """Recompute balance_due from bill total minus chronologically valid payment lines."""
    applied = Decimal("0")
    for line in BillPaymentLine.objects.filter(bill_id=bill.id).select_related("bill_payment"):
        pay_date = line.bill_payment.payment_date
        if bill.bill_date and pay_date and pay_date < bill.bill_date:
            continue
        applied += _quantize(Decimal(str(line.payment_amount or "0")))
        applied += _quantize(Decimal(str(line.credit_applied or "0")))
    balance = _quantize(Decimal(str(bill.total or "0")) - applied)
    if balance < 0:
        balance = Decimal("0")
    return balance


def _apply_bill_balance(bill: Bill, balance: Decimal) -> None:
    bill.balance_due = balance
    if balance <= 0:
        bill.balance_due = Decimal("0")
        bill.status = Bill.STATUS_PAID
    elif balance >= _quantize(Decimal(str(bill.total or "0"))):
        bill.status = Bill.STATUS_OPEN
    else:
        bill.status = Bill.STATUS_PARTIAL
    bill.save(update_fields=["balance_due", "status", "updated_at"])


def plan_anachronistic_gl_payment_repair(*, egp_only: bool = False) -> dict[str, Any]:
    """Dry-run plan for GL backfill payments applied before bill date."""
    qs = BillPaymentLine.objects.filter(
        bill__bill_date__gt=F("bill_payment__payment_date"),
        bill_payment__memo__icontains=_GL_PAYMENT_MARKER,
    ).select_related("bill", "bill_payment", "bill__currency")
    if egp_only:
        qs = qs.filter(bill__currency__code="EGP")

    lines: list[_RemovedLine] = []
    bill_ids: set[int] = set()
    payment_ids: set[int] = set()
    amount_total = Decimal("0")
    for line in qs.order_by("bill_payment__payment_date", "id"):
        bill_ids.add(line.bill_id)
        payment_ids.add(line.bill_payment_id)
        amount_total += _quantize(Decimal(str(line.payment_amount or "0")))
        lines.append(
            _RemovedLine(
                line_id=line.id,
                bill_id=line.bill_id,
                payment_id=line.bill_payment_id,
                payment_date=line.bill_payment.payment_date.isoformat(),
                bill_date=line.bill.bill_date.isoformat() if line.bill.bill_date else "",
                amount=str(line.payment_amount),
            )
        )

    return {
        "lines_to_remove": len(lines),
        "bills_affected": len(bill_ids),
        "payments_affected": len(payment_ids),
        "amount_reversed": str(_quantize(amount_total)),
        "samples": [line.__dict__ for line in lines[:15]],
        "egp_only": egp_only,
    }


@transaction.atomic
def apply_anachronistic_gl_payment_repair(*, egp_only: bool = False) -> dict[str, Any]:
    """Remove invalid GL payment lines and recalculate bill balances."""
    plan = plan_anachronistic_gl_payment_repair(egp_only=egp_only)
    if plan["lines_to_remove"] == 0:
        return {**plan, "lines_removed": 0, "bills_reopened": 0, "payments_deleted": 0}

    qs = BillPaymentLine.objects.filter(
        bill__bill_date__gt=F("bill_payment__payment_date"),
        bill_payment__memo__icontains=_GL_PAYMENT_MARKER,
    )
    if egp_only:
        qs = qs.filter(bill__currency__code="EGP")

    bill_ids = set(qs.values_list("bill_id", flat=True))
    payment_ids = set(qs.values_list("bill_payment_id", flat=True))
    removed = qs.count()
    qs.delete()

    bills_reopened = 0
    for bill_id in bill_ids:
        bill = Bill.objects.select_for_update().filter(pk=bill_id).first()
        if not bill:
            continue
        new_balance = _recalculate_bill_balance(bill)
        was_closed = bill.status == Bill.STATUS_PAID and bill.balance_due == 0
        _apply_bill_balance(bill, new_balance)
        if was_closed and new_balance > 0:
            bills_reopened += 1

    payments_deleted = 0
    for payment_id in payment_ids:
        payment = BillPayment.objects.filter(pk=payment_id).first()
        if not payment or payment.lines.exists():
            continue
        BankRegisterEntry.objects.filter(
            source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT,
            source_id=payment.id,
        ).delete()
        payment.delete()
        payments_deleted += 1

    return {
        **plan,
        "lines_removed": removed,
        "bills_reopened": bills_reopened,
        "payments_deleted": payments_deleted,
    }
