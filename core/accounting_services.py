"""Accounting team: FX rates, sub-transactions, EGP totals, edit window."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Sum
from django.utils import timezone

from core import reception_services
from core.audit import write_audit
from core.models import (
    Currency,
    PaymentClearance,
    Reservation,
    Room,
    SubTransaction,
    TransactionRate,
    TransactionsLog,
    User,
)
from core.services import (
    TWO_PLACES,
    apply_transaction_date_filters,
    ensure_payment_clearances,
    serialize_payment_clearance_row,
)

MAX_AMOUNT_EGP = Decimal("10000000")
MAX_RATE_DECIMALS = 2
ACCOUNTING_EDIT_DAYS = 3
FOUR_PLACES = Decimal("0.0001")


def require_accounting_mutator(actor: User) -> None:
    if actor.effective_role not in ("accounting_team", "accounting_head", "admin"):
        raise PermissionError("Accounting Team or Accounting Head role required.")


def accounting_reference_time(txn: TransactionsLog) -> datetime | None:
    return reception_services.transaction_reference_time(txn)


def accounting_within_edit_window(txn: TransactionsLog) -> bool:
    ref = accounting_reference_time(txn)
    if ref is None:
        return False
    if timezone.is_naive(ref):
        ref = timezone.make_aware(ref, timezone.get_current_timezone())
    limit = ref + timedelta(days=ACCOUNTING_EDIT_DAYS)
    return timezone.now() <= limit


def _currency_from_gateway(txn: TransactionsLog) -> tuple[str, Decimal]:
    return reception_services.read_transaction_currency(txn)


def _accounting_rate_row(txn: TransactionsLog) -> TransactionRate | None:
    """OneToOne reverse raises DoesNotExist when no row — never use bare getattr."""
    try:
        return txn.accounting_rate
    except TransactionRate.DoesNotExist:
        return None


def effective_rate(txn: TransactionsLog) -> Decimal:
    stored = _accounting_rate_row(txn)
    if stored is not None:
        try:
            return Decimal(str(stored.rate)).quantize(
                Decimal("1." + "0" * MAX_RATE_DECIMALS),
                rounding=ROUND_HALF_UP,
            )
        except Exception:
            pass
    _code, gateway_rate = _currency_from_gateway(txn)
    return gateway_rate


def effective_currency_code(txn: TransactionsLog) -> str:
    code, _ = _currency_from_gateway(txn)
    return code


def amount_egp(txn: TransactionsLog) -> Decimal:
    amount = Decimal(str(txn.amount or "0"))
    code = effective_currency_code(txn)
    if code == "EGP":
        return amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return (amount * effective_rate(txn)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def validate_rate(rate: Decimal) -> Decimal:
    if rate <= 0:
        raise ValueError("Rate must be greater than 0.")
    exp = -rate.as_tuple().exponent
    if exp > MAX_RATE_DECIMALS:
        raise ValueError(f"Rate supports at most {MAX_RATE_DECIMALS} decimal places.")
    return rate


def upsert_transaction_rate(*, txn: TransactionsLog, rate: Decimal, actor: User, request=None) -> TransactionRate:
    require_accounting_mutator(actor)
    rate = validate_rate(Decimal(str(rate)))
    stored_before = _accounting_rate_row(txn)
    before = {
        "rate": str(stored_before.rate) if stored_before else "",
        "currency": effective_currency_code(txn),
    }
    row, _created = TransactionRate.objects.update_or_create(
        transaction_log=txn,
        defaults={"rate": rate, "updated_by": actor},
    )
    if txn.reservation_id:
        paid = compute_reservation_paid_egp(txn.reservation_id)
        Reservation.objects.filter(pk=txn.reservation_id).update(
            actually_paid=paid,
            updated_at=timezone.now(),
        )
    after = {"rate": str(row.rate), "amount_egp": str(amount_egp(txn))}
    write_audit(
        action="financial.mutation",
        request=request,
        user=actor,
        resource_type="transaction_rate",
        resource_id=str(txn.id),
        detail="accounting.rate_update",
        before_snapshot=json.dumps(before, default=str),
        after_snapshot=json.dumps(after, default=str),
    )
    return row


def parent_has_sub_transactions(parent_id: int) -> bool:
    return SubTransaction.objects.filter(parent_transaction_log_id=parent_id).exists()


def _sum_sub_amount_egp(parent_id: int, *, status: str | None = None) -> Decimal:
    qs = SubTransaction.objects.filter(parent_transaction_log_id=parent_id)
    if status:
        qs = qs.filter(status=status)
    total = qs.aggregate(total=Sum("amount_egp"))["total"]
    return Decimal(str(total or "0")).quantize(TWO_PLACES)


def unsettled_egp_for_parent(txn: TransactionsLog) -> Decimal:
    total = amount_egp(txn)
    allocated = _sum_sub_amount_egp(txn.id) if parent_has_sub_transactions(txn.id) else Decimal("0")
    remainder = (total - allocated).quantize(TWO_PLACES)
    return remainder if remainder > 0 else Decimal("0")


def per_night_pricing_egp(reservation: Reservation) -> dict[str, str]:
    """Room base + 10% service fee (same rule as reception booking pricing)."""
    base = base_price_per_night_egp(reservation)
    tax = (base * reception_services.BOOKING_TAX_RATE).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    total = (base + tax).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return {
        "base_price_per_night_egp": str(base),
        "service_fee_per_night_egp": str(tax),
        "total_per_night_egp": str(total),
        "tax_rate_percent": str(int(reception_services.BOOKING_TAX_RATE * 100)),
    }


def minimum_split_amount_per_night_egp(reservation: Reservation) -> Decimal:
    """Ledger minimum per night: website USD rate × USD catalog FX, else stay total ÷ nights."""
    room = getattr(reservation, "room", None)
    website_usd = _website_night_pricing_usd(room)
    website_total_usd = Decimal(website_usd["website_total_usd"])
    if website_total_usd > 0:
        usd_rate = _catalog_rate_to_egp("USD")
        return (website_total_usd * usd_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    _check_in, _check_out, nights = _reservation_stay_dates(reservation)
    if nights < 1:
        nights = 1
    total = Decimal(str(reservation.total_payment or "0"))
    if total > 0:
        return (total / Decimal(nights)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return Decimal("0")


def _team_clearance_still_open(txn: TransactionsLog) -> bool:
    statuses = list(txn.clearance_records.values_list("clearance_status", flat=True))
    if not statuses:
        return True
    return any(s in (PaymentClearance.PENDING_TEAM, PaymentClearance.REJECTED) for s in statuses)


def compute_reservation_paid_egp(reservation_id: int) -> Decimal:
    """Sum desk-visible completed payments using accounting FX rates (EGP)."""
    hidden = reception_services.hidden_transaction_ids()
    total = Decimal("0")
    qs = TransactionsLog.objects.filter(
        reservation_id=reservation_id,
        transaction_status__iexact="completed",
    )
    if hidden:
        qs = qs.exclude(id__in=hidden)
    for txn in qs.iterator():
        total += amount_egp(txn)
    return total.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _completion_label(txn: TransactionsLog) -> str:
    status = (txn.transaction_status or "").strip().lower()
    labels = {
        "completed": "Complete",
        "pending": "Pending",
        "failed": "Failed",
        "cancelled": "Cancelled",
    }
    return labels.get(status, status.capitalize() if status else "Unknown")


def reservation_balance_egp(reservation: Reservation) -> tuple[Decimal, Decimal, Decimal]:
    """Return (stay_total_egp, paid_egp, outstanding_egp)."""
    stay_total = Decimal(str(reservation.total_payment or "0")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    paid = compute_reservation_paid_egp(reservation.id)
    outstanding = (stay_total - paid).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if outstanding < 0:
        outstanding = Decimal("0")
    return stay_total, paid, outstanding


def _reservation_fully_paid(reservation: Reservation) -> bool:
    stay_total, paid, _outstanding = reservation_balance_egp(reservation)
    return paid >= stay_total - Decimal("0.01")


def _editable_until_iso(txn: TransactionsLog) -> str | None:
    ref = accounting_reference_time(txn)
    if ref is None:
        return None
    if timezone.is_naive(ref):
        ref = timezone.make_aware(ref, timezone.get_current_timezone())
    return (ref + timedelta(days=ACCOUNTING_EDIT_DAYS)).isoformat()


def _pending_parent_qs():
    pending_statuses = [PaymentClearance.PENDING_TEAM, PaymentClearance.REJECTED]
    return (
        TransactionsLog.objects.filter(
            Q(clearance_records__clearance_status__in=pending_statuses) | Q(clearance_records__isnull=True)
        )
        .exclude(transaction_status="deleted")
        .distinct()
    )


def serialize_sub_transaction(st: SubTransaction) -> dict[str, Any]:
    return {
        "id": st.id,
        "parent_transaction_log_id": st.parent_transaction_log_id,
        "amount_egp": str(st.amount_egp),
        "split_date": st.split_date.isoformat(),
        "status": st.status,
        "created_by_id": st.created_by_id,
        "created_at": st.created_at.isoformat(),
        "can_edit": False,
    }


def list_sub_transactions(parent: TransactionsLog) -> list[dict[str, Any]]:
    return get_sub_transactions_payload(parent.id)["sub_transactions"]


def enrich_sub_transaction_row(
    st: SubTransaction,
    parent: TransactionsLog,
    parent_row: dict[str, Any],
) -> dict[str, Any]:
    item = serialize_sub_transaction(st)
    parent_editable = accounting_within_edit_window(parent)
    item["can_edit"] = parent_editable
    item["can_delete"] = parent_editable
    item["editable_until"] = parent_row.get("editable_until")
    item["processed_at"] = parent_row.get("processed_at")
    item["stay_date"] = st.split_date.isoformat()
    item["service_date"] = st.created_at.isoformat()
    item["room_name"] = parent_row.get("room_name") or ""
    item["reservation_id"] = parent_row.get("reservation_id")
    item["reservation_id_display"] = parent_row.get("reservation_id_display") or str(parent_row.get("reservation_id") or "")
    item["check_in"] = parent_row.get("check_in") or ""
    item["check_out"] = parent_row.get("check_out") or ""
    item["payment_method"] = parent_row.get("payment_method") or parent_row.get("transaction_type") or ""
    item["currency_code"] = parent_row.get("currency_code") or "EGP"
    item["currency_rate"] = parent_row.get("currency_rate") or "1"
    item["parent_amount"] = parent_row.get("amount")
    item["parent_amount_egp"] = parent_row.get("amount_egp") or parent_row.get("converted_amount_egp")
    item["completion_status"] = parent_row.get("completion_status")
    item["paid_status"] = parent_row.get("paid_status")
    clearance = parent_row.get("clearance") if isinstance(parent_row.get("clearance"), dict) else {}
    item["parent_clearance_status"] = clearance.get("clearance_status") or "pending_team"
    if st.status == SubTransaction.STATUS_CLEARED:
        item["status_label"] = "Cleared"
        item["status_hint"] = "This night is included in cleared totals."
    else:
        item["status_label"] = "Pending clearance"
        item["status_hint"] = "Approve the parent payment (Approve column) to clear this night."
    return item


def get_sub_transactions_for_reservation(
    reservation_id: int,
    *,
    highlight_parent_id: int | None = None,
) -> dict[str, Any]:
    """All sub-lines for every completed payment on a reservation."""
    from core import reception_services

    hidden = reception_services.hidden_transaction_ids()
    parents = list(
        TransactionsLog.objects.filter(
            reservation_id=reservation_id,
            transaction_status__iexact="completed",
        )
        .exclude(id__in=hidden)
        .select_related("reservation", "reservation__room", "transaction_type", "accounting_rate")
        .order_by("processed_at", "id")
    )
    if not parents:
        raise TransactionsLog.DoesNotExist()

    clearance_map = ensure_payment_clearances(parents)
    parent_rows: dict[int, dict[str, Any]] = {}
    parent_by_id: dict[int, TransactionsLog] = {}
    for txn in parents:
        clearance = clearance_map.get(txn.id)
        row = serialize_clearance_for_team(txn, clearance) if clearance else enrich_clearance_row({}, txn)
        parent_rows[txn.id] = row
        parent_by_id[txn.id] = txn
        clearance_status = ""
        if isinstance(row.get("clearance"), dict):
            clearance_status = str(row["clearance"].get("clearance_status") or "")
        if clearance_status in (PaymentClearance.APPROVED_TEAM, PaymentClearance.APPROVED_HEAD):
            if SubTransaction.objects.filter(
                parent_transaction_log_id=txn.id,
                status=SubTransaction.STATUS_PENDING,
            ).exists():
                sync_subtransaction_clearance_status(transaction_log_id=txn.id, team_approved=True)

    parent_ids = [p.id for p in parents]
    subs = SubTransaction.objects.filter(parent_transaction_log_id__in=parent_ids).order_by(
        "split_date", "parent_transaction_log_id", "id"
    )
    enriched_subs: list[dict[str, Any]] = []
    for st in subs:
        parent = parent_by_id[st.parent_transaction_log_id]
        parent_row = parent_rows[st.parent_transaction_log_id]
        enriched_subs.append(enrich_sub_transaction_row(st, parent, parent_row))

    highlight_id = highlight_parent_id if highlight_parent_id in parent_by_id else parent_ids[0]
    return {
        "reservation_id": reservation_id,
        "highlight_parent_id": highlight_id,
        "parent_id": highlight_id,
        "parent": parent_rows.get(highlight_id),
        "parents": [parent_rows[pid] for pid in parent_ids],
        "sub_transactions": enriched_subs,
    }


def get_sub_transactions_payload(parent_id: int) -> dict[str, Any]:
    parent = TransactionsLog.objects.select_related(
        "reservation",
        "reservation__room",
        "transaction_type",
        "accounting_rate",
    ).get(pk=parent_id)
    if parent.reservation_id is None:
        clearance_map = ensure_payment_clearances([parent])
        clearance = clearance_map.get(parent.id)
        parent_row: dict[str, Any] = (
            serialize_clearance_for_team(parent, clearance) if clearance else enrich_clearance_row({}, parent)
        )
        subs = SubTransaction.objects.filter(parent_transaction_log=parent).order_by("split_date", "id")
        return {
            "reservation_id": None,
            "highlight_parent_id": parent.id,
            "parent_id": parent.id,
            "parent": parent_row,
            "parents": [parent_row],
            "sub_transactions": [enrich_sub_transaction_row(st, parent, parent_row) for st in subs],
        }
    return get_sub_transactions_for_reservation(parent.reservation_id, highlight_parent_id=parent.id)


def update_sub_transaction(
    *,
    sub_id: int,
    actor: User,
    split_date: date | None = None,
    amount_egp: Decimal | None = None,
    request=None,
) -> SubTransaction:
    require_accounting_mutator(actor)
    st = SubTransaction.objects.select_related("parent_transaction_log", "parent_transaction_log__reservation").get(
        pk=sub_id
    )
    parent = st.parent_transaction_log
    if not accounting_within_edit_window(parent):
        raise PermissionError("Edit/Delete expired. Contact Admin.")
    reservation = parent.reservation
    if reservation is None:
        raise ValueError("Parent transaction has no reservation.")
    before = serialize_sub_transaction(st)
    if split_date is not None:
        _validate_split_date(reservation, split_date)
        st.split_date = split_date
    if amount_egp is not None:
        amt = Decimal(str(amount_egp)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        if amt <= 0:
            raise ValueError("Amount must be greater than zero.")
        st.amount_egp = amt
    parent_cap = amount_egp(parent)
    running = Decimal("0")
    for row in SubTransaction.objects.filter(parent_transaction_log=parent):
        if row.id == st.id:
            running += Decimal(str(st.amount_egp or "0"))
        else:
            running += Decimal(str(row.amount_egp or "0"))
    if running > parent_cap + Decimal("0.01"):
        raise ValueError("Sum of sub-transaction amounts cannot exceed parent converted total.")
    st.save()
    after = serialize_sub_transaction(st)
    write_audit(
        action="financial.mutation",
        request=request,
        user=actor,
        resource_type="sub_transaction",
        resource_id=str(st.id),
        detail="accounting.sub_transaction.update",
        before_snapshot=json.dumps(before, default=str),
        after_snapshot=json.dumps(after, default=str),
    )
    return st


def delete_sub_transaction(*, sub_id: int, actor: User, request=None) -> None:
    require_accounting_mutator(actor)
    st = SubTransaction.objects.select_related("parent_transaction_log").get(pk=sub_id)
    parent = st.parent_transaction_log
    if not accounting_within_edit_window(parent):
        raise PermissionError("Edit/Delete expired. Contact Admin.")
    before = serialize_sub_transaction(st)
    st.delete()
    if not parent_has_sub_transactions(parent.id):
        meta = dict(parent.gateway_response) if isinstance(parent.gateway_response, dict) else {}
        meta.pop("accounting_split", None)
        parent.gateway_response = meta
        parent.save(update_fields=["gateway_response", "updated_at"])
    write_audit(
        action="financial.mutation",
        request=request,
        user=actor,
        resource_type="sub_transaction",
        resource_id=str(sub_id),
        detail="accounting.sub_transaction.delete",
        before_snapshot=json.dumps(before, default=str),
        after_snapshot="",
    )


def reservation_requires_split(reservation: Reservation) -> bool:
    _, _, nights = _reservation_stay_dates(reservation)
    return nights > 1


def base_price_per_night_egp(reservation: Reservation) -> Decimal:
    """Room list rate per night, or stay total ÷ nights when room rate is missing."""
    room = getattr(reservation, "room", None)
    _, _, nights = _reservation_stay_dates(reservation)
    if nights < 1:
        nights = 1
    if room is not None:
        try:
            rate = Decimal(str(room.websites_price_per_night or "0"))
            if rate > 0:
                return rate.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        except Exception:
            pass
    total = Decimal(str(reservation.total_payment or "0"))
    if total > 0:
        return (total / Decimal(nights)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return Decimal("0")


def validate_team_approve_clearance(txn: TransactionsLog) -> None:
    """Team may approve before or after split; pending/cleared cards use sub-lines once they exist."""
    return


def _reservation_stay_dates(reservation: Reservation) -> tuple[date, date, int]:
    check_in = reservation.check_in
    check_out = reservation.check_out
    if check_out <= check_in:
        nights = 1
    else:
        nights = (check_out - check_in).days
        if nights < 1:
            nights = 1
    return check_in, check_out, nights


def _validate_split_date(reservation: Reservation, split_date: date) -> None:
    if split_date < reservation.check_in or split_date >= reservation.check_out:
        raise ValueError("Split date must fall within the reservation stay (check-in ≤ date < check-out).")


def _stay_night_dates(reservation: Reservation) -> list[date]:
    check_in, _check_out, nights = _reservation_stay_dates(reservation)
    return [check_in + timedelta(days=i) for i in range(nights)]


def _taken_split_dates(parent_id: int) -> set[date]:
    return set(SubTransaction.objects.filter(parent_transaction_log_id=parent_id).values_list("split_date", flat=True))


def _stay_night_index(stay_start: date, night_date: date) -> int:
    return (night_date - stay_start).days + 1


def _split_open_slots(parent_id: int, reservation: Reservation) -> tuple[int, list[date], list[date]]:
    """
    Return (lines still to add, dates for auto-split, calendar dates available for manual pick).
    Lines still to add = stay nights − existing sub count (not unique dates only).
    """
    _check_in, _check_out, nights = _reservation_stay_dates(reservation)
    stay_dates = _stay_night_dates(reservation)
    existing_count = SubTransaction.objects.filter(parent_transaction_log_id=parent_id).count()
    taken = _taken_split_dates(parent_id)
    pickable_dates = [d for d in stay_dates if d not in taken]
    slots_remaining = max(0, nights - existing_count)
    auto_dates = pickable_dates[:slots_remaining]
    return slots_remaining, auto_dates, pickable_dates


def _reservation_allows_auto_split(reservation: Reservation) -> bool:
    _stay_total, _paid, outstanding = reservation_balance_egp(reservation)
    return outstanding <= Decimal("0.01")


def _catalog_rate_to_egp(code: str) -> Decimal:
    code_norm = (code or "EGP").upper().strip()[:10]
    if code_norm == "EGP":
        return Decimal("1")
    row = Currency.objects.filter(code__iexact=code_norm, is_active=True).first()
    if row is None:
        return Decimal("1")
    try:
        rate = Decimal(str(row.conversion_rate_to_egp))
    except Exception:
        return Decimal("1")
    return rate if rate > 0 else Decimal("1")


def _website_night_pricing_usd(room: Room | None) -> dict[str, str]:
    """Per-night website list price in USD (same basis as reception booking UI)."""
    base = Decimal("0")
    if room is not None:
        try:
            base = Decimal(str(room.websites_price_per_night or "0")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        except Exception:
            base = Decimal("0")
    tax = (base * reception_services.BOOKING_TAX_RATE).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    total = (base + tax).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return {
        "website_base_usd": str(base),
        "website_tax_usd": str(tax),
        "website_total_usd": str(total),
        "service_fee_percent": str(int(reception_services.BOOKING_TAX_RATE * 100)),
    }


def _website_per_night_in_currency(website_total_usd: Decimal, currency_code: str) -> Decimal:
    """Convert website per-night total (USD) into payment/display currency via catalog EGP bridge."""
    code = (currency_code or "EGP").upper().strip()[:10]
    if website_total_usd <= 0:
        return Decimal("0")
    if code in ("USD", "US$"):
        return website_total_usd.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    usd_rate = _catalog_rate_to_egp("USD")
    egp_total = (website_total_usd * usd_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if code == "EGP":
        return egp_total
    pay_rate = _catalog_rate_to_egp(code)
    if pay_rate <= 0:
        return Decimal("0")
    return (egp_total / pay_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _egp_to_payment_currency(egp_amount: Decimal, currency_code: str) -> Decimal:
    code = (currency_code or "EGP").upper().strip()[:10]
    if code == "EGP":
        return egp_amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    pay_rate = _catalog_rate_to_egp(code)
    if pay_rate <= 0:
        return Decimal("0")
    return (egp_amount / pay_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def get_split_context(parent_id: int) -> dict[str, Any]:
    """Read-only context for the split modal (existing lines + remaining amount)."""
    parent = TransactionsLog.objects.select_related("reservation", "reservation__room").get(pk=parent_id)
    reservation = parent.reservation
    if reservation is None:
        raise ValueError("Reservation not found for this payment.")

    total_egp = amount_egp(parent)
    allocated_egp = _sum_sub_amount_egp(parent.id)
    unsettled = unsettled_egp_for_parent(parent)
    check_in, check_out, nights = _reservation_stay_dates(reservation)
    taken = _taken_split_dates(parent.id)
    existing_count = SubTransaction.objects.filter(parent_transaction_log_id=parent.id).count()
    slots_remaining, auto_dates, pickable_dates = _split_open_slots(parent.id, reservation)
    _stay_total, _paid, outstanding = reservation_balance_egp(reservation)
    paid_status = "fully_paid" if outstanding <= Decimal("0.01") else "partial_paid"
    fully_paid = paid_status == "fully_paid"
    auto_full_stay = fully_paid and existing_count == 0

    if auto_full_stay:
        auto_dates = _stay_night_dates(reservation)
        auto_split_count = nights
        auto_split_total = total_egp
    else:
        auto_split_count = len(auto_dates)
        auto_split_total = unsettled

    auto_per_night = Decimal("0")
    if auto_split_count > 0:
        auto_per_night = (auto_split_total / Decimal(auto_split_count)).quantize(
            TWO_PLACES, rounding=ROUND_HALF_UP
        )

    allow_auto_split = fully_paid and auto_split_count > 0

    existing: list[dict[str, Any]] = []
    cleared_total = Decimal("0")
    pending_total = Decimal("0")
    for st in SubTransaction.objects.filter(parent_transaction_log_id=parent.id).order_by("split_date", "id"):
        amt = Decimal(str(st.amount_egp or "0")).quantize(TWO_PLACES)
        night_num = _stay_night_index(check_in, st.split_date)
        existing.append(
            {
                "id": st.id,
                "split_date": st.split_date.isoformat(),
                "night_label": f"Night {night_num} of {nights}",
                "amount_egp": str(amt),
                "status": st.status,
            }
        )
        if st.status == SubTransaction.STATUS_CLEARED:
            cleared_total += amt
        else:
            pending_total += amt

    pricing = per_night_pricing_egp(reservation)
    room = getattr(reservation, "room", None)
    room_name = ""
    if room:
        room_name = reception_services.format_room_label(
            room_number=room.room_number,
            room_name=room.room_name or "",
            room_id=room.id,
        )
    website_usd = _website_night_pricing_usd(room)
    usd_catalog_rate = _catalog_rate_to_egp("USD")
    website_total_usd = Decimal(website_usd["website_total_usd"])
    website_total_egp_per_night = (website_total_usd * usd_catalog_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    pay_code, pay_rate = reception_services.read_transaction_currency(parent)
    pay_amount = Decimal(str(parent.amount or "0")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    catalog_rate = _catalog_rate_to_egp(pay_code)
    min_per_night_egp = minimum_split_amount_per_night_egp(reservation)
    if website_total_usd > 0:
        min_per_night_payment = _website_per_night_in_currency(website_total_usd, pay_code)
    else:
        min_per_night_payment = _egp_to_payment_currency(min_per_night_egp, pay_code)
    return {
        "parent_id": parent.id,
        "payment_total_egp": str(total_egp),
        "allocated_egp": str(allocated_egp),
        "unsettled_egp": str(unsettled),
        "cleared_sub_total_egp": str(cleared_total.quantize(TWO_PLACES)),
        "pending_sub_total_egp": str(pending_total.quantize(TWO_PLACES)),
        "existing_sub_count": len(existing),
        "existing_sub_transactions": existing,
        "nights_total": nights,
        "nights_created": len(existing),
        "nights_remaining": slots_remaining,
        "pickable_dates": [d.isoformat() for d in pickable_dates],
        "auto_split_dates": [d.isoformat() for d in auto_dates],
        "auto_full_stay": auto_full_stay,
        "auto_split_count": auto_split_count,
        "auto_split_total_egp": str(auto_split_total.quantize(TWO_PLACES)),
        "auto_amount_per_night_egp": str(auto_per_night),
        "available_nights": [d.isoformat() for d in pickable_dates],
        "stay_nights": nights,
        "check_in": check_in.isoformat(),
        "check_out": check_out.isoformat(),
        "paid_status": paid_status,
        "allow_auto_split": allow_auto_split,
        "duplicate_night_warning": existing_count > len(taken),
        "room_name": room_name,
        "room_website_rate_usd": website_usd["website_base_usd"],
        "website_base_usd": website_usd["website_base_usd"],
        "website_tax_usd": website_usd["website_tax_usd"],
        "website_total_usd": website_usd["website_total_usd"],
        "service_fee_percent": website_usd["service_fee_percent"],
        "usd_catalog_rate_to_egp": str(usd_catalog_rate.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "website_total_egp_per_night": str(website_total_egp_per_night),
        "payment_currency_code": pay_code,
        "payment_amount": str(pay_amount),
        "payment_rate_to_egp": str(pay_rate.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "payment_amount_egp": str(total_egp),
        "catalog_rate_to_egp": str(catalog_rate.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "min_per_night_egp": str(min_per_night_egp),
        "min_per_night_payment_currency": str(min_per_night_payment),
        "display_pricing_currency": pay_code,
        **pricing,
    }


def _mark_parent_split(parent: TransactionsLog) -> None:
    """Record split in gateway JSON only — legacy transactions_log_status_check rejects status 'split'."""
    meta = dict(parent.gateway_response) if isinstance(parent.gateway_response, dict) else {}
    meta["accounting_split"] = True
    parent.gateway_response = meta
    parent.updated_at = timezone.now()
    parent.save(update_fields=["gateway_response", "updated_at"])


def split_transaction(
    *,
    parent: TransactionsLog,
    actor: User,
    mode: str,
    manual_splits: list[dict[str, Any]] | None = None,
    replace_existing: bool = False,
    request=None,
) -> tuple[list[SubTransaction], Decimal]:
    require_accounting_mutator(actor)
    if parent.transaction_status == "deleted":
        raise ValueError("Deleted payments cannot be split.")

    reservation = Reservation.objects.select_related("room").get(pk=parent.reservation_id)
    total_egp = amount_egp(parent)
    if total_egp <= 0:
        raise ValueError("Transaction amount must be greater than zero.")
    if total_egp > MAX_AMOUNT_EGP:
        raise ValueError("Amount exceeds maximum allowed (10M EGP).")

    check_in, check_out, nights = _reservation_stay_dates(reservation)
    if nights <= 1:
        raise ValueError("Single-night stays cannot be split. Approve the full payment on the parent row.")
    before = list_sub_transactions(parent)

    with transaction.atomic():
        if replace_existing and parent_has_sub_transactions(parent.id):
            SubTransaction.objects.filter(parent_transaction_log=parent).delete()

        allocated_before = _sum_sub_amount_egp(parent.id)
        remaining = (total_egp - allocated_before).quantize(TWO_PLACES)
        if remaining <= Decimal("0"):
            raise ValueError("No unsettled amount remains on this payment.")

        created: list[SubTransaction] = []

        if mode == "auto":
            if not _reservation_allows_auto_split(reservation):
                raise ValueError(
                    "Auto split is disabled for partially paid reservations. Add night lines manually."
                )
            existing_count = SubTransaction.objects.filter(parent_transaction_log_id=parent.id).count()
            if existing_count == 0:
                open_dates = _stay_night_dates(reservation)
                split_total = total_egp
            else:
                _slots, open_dates, _pickable = _split_open_slots(parent.id, reservation)
                split_total = remaining
            if not open_dates:
                raise ValueError(
                    "No more night lines can be added (stay fully split or no open dates). "
                    "Use Subs to review existing lines."
                )
            per_night = (split_total / Decimal(len(open_dates))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            remainder = split_total - (per_night * len(open_dates))
            for night_index, night_date in enumerate(open_dates):
                night_amount = per_night
                if night_index == len(open_dates) - 1:
                    night_amount = (per_night + remainder).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                created.append(
                    SubTransaction.objects.create(
                        parent_transaction_log=parent,
                        amount_egp=night_amount,
                        split_date=night_date,
                        status=SubTransaction.STATUS_PENDING,
                        created_by=actor,
                    )
                )
        elif mode == "manual":
            if not manual_splits:
                raise ValueError("Manual split requires at least one date and amount.")
            running_new = Decimal("0")
            parsed: list[tuple[date, Decimal]] = []
            for row in manual_splits:
                split_date = date.fromisoformat(str(row["date"])[:10])
                _validate_split_date(reservation, split_date)
                if SubTransaction.objects.filter(
                    parent_transaction_log=parent,
                    split_date=split_date,
                ).exists():
                    raise ValueError(
                        f"Night {split_date.isoformat()} already has a sub-transaction. "
                        "Choose another date or manage existing lines in the Subs panel."
                    )
                amt = Decimal(str(row["amount"])).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                if amt <= 0:
                    raise ValueError("Each split amount must be greater than zero.")
                running_new += amt
                parsed.append((split_date, amt))
            if running_new > remaining + Decimal("0.01"):
                raise ValueError(
                    f"New split total ({running_new} EGP) exceeds remaining unsettled amount ({remaining} EGP)."
                )
            for split_date, amt in parsed:
                created.append(
                    SubTransaction.objects.create(
                        parent_transaction_log=parent,
                        amount_egp=amt,
                        split_date=split_date,
                        status=SubTransaction.STATUS_PENDING,
                        created_by=actor,
                    )
                )
        else:
            raise ValueError("mode must be 'auto' or 'manual'.")

        if parent_has_sub_transactions(parent.id):
            _mark_parent_split(parent)

        clearance = (
            PaymentClearance.objects.filter(transaction_log_id=parent.id)
            .order_by("-updated_at")
            .first()
        )
        if clearance and clearance.clearance_status in (
            PaymentClearance.APPROVED_TEAM,
            PaymentClearance.APPROVED_HEAD,
        ):
            sync_subtransaction_clearance_status(transaction_log_id=parent.id, team_approved=True)

    unsettled = unsettled_egp_for_parent(parent)
    after = [serialize_sub_transaction(s) for s in created]
    write_audit(
        action="financial.mutation",
        request=request,
        user=actor,
        resource_type="transaction_split",
        resource_id=str(parent.id),
        detail=f"accounting.split.{mode}",
        before_snapshot=json.dumps(before, default=str),
        after_snapshot=json.dumps(after, default=str),
    )
    return created, unsettled


def enrich_clearance_row(row: dict[str, Any], txn: TransactionsLog) -> dict[str, Any]:
    reservation = getattr(txn, "reservation", None)
    room = getattr(reservation, "room", None) if reservation else None
    room_name = ""
    check_in = ""
    check_out = ""
    reservation_total = ""
    nights = 0
    ota_reservation_id = ""
    if reservation:
        check_in = reservation.check_in.isoformat()
        check_out = reservation.check_out.isoformat()
        reservation_total = str(reservation.total_payment)
        _, _, nights = _reservation_stay_dates(reservation)
        ota_reservation_id = (reservation.ota_reservation_id or "").strip()
    if room:
        from core.reception_services import format_room_label

        room_name = format_room_label(
            room_number=room.room_number,
            room_name=room.room_name or "",
            room_id=room.id,
        )
    egp = amount_egp(txn)
    code = effective_currency_code(txn)
    rate = effective_rate(txn)
    has_subs = parent_has_sub_transactions(txn.id)
    editable = accounting_within_edit_window(txn)
    row = dict(row)
    row["room_name"] = room_name
    row["check_in"] = check_in
    row["check_out"] = check_out
    row["amount_egp"] = str(egp)
    row["converted_amount_egp"] = str(egp)
    row["currency_code"] = code
    row["currency_rate"] = str(rate)
    row["has_sub_transactions"] = has_subs
    row["sub_transaction_count"] = SubTransaction.objects.filter(parent_transaction_log_id=txn.id).count()
    row["can_edit"] = editable
    row["can_delete"] = editable
    row["requires_split"] = nights > 1
    if reservation:
        row.update(per_night_pricing_egp(reservation))
    else:
        row["base_price_per_night_egp"] = "0"
        row["service_fee_per_night_egp"] = "0"
        row["total_per_night_egp"] = "0"
        row["tax_rate_percent"] = "10"
    needs_split = nights > 1 and not has_subs
    row["needs_split_attention"] = needs_split
    row["pending_workflow_egp"] = str(_pending_egp_for_transaction(txn))
    row["can_split"] = nights > 1
    row["completion_status"] = "complete" if (txn.transaction_status or "").lower() == "completed" else "incomplete"
    row["completion_label"] = _completion_label(txn)
    if reservation:
        stay_total, paid_egp, outstanding = reservation_balance_egp(reservation)
        row["paid_status"] = "fully_paid" if outstanding <= Decimal("0.01") else "partial_paid"
        row["reservation_paid_egp"] = str(paid_egp)
        row["reservation_outstanding_egp"] = str(outstanding)
        row["reservation_total"] = str(stay_total)
    else:
        row["paid_status"] = "partial_paid"
    row["edit_window_expired"] = not editable
    row["reservation_total"] = reservation_total
    row["nights"] = nights
    row["unsettled_egp"] = str(unsettled_egp_for_parent(txn))
    row["reservation_id_display"] = ota_reservation_id or str(txn.reservation_id)
    row["editable_until"] = _editable_until_iso(txn)
    return row


def serialize_clearance_for_team(txn: TransactionsLog, clearance: PaymentClearance) -> dict[str, Any]:
    return enrich_clearance_row(serialize_payment_clearance_row(txn, clearance), txn)


def _egp_for_clearance_txn(txn: TransactionsLog) -> Decimal:
    """Cleared totals: multi-night parents never count — only cleared sub-lines."""
    if parent_has_sub_transactions(txn.id):
        return Decimal("0")
    try:
        reservation = Reservation.objects.get(pk=txn.reservation_id)
        if reservation_requires_split(reservation):
            return Decimal("0")
    except Reservation.DoesNotExist:
        pass
    return amount_egp(txn)


def _egp_for_subtxn(st: SubTransaction, *, cleared_only: bool) -> Decimal:
    if cleared_only and st.status != SubTransaction.STATUS_CLEARED:
        return Decimal("0")
    return Decimal(str(st.amount_egp or "0")).quantize(TWO_PLACES)


def _date_range_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start, datetime.min.time()), tz)
    # Avoid datetime.max.time() edge cases on some DB drivers; end of day is sufficient.
    end_dt = timezone.make_aware(datetime.combine(end, datetime(2000, 1, 1, 23, 59, 59).time()), tz)
    return start_dt, end_dt


def _sum_cleared_egp_in_period(start: date, end: date) -> Decimal:
    start_dt, end_dt = _date_range_bounds(start, end)
    parent_qs = (
        TransactionsLog.objects.filter(
            processed_at__range=(start_dt, end_dt),
            clearance_records__clearance_status__in=[
                PaymentClearance.APPROVED_TEAM,
                PaymentClearance.APPROVED_HEAD,
            ],
        )
        .exclude(Exists(SubTransaction.objects.filter(parent_transaction_log_id=OuterRef("pk"))))
        .distinct()
    )
    parent_total = Decimal("0")
    for txn in parent_qs.select_related("transaction_type")[:5000]:
        try:
            parent_total += _egp_for_clearance_txn(txn)
        except Exception:
            continue

    sub_qs = (
        SubTransaction.objects.filter(
            split_date__gte=start,
            split_date__lte=end,
            status=SubTransaction.STATUS_CLEARED,
            parent_transaction_log__clearance_records__clearance_status__in=[
                PaymentClearance.APPROVED_TEAM,
                PaymentClearance.APPROVED_HEAD,
            ],
        )
        .distinct()
    )
    sub_total = Decimal("0")
    for st in sub_qs[:10000]:
        try:
            sub_total += _egp_for_subtxn(st, cleared_only=True)
        except Exception:
            continue
    return (parent_total + sub_total).quantize(TWO_PLACES)


def _pending_egp_for_transaction(txn: TransactionsLog) -> Decimal:
    """
    Pending card EGP (date-filtered elsewhere).
    - Multi-night, no split yet: full payment (even if team-approved — split still required).
    - Multi-night with subs: pending sub-lines + unsettled remainder only (never parent lump).
    - Single-night: amount only while team clearance is still open.
    """
    try:
        reservation = Reservation.objects.select_related("room").get(pk=txn.reservation_id)
    except Reservation.DoesNotExist:
        return amount_egp(txn) if _team_clearance_still_open(txn) else Decimal("0")

    if reservation_requires_split(reservation):
        if not parent_has_sub_transactions(txn.id):
            return amount_egp(txn)
        pending_subs = _sum_sub_amount_egp(txn.id, status=SubTransaction.STATUS_PENDING)
        unsettled = unsettled_egp_for_parent(txn)
        return (pending_subs + unsettled).quantize(TWO_PLACES)

    if not _team_clearance_still_open(txn):
        return Decimal("0")
    return amount_egp(txn)


def compute_pending_totals(
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[Decimal, str]:
    """Return pending EGP for uncleared payments whose processed_at falls in the date range."""
    today = timezone.localdate()
    range_start = start_date or today
    range_end = end_date or range_start
    if range_end < range_start:
        range_end = range_start

    start_dt, end_dt = _date_range_bounds(range_start, range_end)
    egp_total = Decimal("0")

    qs = (
        TransactionsLog.objects.filter(processed_at__isnull=False, processed_at__range=(start_dt, end_dt))
        .exclude(transaction_status="deleted")
        .select_related("transaction_type", "reservation", "reservation__room")
        .distinct()
    )
    for txn in qs[:5000]:
        try:
            chunk = _pending_egp_for_transaction(txn)
            if chunk > Decimal("0"):
                egp_total += chunk
        except Exception:
            continue

    egp_total = egp_total.quantize(TWO_PLACES)
    display = f"{egp_total} EGP" if egp_total > 0 else "0 EGP"
    return egp_total, display


def pending_breakdown_display(*, start_date: date | None = None, end_date: date | None = None) -> str:
    _, display = compute_pending_totals(start_date=start_date, end_date=end_date)
    return display


def payment_totals_enriched(
    *,
    range_type: str,
    start_date: date | None = None,
    end_date: date | None = None,
    clearance_status: str | None = None,
) -> dict[str, Any]:
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    year_start = today.replace(month=1, day=1)
    custom_start = start_date or today
    custom_end = end_date or custom_start

    pending_egp, pending_display = compute_pending_totals(start_date=custom_start, end_date=custom_end)

    payload = {
        "totals": {
            "daily_total": str(_sum_cleared_egp_in_period(today, today)),
            "weekly_total": str(_sum_cleared_egp_in_period(week_start, today)),
            "monthly_total": str(_sum_cleared_egp_in_period(month_start, today)),
            "yearly_total": str(_sum_cleared_egp_in_period(year_start, today)),
            "custom_total": str(_sum_cleared_egp_in_period(custom_start, custom_end)),
            "pending_amount": str(pending_egp),
            "pending_display": pending_display,
            "cleared_amount": str(_sum_cleared_egp_in_period(custom_start, custom_end)),
            "range_type": range_type,
            "start_date": custom_start.isoformat(),
            "end_date": custom_end.isoformat(),
        },
        "breakdown": [],
    }
    return payload


def sync_subtransaction_clearance_status(*, transaction_log_id: int, team_approved: bool) -> None:
    status = SubTransaction.STATUS_CLEARED if team_approved else SubTransaction.STATUS_PENDING
    SubTransaction.objects.filter(parent_transaction_log_id=transaction_log_id).update(status=status)


def custom_room_total(*, room_id: int | None, date_from: date, date_to: date) -> dict[str, Any]:
    if date_to < date_from:
        raise ValueError("End date must be on or after start date.")
    min_allowed = timezone.localdate() - timedelta(days=365 * 2)
    if date_from < min_allowed or date_to < min_allowed:
        raise ValueError("Date range is limited to the past 2 years.")

    start_dt, end_dt = _date_range_bounds(date_from, date_to)
    qs = TransactionsLog.objects.filter(
        processed_at__range=(start_dt, end_dt),
        clearance_records__clearance_status__in=[PaymentClearance.APPROVED_TEAM, PaymentClearance.APPROVED_HEAD],
    ).select_related("reservation", "reservation__room", "accounting_rate")
    if room_id is not None:
        qs = qs.filter(reservation__room_id=room_id)

    total = Decimal("0")
    count = 0
    for txn in qs[:5000]:
        if parent_has_sub_transactions(txn.id):
            subs = SubTransaction.objects.filter(
                parent_transaction_log_id=txn.id,
                split_date__gte=date_from,
                split_date__lte=date_to,
                status=SubTransaction.STATUS_CLEARED,
            )
            for st in subs:
                total += _egp_for_subtxn(st, cleared_only=False)
                count += 1
        else:
            chunk = _egp_for_clearance_txn(txn)
            if chunk > 0:
                total += chunk
                count += 1

    room_label = "All rooms"
    if room_id is not None:
        room = Room.objects.filter(pk=room_id).first()
        if room:
            from core.reception_services import format_room_label

            room_label = format_room_label(room_number=room.room_number, room_name=room.room_name or "", room_id=room.id)

    return {
        "room_id": room_id,
        "room_label": room_label,
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "transaction_count": count,
        "total_egp": str(total.quantize(TWO_PLACES)),
    }
