"""Post-import AP reconciliation mirroring gl_workbook_ap_simulator validation rules."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from django.db import transaction

from core.accounting_docs_services import _quantize
from core.gl_backfill_repair_services import (
    apply_duplicate_gl_bill_payment_repair,
    plan_duplicate_gl_bill_payment_repair,
)
from core.management.commands.restore_open_bills_from_unpaid_xls import restore_open_bills_from_unpaid_xls
from core.models import Bill


def _is_upscale_supplier(name: str) -> bool:
    return "up scale" in (name or "").strip().lower()


def _is_upscale_egp_open_bill(bill: Bill) -> bool:
    currency_code = bill.currency.code if bill.currency_id else "EGP"
    supplier_name = ""
    if bill.supplier_id:
        supplier_name = bill.supplier.display_name or ""
    return currency_code == "EGP" and _is_upscale_supplier(supplier_name)


def _is_partial_paid_bill(bill: Bill) -> bool:
    """Bill received payment but still has open balance (QB treats remainder as paid)."""
    balance = _quantize(Decimal(str(bill.balance_due or "0")))
    if balance <= 0:
        return False
    total = _quantize(Decimal(str(bill.total or "0")))
    return balance < total


def _bill_snapshot(bill: Bill) -> dict[str, str]:
    supplier_name = ""
    if bill.supplier_id:
        supplier_name = bill.supplier.display_name or ""
    currency_code = bill.currency.code if bill.currency_id else ""
    return {
        "bill_id": str(bill.id),
        "bill_no": bill.bill_no or "",
        "supplier_name": supplier_name,
        "currency_code": currency_code,
        "total": str(bill.total),
        "balance_due": str(bill.balance_due),
        "status": bill.status,
    }


def plan_close_partial_paid_bills() -> dict[str, Any]:
    """Dry-run: bills with partial balance that QB validation closes as paid."""
    candidates: list[dict[str, str]] = []
    for bill in Bill.objects.filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
    ).select_related("supplier", "currency"):
        if _is_partial_paid_bill(bill):
            candidates.append(_bill_snapshot(bill))
    return {"partial_paid_to_close": len(candidates), "bills": candidates}


@transaction.atomic
def apply_close_partial_paid_bills() -> dict[str, Any]:
    """Zero residual balance on partial-paid bills (mirror simulator _close_residual_as_paid)."""
    plan = plan_close_partial_paid_bills()
    closed = 0
    for item in plan["bills"]:
        bill = Bill.objects.select_for_update().filter(pk=int(item["bill_id"])).first()
        if not bill or not _is_partial_paid_bill(bill):
            continue
        bill.balance_due = Decimal("0")
        bill.status = Bill.STATUS_PAID
        note = "[GL reconcile: partial-paid closed as paid per QB validation]"
        bill.memo = f"{(bill.memo or '').strip()} {note}".strip()[:5000]
        bill.save(update_fields=["balance_due", "status", "memo", "updated_at"])
        closed += 1
    return {**plan, "closed_count": closed}


def plan_close_non_upscale_open_bills() -> dict[str, Any]:
    """Dry-run: open bills that are not Up Scale EGP (validation_close_open_except_upscale_egp)."""
    candidates: list[dict[str, str]] = []
    qs = Bill.objects.filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
    ).select_related("supplier", "currency")
    for bill in qs:
        if _is_upscale_egp_open_bill(bill):
            continue
        candidates.append(_bill_snapshot(bill))
    return {"non_upscale_open_to_close": len(candidates), "bills": candidates}


@transaction.atomic
def apply_close_non_upscale_open_bills() -> dict[str, Any]:
    """Close stray open bills that are not Up Scale EGP (validation rule)."""
    plan = plan_close_non_upscale_open_bills()
    closed = 0
    for item in plan["bills"]:
        bill = Bill.objects.select_for_update().filter(pk=int(item["bill_id"])).first()
        if not bill or _is_upscale_egp_open_bill(bill):
            continue
        if bill.balance_due <= 0:
            continue
        bill.balance_due = Decimal("0")
        bill.status = Bill.STATUS_PAID
        note = "[GL reconcile: non-Up-Scale open closed per QB validation]"
        bill.memo = f"{(bill.memo or '').strip()} {note}".strip()[:5000]
        bill.save(update_fields=["balance_due", "status", "memo", "updated_at"])
        closed += 1
    return {**plan, "closed_count": closed}


def plan_ap_post_reconcile(
    *,
    unpaid_xls_path: str | Path | None = None,
) -> dict[str, Any]:
    """Combined dry-run for AP post-import reconciliation."""
    partial_plan = plan_close_partial_paid_bills()
    non_upscale_plan = plan_close_non_upscale_open_bills()
    dedup_plan = plan_duplicate_gl_bill_payment_repair()
    restore_plan: dict[str, Any] = {"skipped": True, "reason": "no_unpaid_xls_path"}
    xls_path = Path(unpaid_xls_path).expanduser() if unpaid_xls_path else None
    if xls_path and xls_path.is_file():
        restore_plan = {"skipped": False, "xls_path": str(xls_path)}
    open_bills = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL], balance_due__gt=0).count()
    upscale_open = Bill.objects.filter(
        supplier__display_name__icontains="up scale",
        balance_due__gt=0,
        currency__code="EGP",
    ).count()
    return {
        "partial_paid_to_close": partial_plan["partial_paid_to_close"],
        "non_upscale_open_to_close": non_upscale_plan["non_upscale_open_to_close"],
        "duplicate_bill_payments": dedup_plan["payments_to_remove"],
        "open_bills_before": open_bills,
        "upscale_open_before": upscale_open,
        "partial_samples": partial_plan["bills"][:5],
        "non_upscale_samples": non_upscale_plan["bills"][:5],
        "dedup_samples": dedup_plan.get("samples", [])[:5],
        "restore": restore_plan,
    }


@transaction.atomic
def apply_ap_post_reconcile(
    user,
    *,
    unpaid_xls_path: str | Path | None = None,
    close_extra_from_xls: bool = True,
) -> dict[str, Any]:
    """Apply partial close, non-upscale close, bill-payment dedup, and Unpaid Bills.xls restore."""
    partial_result = apply_close_partial_paid_bills()
    non_upscale_result = apply_close_non_upscale_open_bills()
    dedup_result = apply_duplicate_gl_bill_payment_repair()
    restore_result: dict[str, Any] = {"skipped": True}
    xls_path = Path(unpaid_xls_path).expanduser() if unpaid_xls_path else None
    if xls_path and xls_path.is_file():
        restore_result = restore_open_bills_from_unpaid_xls(
            xls_path,
            user,
            close_extra=close_extra_from_xls,
            egp_only=True,
        )
    open_bills = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL], balance_due__gt=0).count()
    upscale_open = Bill.objects.filter(
        supplier__display_name__icontains="up scale",
        balance_due__gt=0,
        currency__code="EGP",
    ).count()
    upscale_total = sum(
        _quantize(Decimal(str(b.balance_due or "0")))
        for b in Bill.objects.filter(
            supplier__display_name__icontains="up scale",
            balance_due__gt=0,
            currency__code="EGP",
        ).only("balance_due")
    )
    return {
        "partial_closed": partial_result["closed_count"],
        "non_upscale_closed": non_upscale_result["closed_count"],
        "dedup": dedup_result,
        "restore": restore_result,
        "open_bills_after": open_bills,
        "upscale_open_after": upscale_open,
        "upscale_open_total_egp": str(upscale_total),
    }
