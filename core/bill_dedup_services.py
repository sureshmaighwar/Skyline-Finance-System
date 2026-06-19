"""Safe deduplication of duplicate open supplier bills (AP parity repair)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q

from core.accounting_docs_services import _quantize
from core.models import Bill, BillPaymentLine, Supplier

_GL_MEMO_TAG = "[QB:GL:"
_DEDUP_MEMO_PREFIX = "Deduped duplicate of bill #"


@dataclass
class BillDedupAction:
    """One duplicate bill closed in favor of a keeper."""

    keeper_id: int
    closed_id: int
    supplier_id: int
    supplier_name: str
    bill_date: str
    balance_due: str
    reason: str


def _open_bills_queryset(*, egp_only: bool = False):
    qs = Bill.objects.filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
    ).select_related("supplier", "currency")
    if egp_only:
        qs = qs.filter(currency__code="EGP")
    return qs.order_by("supplier_id", "bill_date", "id")


def _identity_key(bill: Bill) -> tuple[int, str, Decimal]:
    balance = _quantize(Decimal(str(bill.balance_due or "0")))
    return bill.supplier_id, bill.bill_date.isoformat(), balance


def _has_gl_fingerprint(bill: Bill) -> bool:
    return _GL_MEMO_TAG in (bill.memo or "")


def _has_payment_lines(bill_id: int) -> bool:
    return BillPaymentLine.objects.filter(bill_id=bill_id).exists()


def _keeper_rank(bill: Bill) -> tuple[int, int, int]:
    """Higher is better; tie-break lower bill id."""
    gl_score = 1 if _has_gl_fingerprint(bill) else 0
    payment_score = 1 if _has_payment_lines(bill.id) else 0
    return gl_score, payment_score, -bill.id


def _pick_keeper(bills: list[Bill]) -> Bill:
    return max(bills, key=_keeper_rank)


def _append_dedup_memo(bill: Bill, keeper_id: int) -> str:
    note = f"{_DEDUP_MEMO_PREFIX}{keeper_id}"
    base = (bill.memo or "").strip()
    if note in base:
        return base[:5000]
    combined = f"{base} {note}".strip() if base else note
    return combined[:5000]


def plan_open_bill_dedup(*, egp_only: bool = False) -> list[BillDedupAction]:
    """Return duplicate open bills to close (dry-run plan)."""
    groups: dict[tuple[int, str, Decimal], list[Bill]] = defaultdict(list)
    for bill in _open_bills_queryset(egp_only=egp_only):
        if not bill.supplier_id or not bill.bill_date:
            continue
        groups[_identity_key(bill)].append(bill)

    actions: list[BillDedupAction] = []
    for _key, members in sorted(groups.items(), key=lambda item: (item[0][0], item[0][1])):
        if len(members) < 2:
            continue
        keeper = _pick_keeper(members)
        supplier_name = keeper.supplier.display_name if keeper.supplier_id else "?"
        for bill in members:
            if bill.id == keeper.id:
                continue
            actions.append(
                BillDedupAction(
                    keeper_id=keeper.id,
                    closed_id=bill.id,
                    supplier_id=keeper.supplier_id,
                    supplier_name=supplier_name,
                    bill_date=keeper.bill_date.isoformat(),
                    balance_due=str(_quantize(Decimal(str(bill.balance_due or "0")))),
                    reason="duplicate_open_bill_identity",
                )
            )
    return actions


@transaction.atomic
def apply_open_bill_dedup(*, egp_only: bool = False) -> dict[str, Any]:
    """Close duplicate open bills; keep GL-tagged or lowest-id keeper per identity group."""
    actions = plan_open_bill_dedup(egp_only=egp_only)
    closed = 0
    skipped = 0
    for action in actions:
        bill = Bill.objects.select_for_update().filter(pk=action.closed_id).first()
        if not bill:
            skipped += 1
            continue
        if bill.balance_due <= 0 or bill.status == Bill.STATUS_PAID:
            skipped += 1
            continue
        bill.balance_due = Decimal("0")
        bill.status = Bill.STATUS_PAID
        bill.memo = _append_dedup_memo(bill, action.keeper_id)
        bill.save(update_fields=["balance_due", "status", "memo", "updated_at"])
        closed += 1
    return {
        "groups_found": len(actions),
        "bills_closed": closed,
        "skipped": skipped,
        "actions": actions,
        "egp_only": egp_only,
    }


def supplier_open_ap_diagnostic(*, supplier_name: str) -> dict[str, Any]:
    """Summarize open bills for a supplier (e.g. up scale parity debugging)."""
    folded = "".join(ch for ch in supplier_name.lower() if ch.isalnum())
    supplier = None
    for row in Supplier.objects.filter(is_active=True).select_related("currency"):
        names = {row.display_name or "", row.company_name or ""}
        for name in names:
            if "".join(ch for ch in name.lower() if ch.isalnum()) == folded:
                supplier = row
                break
        if supplier:
            break
    if not supplier:
        supplier = (
            Supplier.objects.filter(
                Q(display_name__icontains=supplier_name) | Q(company_name__icontains=supplier_name)
            )
            .select_related("currency")
            .first()
        )
    if not supplier:
        return {"found": False, "supplier_name": supplier_name}

    open_bills = list(
        Bill.objects.filter(
            supplier_id=supplier.id,
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        )
        .select_related("currency")
        .order_by("-balance_due", "bill_date")
    )
    all_bills = Bill.objects.filter(supplier_id=supplier.id).count()
    paid_bills = Bill.objects.filter(supplier_id=supplier.id, status=Bill.STATUS_PAID).count()
    gl_tagged = Bill.objects.filter(supplier_id=supplier.id, memo__icontains=_GL_MEMO_TAG).count()
    open_total = sum(_quantize(Decimal(str(b.balance_due or "0"))) for b in open_bills)
    currency_code = supplier.currency.code if supplier.currency_id else "EGP"

    duplicate_groups = 0
    groups: dict[tuple[str, Decimal], list[Bill]] = defaultdict(list)
    for bill in open_bills:
        groups[(bill.bill_date.isoformat(), _quantize(Decimal(str(bill.balance_due or "0"))))].append(bill)
    for members in groups.values():
        if len(members) >= 2:
            duplicate_groups += 1

    return {
        "found": True,
        "supplier_id": supplier.id,
        "supplier_name": supplier.display_name,
        "currency": currency_code,
        "all_bills": all_bills,
        "paid_bills": paid_bills,
        "gl_tagged_bills": gl_tagged,
        "open_bill_count": len(open_bills),
        "open_balance_total": str(open_total),
        "duplicate_open_groups": duplicate_groups,
        "open_bills": [
            {
                "id": b.id,
                "bill_no": b.bill_no,
                "bill_date": b.bill_date.isoformat(),
                "balance_due": str(b.balance_due),
                "has_gl_fingerprint": _has_gl_fingerprint(b),
                "has_payments": _has_payment_lines(b.id),
            }
            for b in open_bills[:25]
        ],
    }
