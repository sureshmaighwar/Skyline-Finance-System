"""Repair GL backfill bill payments that closed bills anachronistically."""

from __future__ import annotations

from dataclasses import dataclass
from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import F, Q

from core.accounting_docs_services import _quantize
from core.import_services.gl_transaction_router import (
    _GL_MEMO_KEY_PATTERN,
    _QB_IMPORT_PAYMENT_KEY_RE,
)
from core.models import BankRegisterEntry, Bill, BillPayment, BillPaymentLine

_GL_PAYMENT_MARKER = "QB-GL-"


def _extract_gl_fingerprint_from_memo(memo: str) -> str | None:
    """Return primary GL fingerprint embedded in a document memo."""
    for match in _GL_MEMO_KEY_PATTERN.finditer(memo or ""):
        return match.group(1)
    import_match = _QB_IMPORT_PAYMENT_KEY_RE.search(memo or "")
    if import_match:
        return import_match.group(1)
    return None


def _delete_bill_payment_and_register(payment: BillPayment) -> None:
    bill_ids = list(payment.lines.values_list("bill_id", flat=True))
    BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT,
        source_id=payment.id,
    ).delete()
    payment.delete()
    for bill_id in bill_ids:
        bill = Bill.objects.select_for_update().filter(pk=bill_id).first()
        if not bill:
            continue
        _apply_bill_balance(bill, _recalculate_bill_balance(bill))


def plan_duplicate_gl_bill_payment_repair() -> dict[str, Any]:
    """Dry-run: duplicate GL bill payments sharing the same fingerprint key."""
    by_key: dict[str, list[BillPayment]] = defaultdict(list)
    for payment in BillPayment.objects.filter(memo__icontains=_GL_PAYMENT_MARKER).order_by("id"):
        key = _extract_gl_fingerprint_from_memo(payment.memo or "")
        if key:
            by_key[key].append(payment)

    to_remove: list[dict[str, str | int]] = []
    for key, payments in by_key.items():
        if len(payments) <= 1:
            continue
        for payment in payments[1:]:
            to_remove.append(
                {
                    "payment_id": payment.id,
                    "payment_date": payment.payment_date.isoformat() if payment.payment_date else "",
                    "fingerprint": key,
                    "memo": (payment.memo or "")[:120],
                }
            )
    return {
        "payments_to_remove": len(to_remove),
        "duplicate_key_groups": sum(1 for payments in by_key.values() if len(payments) > 1),
        "samples": to_remove[:15],
    }


@transaction.atomic
def apply_duplicate_gl_bill_payment_repair() -> dict[str, Any]:
    """Remove duplicate GL bill payments (keep earliest per fingerprint) and recalc bill balances."""
    plan = plan_duplicate_gl_bill_payment_repair()
    if plan["payments_to_remove"] == 0:
        return {**plan, "payments_removed": 0, "bills_recalculated": 0}

    by_key: dict[str, list[BillPayment]] = defaultdict(list)
    for payment in BillPayment.objects.filter(memo__icontains=_GL_PAYMENT_MARKER).order_by("id"):
        key = _extract_gl_fingerprint_from_memo(payment.memo or "")
        if key:
            by_key[key].append(payment)

    removed = 0
    bill_ids: set[int] = set()
    for payments in by_key.values():
        if len(payments) <= 1:
            continue
        for payment in payments[1:]:
            bill_ids.update(payment.lines.values_list("bill_id", flat=True))
            _delete_bill_payment_and_register(payment)
            removed += 1

    bills_recalculated = 0
    for bill_id in bill_ids:
        bill = Bill.objects.select_for_update().filter(pk=bill_id).first()
        if not bill:
            continue
        _apply_bill_balance(bill, _recalculate_bill_balance(bill))
        bills_recalculated += 1

    return {
        **plan,
        "payments_removed": removed,
        "bills_recalculated": bills_recalculated,
        "bill_payments_after": BillPayment.objects.filter(memo__icontains=_GL_PAYMENT_MARKER).count(),
    }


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
    from core.accounting_docs_services import JE_TOLERANCE

    if balance <= JE_TOLERANCE:
        bill.balance_due = Decimal("0")
        bill.status = Bill.STATUS_PAID
    else:
        bill.balance_due = balance
        if balance >= _quantize(Decimal(str(bill.total or "0"))):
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


def plan_duplicate_vendor_credit_repair() -> dict[str, Any]:
    """Dry-run: duplicate OPEN vendor credit bills sharing supplier/date/amount."""
    groups: dict[tuple[int, str, str], list[Bill]] = defaultdict(list)
    for bill in Bill.objects.filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__lt=0,
    ).select_related("supplier").order_by("id"):
        key = (
            bill.supplier_id,
            str(_quantize(abs(Decimal(str(bill.balance_due or "0"))))),
            bill.bill_date.isoformat() if bill.bill_date else "",
        )
        groups[key].append(bill)

    to_remove: list[dict[str, str | int]] = []
    for key, bills in groups.items():
        if len(bills) <= 1:
            continue
        for bill in bills[1:]:
            to_remove.append(
                {
                    "bill_id": bill.id,
                    "supplier_id": key[0],
                    "supplier_name": bill.supplier.display_name if bill.supplier_id else "",
                    "bill_date": key[2],
                    "balance_due": str(bill.balance_due),
                    "bill_no": bill.bill_no or "",
                }
            )
    return {
        "credits_to_remove": len(to_remove),
        "duplicate_groups": sum(1 for bills in groups.values() if len(bills) > 1),
        "samples": to_remove[:15],
    }


@transaction.atomic
def apply_duplicate_vendor_credit_repair() -> dict[str, Any]:
    """Remove duplicate vendor credit bills (keep earliest per supplier/date/amount)."""
    from core.accounting_docs_services import delete_bill

    plan = plan_duplicate_vendor_credit_repair()
    if plan["credits_to_remove"] == 0:
        return {**plan, "credits_removed": 0}

    groups: dict[tuple[int, str, str], list[Bill]] = defaultdict(list)
    for bill in Bill.objects.filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__lt=0,
    ).order_by("id"):
        key = (
            bill.supplier_id,
            str(_quantize(abs(Decimal(str(bill.balance_due or "0"))))),
            bill.bill_date.isoformat() if bill.bill_date else "",
        )
        groups[key].append(bill)

    removed = 0
    for bills in groups.values():
        if len(bills) <= 1:
            continue
        for bill in bills[1:]:
            delete_bill(bill.id)
            removed += 1

    return {
        **plan,
        "credits_removed": removed,
        "open_vendor_credits_after": Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__lt=0,
        ).count(),
    }


def plan_register_manual_bill_balance_repair() -> dict[str, Any]:
    """Dry-run: recalculate balance_due/status for register-origin RM bills."""
    from core.register_manual_services import REGISTER_MISC_SUPPLIER_NAME

    qs = Bill.objects.filter(
        Q(bill_no__startswith="RM-") | Q(supplier__display_name__iexact=REGISTER_MISC_SUPPLIER_NAME)
    ).select_related("supplier")
    samples: list[dict[str, str | int]] = []
    would_change = 0
    for bill in qs.order_by("id"):
        new_balance = _recalculate_bill_balance(bill)
        old_balance = _quantize(Decimal(str(bill.balance_due or "0")))
        status_would_change = (
            (new_balance <= Decimal("0.01") and bill.status != Bill.STATUS_PAID)
            or (
                Decimal("0.01") < new_balance < _quantize(Decimal(str(bill.total or "0")))
                and bill.status != Bill.STATUS_PARTIAL
            )
            or (
                new_balance >= _quantize(Decimal(str(bill.total or "0")))
                and bill.status != Bill.STATUS_OPEN
            )
        )
        if new_balance != old_balance or status_would_change:
            would_change += 1
            if len(samples) < 15:
                samples.append(
                    {
                        "bill_id": bill.id,
                        "bill_no": bill.bill_no or "",
                        "old_balance": str(old_balance),
                        "new_balance": str(new_balance),
                        "old_status": bill.status,
                    }
                )
    return {"bills_to_recalc": would_change, "samples": samples}


@transaction.atomic
def apply_register_manual_bill_balance_repair(*, fix_partial: bool = False) -> dict[str, Any]:
    """Recalculate balance_due/status for register-origin RM bills from payment lines."""
    from core.accounting_docs_services import JE_TOLERANCE
    from core.register_manual_services import REGISTER_MISC_SUPPLIER_NAME

    qs = (
        Bill.objects.filter(
            Q(bill_no__startswith="RM-") | Q(supplier__display_name__iexact=REGISTER_MISC_SUPPLIER_NAME)
        )
        .select_for_update()
        .order_by("id")
    )
    recalculated = 0
    review: list[dict[str, str | int]] = []
    for bill in qs:
        old_balance = _quantize(Decimal(str(bill.balance_due or "0")))
        old_status = bill.status
        new_balance = _recalculate_bill_balance(bill)
        _apply_bill_balance(bill, new_balance)
        if new_balance != old_balance or bill.status != old_status:
            recalculated += 1
        if fix_partial and bill.balance_due > JE_TOLERANCE:
            line_count = BillPaymentLine.objects.filter(bill_id=bill.id).count()
            if line_count == 1:
                line = BillPaymentLine.objects.filter(bill_id=bill.id).select_related("bill_payment").first()
                if line:
                    applied = _quantize(Decimal(str(line.payment_amount or "0"))) + _quantize(
                        Decimal(str(line.credit_applied or "0"))
                    )
                    if applied < _quantize(Decimal(str(bill.total or "0"))):
                        review.append(
                            {
                                "bill_id": bill.id,
                                "bill_no": bill.bill_no or "",
                                "balance_due": str(bill.balance_due),
                                "applied": str(applied),
                                "total": str(bill.total),
                            }
                        )
    return {
        "bills_recalculated": recalculated,
        "partial_review": review,
        "fix_partial": fix_partial,
    }
