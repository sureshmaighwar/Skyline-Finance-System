"""Business logic: transactions, splits, PDF, report preferences."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch, Q, QuerySet, Sum
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core import reception_services
from core.models import (
    Currency,
    DetailedTransactionLog,
    PaymentClearance,
    ReceptionistTransactionMeta,
    Reservation,
    TransactionType,
    TransactionsLog,
    User,
)

TWO_PLACES = Decimal("0.01")
FOUR_PLACES = Decimal("0.0001")


def _prefs_path(user_id: int) -> Path:
    base: Path = getattr(settings, "REPORT_COLUMN_PREFS_DIR", settings.BASE_DIR / "var" / "report_column_prefs")
    base.mkdir(parents=True, exist_ok=True)
    return base / f"user_{user_id}.json"


def get_report_columns(user: User) -> list[str]:
    path = _prefs_path(user.id)
    if not path.exists():
        return default_report_columns()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cols = data.get("columns")
        if isinstance(cols, list) and all(isinstance(c, str) for c in cols):
            return cols
    except (OSError, json.JSONDecodeError):
        pass
    return default_report_columns()


def set_report_columns(user: User, columns: list[str]) -> None:
    path = _prefs_path(user.id)
    path.write_text(json.dumps({"columns": columns}, indent=2), encoding="utf-8")


def default_report_columns() -> list[str]:
    return [
        "id",
        "processed_at",
        "reservation_id",
        "transaction_type",
        "payment_method",
        "amount",
        "transaction_status",
        "payment_reference",
        "notes",
    ]


def ensure_egp_row() -> Currency:
    obj, _ = Currency.objects.get_or_create(
        code="EGP",
        defaults={
            "name": "Egyptian Pound",
            "arabic_name": "جنيه مصري",
            "conversion_rate_to_egp": Decimal("1.0000"),
            "is_fixed": True,
            "is_active": True,
        },
    )
    return obj


def get_or_create_transaction_type(label: str) -> TransactionType:
    raw = (label or "").strip()
    if not raw:
        raw = "Payment"
    existing = TransactionType.objects.filter(type__iexact=raw).first()
    if existing:
        return existing
    key = raw.lower()
    display_map = {
        "cash": "Payment",
        "instapay": "Payment",
        "others": "Payment",
        "other": "Payment",
        "payment": "Payment",
        "refund": "Refund",
        "adjustment": "Adjustment",
        "deposit": "Deposit",
        "cancellation fee": "Cancellation Fee",
        "service fee": "Service Fee",
    }
    candidate = display_map.get(key, "Adjustment")
    existing2 = TransactionType.objects.filter(type__iexact=candidate).first()
    if existing2:
        return existing2
    return TransactionType.objects.create(type=candidate[:100])


def create_receptionist_transaction(
    *,
    user: User,
    reservation_id: int,
    transaction_type: str,
    currency_code: str,
    currency_rate: Decimal | None,
    amount: Decimal,
    payment_reference: str,
    notes: str,
    idempotency_key: str | None,
) -> TransactionsLog:
    if idempotency_key:
        from django.core.cache import cache

        cache_key = f"idem:txn:{idempotency_key}"
        hit = cache.get(cache_key)
        if hit:
            return TransactionsLog.objects.get(pk=hit)

    reservation = Reservation.objects.select_related("user", "room", "platform").get(pk=reservation_id)
    if reservation.canceled:
        raise ValueError("Reservation is canceled")

    code = currency_code.upper().strip()[:10]
    ensure_egp_row()
    currency = Currency.objects.filter(code=code, is_active=True).first()
    if currency is None:
        raise ValueError("Unknown or inactive currency code")
    payment_method = reception_services.validate_reception_payment_rules(
        payment_method=transaction_type,
        currency_code=currency_code,
        notes=notes,
    )
    paid_egp = reception_services.compute_reservation_paid_egp(reservation.id)
    total_egp = Decimal(str(reservation.total_payment)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    outstanding_balance = (total_egp - paid_egp).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    normalized_amount = amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if normalized_amount == 0:
        raise ValueError("Amount cannot be zero.")
    if currency_rate is not None:
        applied_rate = Decimal(str(currency_rate)).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
    else:
        applied_rate = Decimal(str(currency.conversion_rate_to_egp)).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
    amount_egp = (normalized_amount * applied_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    if normalized_amount > 0:
        if outstanding_balance <= 0:
            raise ValueError("This reservation is already fully paid.")
        projected_ledger = paid_egp + normalized_amount
        if projected_ledger > total_egp:
            raise ValueError(
                f"Payment is {normalized_amount} {code} but only {outstanding_balance} EGP remains on this reservation."
            )
        trigger_after = reception_services.compute_reservation_trigger_paid(reservation.id) + normalized_amount
        if trigger_after > total_egp:
            raise ValueError(
                f"Payment is {normalized_amount} {code} but only {outstanding_balance} EGP remains on this reservation."
            )
        if amount_egp > outstanding_balance:
            raise ValueError(
                f"Payment is {amount_egp} EGP ({normalized_amount} {code} × {applied_rate}) but only "
                f"{outstanding_balance} EGP remains on this reservation."
            )
    elif normalized_amount < 0:
        if paid_egp <= 0:
            raise ValueError("Cannot reverse payment when nothing has been collected on this reservation.")
        projected_ledger = paid_egp + normalized_amount
        if projected_ledger < 0:
            raise ValueError(
                f"Reversal is {abs(normalized_amount)} {code} but only {paid_egp} EGP has been collected on "
                f"this reservation."
            )
        if abs(amount_egp) > paid_egp:
            raise ValueError(
                f"Reversal is {abs(amount_egp)} EGP ({normalized_amount} {code} × {applied_rate}) but only "
                f"{paid_egp} EGP has been collected on this reservation."
            )

    tt = get_or_create_transaction_type("Payment")
    now = timezone.now()
    email = (user.email or "").strip()[:100]
    gateway_meta: dict[str, Any] = {
        "receptionist_currency": {
            "code": code,
            "rate": str(applied_rate),
            "amount_egp": str(amount_egp),
        }
    }

    with transaction.atomic():
        txn = TransactionsLog.objects.create(
            reservation=reservation,
            transaction_type=tt,
            transaction_source=None,
            amount=normalized_amount,
            currency_code=code,
            currency_rate=applied_rate,
            payment_method=payment_method[:50],
            payment_reference=(payment_reference or "")[:100] or None,
            transaction_status="completed",
            gateway_response=gateway_meta,
            processed_by=user.id,
            processed_at=now,
            notes=notes or None,
            creation_date=now,
            created_by=email or None,
            updated_at=now,
            updated_by=email or None,
        )
        reception_services.sync_reservation_actually_paid(reservation.id)
        if idempotency_key:
            from django.core.cache import cache

            cache.set(f"idem:txn:{idempotency_key}", txn.id, timeout=86400)
    return txn


def user_label(user: User) -> str:
    name = user.get_full_name()
    return name or user.email or f"User #{user.id}"


def get_active_user_for_role(user_id: int, allowed_roles: tuple[str, ...]) -> User:
    user = User.objects.select_related("profile").filter(id=user_id, is_active=True).first()
    if user is None:
        raise ValueError("Selected user is not active or does not exist.")
    if user.effective_role not in allowed_roles:
        allowed = ", ".join(role.replace("_", " ") for role in allowed_roles)
        raise ValueError(f"Selected user must be one of: {allowed}.")
    return user


def ensure_payment_clearances(transactions: list[TransactionsLog]) -> dict[int, PaymentClearance]:
    transaction_ids = [txn.id for txn in transactions]
    if not transaction_ids:
        return {}

    existing = {
        item.transaction_log_id: item
        for item in PaymentClearance.objects.filter(transaction_log_id__in=transaction_ids)
    }
    missing = [
        PaymentClearance(transaction_log=txn)
        for txn in transactions
        if txn.id not in existing
    ]
    if missing:
        PaymentClearance.objects.bulk_create(missing, ignore_conflicts=True)
        existing = {
            item.transaction_log_id: item
            for item in PaymentClearance.objects.filter(transaction_log_id__in=transaction_ids)
        }
    return existing


def serialize_payment_clearance_row(txn: TransactionsLog, clearance: PaymentClearance) -> dict[str, Any]:
    currency_fields = reception_services.transaction_currency_api_fields(txn)
    return {
        "id": clearance.id,
        "transaction_id": txn.id,
        "reservation_id": txn.reservation_id,
        "amount": str(txn.amount),
        "payment_method": txn.payment_method,
        "transaction_type": (txn.transaction_type.type if txn.transaction_type else None),
        "transaction_status": txn.transaction_status,
        "currency_code": currency_fields["currency_code"],
        "currency_rate": currency_fields["currency_rate"],
        "notes": txn.notes,
        "processed_at": txn.processed_at.isoformat() if txn.processed_at else None,
        "clearance": {
            "id": clearance.id,
            "is_cleared": clearance.is_cleared,
            "clearance_status": clearance.clearance_status,
            "payer_name": clearance.payer_name,
            "payee_name": clearance.payee_name,
            "cleared_at": clearance.cleared_at.isoformat() if clearance.cleared_at else None,
            "uncheck_reason": clearance.uncheck_reason,
            "cleared_by_team_id": clearance.cleared_by_team_id,
            "cleared_by_head_id": clearance.cleared_by_head_id,
            "head_received_from_name": clearance.head_received_from_name,
            "head_received_at": clearance.head_received_at.isoformat() if clearance.head_received_at else None,
            "ceo_comment": clearance.ceo_comment,
            "ceo_rejection_reason": clearance.ceo_rejection_reason,
            "ceo_approved_at": clearance.ceo_approved_at.isoformat() if clearance.ceo_approved_at else None,
            "ceo_approved_by_id": clearance.ceo_approved_by_id,
            "head_resubmission_count": clearance.head_resubmission_count,
            "history": clearance.history or [],
        },
    }


def append_clearance_history(
    clearance: PaymentClearance,
    *,
    actor: User,
    action: str,
    previous_status: str,
    next_status: str,
    payer_name: str = "",
    payee_name: str = "",
    reason: str = "",
) -> None:
    history = list(clearance.history or [])
    history.append(
        {
            "action": action,
            "previous_status": previous_status,
            "next_status": next_status,
            "actor_id": actor.id,
            "actor_role": actor.effective_role,
            "actor_name": user_label(actor),
            "payer_name": payer_name,
            "payee_name": payee_name,
            "reason": reason,
            "timestamp": timezone.now().isoformat(),
        }
    )
    clearance.history = history


def _transaction_snapshot(txn: TransactionsLog) -> dict[str, Any]:
    currency_fields = reception_services.transaction_currency_api_fields(txn)
    return {
        "id": txn.id,
        "reservation_id": txn.reservation_id,
        "amount": str(txn.amount),
        "payment_method": txn.payment_method,
        "transaction_status": txn.transaction_status,
        "currency_code": currency_fields["currency_code"],
        "currency_rate": currency_fields["currency_rate"],
        "notes": txn.notes,
        "processed_by": txn.processed_by,
        "processed_at": txn.processed_at.isoformat() if txn.processed_at else None,
        "created_by": txn.created_by,
        "updated_by": txn.updated_by,
    }


def _actor_can_mutate_payment(actor: User, txn: TransactionsLog) -> bool:
    role = actor.effective_role
    if role in ("accounting_team", "accounting_head", "admin"):
        return True
    if role != "receptionist":
        return False
    actor_email = (actor.email or "").strip().lower()
    created_by = (txn.created_by or "").strip().lower()
    return txn.processed_by == actor.id or (actor_email and actor_email == created_by)


def serialize_transaction_detail(txn: TransactionsLog) -> dict[str, Any]:
    clearance = ensure_payment_clearances([txn]).get(txn.id)
    row = serialize_payment_clearance_row(txn, clearance) if clearance else {}
    snapshot = _transaction_snapshot(txn)
    snapshot["clearance"] = row.get("clearance")
    snapshot["transaction_type"] = txn.transaction_type.type if txn.transaction_type_id else None
    return snapshot


def _latest_payment_delete_event(clearance: PaymentClearance | None) -> dict[str, Any]:
    if clearance is None:
        return {}
    history = clearance.history if isinstance(clearance.history, list) else []
    for item in reversed(history):
        if isinstance(item, dict) and item.get("action") == "payment_delete":
            return item
    return {}


def serialize_deleted_transaction_row(
    txn: TransactionsLog,
    *,
    receptionist_meta: ReceptionistTransactionMeta | None = None,
) -> dict[str, Any]:
    clearance_list = list(getattr(txn, "prefetched_clearance_records", []))
    clearance = clearance_list[0] if clearance_list else None
    delete_event = _latest_payment_delete_event(clearance)
    gateway = txn.gateway_response if isinstance(txn.gateway_response, dict) else {}
    hide_event = gateway.get("receptionist_hide") if isinstance(gateway.get("receptionist_hide"), dict) else {}
    reservation = getattr(txn, "reservation", None)
    room = getattr(reservation, "room", None) if reservation is not None else None
    return {
        "id": txn.id,
        "reservation_id": txn.reservation_id,
        "room": getattr(room, "room_name", None) or getattr(room, "room_number", None) or "",
        "room_number": getattr(room, "room_number", None) or "",
        "amount": str(txn.amount),
        "currency_code": txn.currency_code or "EGP",
        "payment_method": txn.payment_method or "",
        "payment_reference": txn.payment_reference or "",
        "transaction_type": txn.transaction_type.type if txn.transaction_type_id else "",
        "processed_at": txn.processed_at.isoformat() if txn.processed_at else None,
        "created_by": txn.created_by or "",
        "deleted_at": (
            delete_event.get("timestamp")
            or hide_event.get("hidden_at")
            or (receptionist_meta.updated_at.isoformat() if receptionist_meta else None)
            or (txn.updated_at.isoformat() if txn.updated_at else None)
        ),
        "deleted_by": delete_event.get("actor_name") or txn.updated_by or txn.created_by or "",
        "deleted_role": delete_event.get("actor_role") or "",
        "delete_reason": (
            delete_event.get("reason")
            or hide_event.get("hidden_reason")
            or (receptionist_meta.hidden_reason if receptionist_meta else "")
            or (clearance.uncheck_reason if clearance else "")
            or ""
        ),
        "previous_status": delete_event.get("previous_status") or "",
        "next_status": delete_event.get("next_status") or "",
        "notes": txn.notes or "",
    }


def list_deleted_transactions(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    hidden_ids = list(
        ReceptionistTransactionMeta.objects.filter(is_hidden=True).values_list("transaction_log_id", flat=True)
    )
    qs = (
        TransactionsLog.objects.select_related("reservation", "reservation__room", "transaction_type")
        .prefetch_related(
            Prefetch(
                "clearance_records",
                queryset=PaymentClearance.objects.only("transaction_log_id", "history", "uncheck_reason"),
                to_attr="prefetched_clearance_records",
            )
        )
        .filter(
            Q(transaction_status__iexact="deleted")
            | Q(gateway_response__receptionist_hide__isnull=False)
            | Q(id__in=hidden_ids)
        )
    )
    search = str(filters.get("search") or filters.get("q") or "").strip()
    if search:
        search_filter = (
            Q(payment_method__icontains=search)
            | Q(payment_reference__icontains=search)
            | Q(created_by__icontains=search)
            | Q(updated_by__icontains=search)
            | Q(notes__icontains=search)
            | Q(reservation__room__room_name__icontains=search)
            | Q(reservation__room__room_number__icontains=search)
        )
        if search.isdigit():
            numeric = int(search)
            search_filter |= Q(id=numeric) | Q(reservation_id=numeric)
        qs = qs.filter(search_filter)
    reservation_id = str(filters.get("reservation_id") or "").strip()
    if reservation_id.isdigit():
        qs = qs.filter(reservation_id=int(reservation_id))
    method = str(filters.get("method") or "").strip()
    if method:
        qs = qs.filter(payment_method__iexact=method)
    date_from = filters.get("date_from")
    if date_from:
        qs = qs.filter(updated_at__date__gte=date_from)
    date_to = filters.get("date_to")
    if date_to:
        qs = qs.filter(updated_at__date__lte=date_to)

    qs = qs.order_by("-updated_at", "-id").distinct()
    total = qs.count()
    start = (page - 1) * limit
    page_rows = list(qs[start : start + limit])
    meta_map = {
        row.transaction_log_id: row
        for row in ReceptionistTransactionMeta.objects.filter(transaction_log_id__in=[item.id for item in page_rows])
    }
    rows = [serialize_deleted_transaction_row(row, receptionist_meta=meta_map.get(row.id)) for row in page_rows]
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": rows}


def update_payment_transaction(*, txn: TransactionsLog, actor: User, values: dict[str, Any]) -> TransactionsLog:
    if not _actor_can_mutate_payment(actor, txn):
        raise PermissionError("Only the owning receptionist, Accounting Team, or Accounting Head can edit this payment.")
    if txn.transaction_status == "deleted":
        raise ValueError("Deleted payments cannot be edited.")
    if actor.effective_role == "receptionist" and not reception_services.receptionist_within_edit_window(txn):
        raise PermissionError("Receptionists can only edit payments within 30 minutes of creation.")

    clearance = ensure_payment_clearances([txn]).get(txn.id)
    reason = str(values.get("reason") or "").strip() or "Confirmed by receptionist"
    before = _transaction_snapshot(txn)
    now = timezone.now()
    changed_fields = ["updated_at", "updated_by"]
    reservation_id = txn.reservation_id
    old_egp_contribution = (
        reception_services.transaction_amount_egp(txn) if reservation_id else Decimal("0")
    )
    affects_balance = False

    if "amount" in values:
        amount = Decimal(str(values["amount"])).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        if amount == 0:
            raise ValueError("Amount cannot be zero.")
        txn.amount = amount
        changed_fields.append("amount")
        affects_balance = True
        code, rate = reception_services.read_transaction_currency(txn)
        amount_egp = (amount * rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        reception_services.sync_transaction_currency(txn, code=code, rate=rate, amount_egp=amount_egp)
        changed_fields.extend(["currency_code", "currency_rate", "gateway_response"])
    if "payment_method" in values:
        method = reception_services.normalize_payment_method(str(values["payment_method"] or ""))
        code, _rate = reception_services.read_transaction_currency(txn)
        notes_val = str(values.get("notes") if "notes" in values else (txn.notes or ""))
        reception_services.validate_reception_payment_rules(
            payment_method=method,
            currency_code=code,
            notes=notes_val,
        )
        txn.payment_method = method[:50]
        changed_fields.append("payment_method")
    if "notes" in values:
        txn.notes = str(values.get("notes") or "") or None
        changed_fields.append("notes")
    if "currency_code" in values or "currency_rate" in values:
        code, rate = reception_services.read_transaction_currency(txn)
        if "currency_code" in values:
            code = str(values["currency_code"] or "").upper().strip()[:10]
            currency = Currency.objects.filter(code=code, is_active=True).first()
            if currency is None:
                raise ValueError("Unknown or inactive currency code.")
            rate = Decimal(str(currency.conversion_rate_to_egp)).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
        if "currency_rate" in values:
            rate = Decimal(str(values["currency_rate"])).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
            if rate <= 0:
                raise ValueError("Currency rate must be greater than 0.")
        amount_egp = (txn.amount * rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        reception_services.sync_transaction_currency(txn, code=code, rate=rate, amount_egp=amount_egp)
        changed_fields.extend(["currency_code", "currency_rate", "gateway_response"])
        affects_balance = True

    if reservation_id and affects_balance:
        reservation = Reservation.objects.filter(pk=reservation_id).only("total_payment").first()
        if reservation is not None:
            paid_total = reception_services.compute_reservation_paid_egp(reservation_id)
            paid_without = paid_total - old_egp_contribution
            new_egp_contribution = reception_services.transaction_amount_egp(txn)
            new_paid = (paid_without + new_egp_contribution).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            invoice = Decimal(str(reservation.total_payment or 0)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            if new_paid < 0:
                raise ValueError("Updated payment would reduce collected total below zero on this reservation.")
            if new_paid > invoice:
                raise ValueError(
                    f"Updated payment would total {new_paid} EGP on the reservation, "
                    f"which exceeds the invoice of {invoice} EGP."
                )

    txn.updated_at = now
    txn.updated_by = (actor.email or user_label(actor))[:100]

    with transaction.atomic():
        txn.save(update_fields=list(dict.fromkeys(changed_fields)))
        if clearance:
            previous_status = clearance.clearance_status
            clearance.is_cleared = False
            clearance.clearance_status = PaymentClearance.PENDING_TEAM
            clearance.cleared_at = None
            clearance.cleared_by_team_id = None
            clearance.cleared_by_head_id = None
            clearance.head_received_from_name = ""
            clearance.head_received_at = None
            history = list(clearance.history or [])
            history.append(
                {
                    "action": "payment_edit",
                    "actor_id": actor.id,
                    "actor_role": actor.effective_role,
                    "actor_name": user_label(actor),
                    "reason": reason,
                    "before": before,
                    "after": _transaction_snapshot(txn),
                    "previous_status": previous_status,
                    "next_status": clearance.clearance_status,
                    "timestamp": timezone.now().isoformat(),
                }
            )
            clearance.history = history
            clearance.uncheck_reason = reason
            clearance.save(
                update_fields=[
                    "is_cleared",
                    "clearance_status",
                    "cleared_at",
                    "uncheck_reason",
                    "cleared_by_team_id",
                    "cleared_by_head_id",
                    "head_received_from_name",
                    "head_received_at",
                    "history",
                    "updated_at",
                ]
            )
        if reservation_id:
            reception_services.sync_reservation_actually_paid(reservation_id)
    return txn


def delete_payment_transaction(*, txn: TransactionsLog, actor: User, reason: str) -> TransactionsLog:
    if not _actor_can_mutate_payment(actor, txn):
        raise PermissionError("Only the owning receptionist, Accounting Team, or Accounting Head can delete this payment.")
    if txn.transaction_status == "deleted":
        raise ValueError("Payment is already deleted.")
    if actor.effective_role == "receptionist":
        if not reception_services.receptionist_within_edit_window(txn):
            raise PermissionError("Receptionists can only remove payments within 30 minutes of creation.")
        reception_services.hide_transaction_from_receptionist(transaction_log_id=txn.id, reason=reason)
        return txn

    clearance = ensure_payment_clearances([txn]).get(txn.id)
    before = _transaction_snapshot(txn)
    now = timezone.now()
    txn.transaction_status = "deleted"
    txn.updated_at = now
    txn.updated_by = (actor.email or user_label(actor))[:100]

    with transaction.atomic():
        txn.save(update_fields=["transaction_status", "updated_at", "updated_by"])
        if clearance:
            previous_status = clearance.clearance_status
            clearance.is_cleared = False
            clearance.clearance_status = PaymentClearance.REJECTED
            clearance.cleared_at = None
            clearance.cleared_by_team_id = None
            clearance.cleared_by_head_id = None
            clearance.head_received_from_name = ""
            clearance.head_received_at = None
            clearance.uncheck_reason = reason
            history = list(clearance.history or [])
            history.append(
                {
                    "action": "payment_delete",
                    "actor_id": actor.id,
                    "actor_role": actor.effective_role,
                    "actor_name": user_label(actor),
                    "reason": reason,
                    "before": before,
                    "after": _transaction_snapshot(txn),
                    "previous_status": previous_status,
                    "next_status": clearance.clearance_status,
                    "timestamp": timezone.now().isoformat(),
                }
            )
            clearance.history = history
            clearance.save(
                update_fields=[
                    "is_cleared",
                    "clearance_status",
                    "cleared_at",
                    "uncheck_reason",
                    "cleared_by_team_id",
                    "cleared_by_head_id",
                    "head_received_from_name",
                    "head_received_at",
                    "history",
                    "updated_at",
                ]
            )
        if txn.reservation_id:
            reception_services.sync_reservation_actually_paid(txn.reservation_id)
    return txn


def _require_team_cleared_for_head(clearance: PaymentClearance) -> None:
    """Head may only act on reports Accounting Team has fully cleared."""
    if clearance.clearance_status != PaymentClearance.APPROVED_TEAM:
        raise ValueError("Only team-cleared reports can be approved by Accounting Head.")
    if not clearance.cleared_by_team_id:
        raise ValueError("Accounting Team clearance is missing. This report cannot advance to Head.")
    if not clearance.cleared_at:
        raise ValueError("Accounting Team must complete clearance before Head can approve.")


def _require_head_cleared_for_ceo(clearance: PaymentClearance) -> None:
    """CEO may only act on reports Accounting Head has fully approved."""
    if clearance.clearance_status != PaymentClearance.APPROVED_HEAD:
        raise ValueError("Only Head-approved reports awaiting CEO review can be processed.")
    if not clearance.cleared_by_head_id:
        raise ValueError("Accounting Head approval is missing. This report cannot advance to CEO.")
    if not clearance.head_received_at:
        raise ValueError("Accounting Head must confirm receipt before CEO review.")
    if clearance.ceo_approved_at is not None:
        raise ValueError("This report has already been reviewed by the CEO.")


def toggle_payment_clearance(
    *,
    clearance_id: int,
    actor: User,
    action: str,
    payer_id: int | None = None,
    payee_id: int | None = None,
    reason: str = "",
    approval_date: date | None = None,
) -> PaymentClearance:
    role = actor.effective_role
    if role not in ("accounting_team", "accounting_head", "admin"):
        raise ValueError("You do not have permission to update payment clearance.")

    with transaction.atomic():
        clearance = PaymentClearance.objects.select_for_update().get(pk=clearance_id)
        previous_status = clearance.clearance_status
        now = timezone.now()

        if action == "check":
            if role == "accounting_team":
                if previous_status not in (PaymentClearance.PENDING_TEAM, PaymentClearance.REJECTED):
                    raise ValueError("Accounting Team can only clear pending or returned payments.")
                payer_name = ""
                payee_name = ""
                if payer_id:
                    payer = get_active_user_for_role(int(payer_id), ("receptionist",))
                    payer_name = user_label(payer)[:150]
                if payee_id:
                    payee = get_active_user_for_role(int(payee_id), ("accounting_team",))
                    payee_name = user_label(payee)[:150]
                if not payer_name:
                    txn = clearance.transaction_log
                    payer_name = (txn.created_by or user_label(actor))[:150]
                if not payee_name:
                    payee_name = user_label(actor)[:150]
                cleared_at = now
                if approval_date:
                    tz = timezone.get_current_timezone()
                    cleared_at = timezone.make_aware(datetime.combine(approval_date, time(12, 0)), tz)
                next_status = PaymentClearance.APPROVED_TEAM
                clearance.cleared_by_team_id = actor.id
                clearance.payer_name = payer_name
                clearance.payee_name = payee_name
                clearance.cleared_at = cleared_at
            else:
                team_member = get_active_user_for_role(int(payee_id or 0), ("accounting_team",))
                payer_name = clearance.payer_name
                payee_name = user_label(team_member)[:150]
                if previous_status == PaymentClearance.APPROVED_HEAD:
                    return clearance
                _require_team_cleared_for_head(clearance)
                if previous_status != PaymentClearance.APPROVED_TEAM:
                    raise ValueError("Accounting Head can only approve team-cleared payments.")
                next_status = PaymentClearance.APPROVED_HEAD
                clearance.cleared_by_head_id = actor.id
                clearance.head_received_from_name = payee_name
                clearance.head_received_at = now

            clearance.is_cleared = True
            clearance.clearance_status = next_status
            clearance.uncheck_reason = None
            append_clearance_history(
                clearance,
                actor=actor,
                action=action,
                previous_status=previous_status,
                next_status=next_status,
                payer_name=payer_name,
                payee_name=payee_name,
            )
        elif action == "uncheck":
            clean_reason = reason.strip()
            if len(clean_reason) < 10:
                raise ValueError("A reversal reason of at least 10 characters is required.")
            if role == "accounting_team":
                if previous_status != PaymentClearance.APPROVED_TEAM:
                    raise ValueError("Accounting Team can only reverse payments before Head approval.")
                next_status = PaymentClearance.PENDING_TEAM
                clearance.is_cleared = False
                clearance.cleared_at = None
            else:
                if previous_status != PaymentClearance.APPROVED_HEAD:
                    raise ValueError("Accounting Head can only reverse its own approved payments.")
                next_status = PaymentClearance.APPROVED_TEAM
                clearance.is_cleared = True
                clearance.head_received_from_name = ""
                clearance.head_received_at = None
                clearance.cleared_by_head_id = None
            clearance.clearance_status = next_status
            clearance.uncheck_reason = clean_reason
            append_clearance_history(
                clearance,
                actor=actor,
                action=action,
                previous_status=previous_status,
                next_status=next_status,
                reason=clean_reason,
            )
        else:
            raise ValueError("Unsupported clearance action.")

        clearance.save(
            update_fields=[
                "is_cleared",
                "clearance_status",
                "payer_name",
                "payee_name",
                "cleared_at",
                "uncheck_reason",
                "cleared_by_team_id",
                "cleared_by_head_id",
                "head_received_from_name",
                "head_received_at",
                "history",
                "updated_at",
            ]
        )
        if action == "check" and next_status == PaymentClearance.APPROVED_TEAM:
            from core import receptionist_register_services

            receptionist_register_services.post_receptionist_payment_to_register(
                clearance.transaction_log,
                actor,
            )
        elif action == "uncheck" and previous_status == PaymentClearance.APPROVED_TEAM:
            from core.models import BankRegisterEntry

            BankRegisterEntry.objects.filter(
                source_type=BankRegisterEntry.SOURCE_RECEPTIONIST,
                source_id=clearance.transaction_log_id,
            ).delete()
        return clearance


def apply_ceo_action(
    *,
    clearance_id: int,
    actor: User,
    action: str,
    reason: str = "",
    comment: str = "",
) -> PaymentClearance:
    if actor.effective_role not in ("ceo", "admin"):
        raise ValueError("Only CEO can perform this action.")

    with transaction.atomic():
        clearance = PaymentClearance.objects.select_for_update().select_related("transaction_log").get(pk=clearance_id)
        previous_status = clearance.clearance_status
        now = timezone.now()

        if action == "approve":
            if previous_status == PaymentClearance.CEO_APPROVED:
                return clearance
            _require_head_cleared_for_ceo(clearance)
            next_status = PaymentClearance.CEO_APPROVED
            clearance.clearance_status = next_status
            clearance.is_cleared = True
            clearance.ceo_approved_at = now
            clearance.ceo_approved_by_id = actor.id
            clearance.ceo_rejection_reason = None
            append_clearance_history(
                clearance,
                actor=actor,
                action="ceo_approve",
                previous_status=previous_status,
                next_status=next_status,
            )
        elif action == "reject":
            clean_reason = reason.strip()
            if len(clean_reason) < 10:
                raise ValueError("A rejection reason of at least 10 characters is required.")
            _require_head_cleared_for_ceo(clearance)
            next_status = PaymentClearance.CEO_REJECTED
            clearance.clearance_status = next_status
            clearance.is_cleared = False
            clearance.ceo_rejection_reason = clean_reason
            clearance.ceo_approved_at = None
            clearance.ceo_approved_by_id = None
            append_clearance_history(
                clearance,
                actor=actor,
                action="ceo_reject",
                previous_status=previous_status,
                next_status=next_status,
                reason=clean_reason,
            )
        elif action == "comment":
            clean_comment = (comment or reason).strip()
            if len(clean_comment) < 10:
                raise ValueError("A comment of at least 10 characters is required.")
            _require_head_cleared_for_ceo(clearance)
            next_status = PaymentClearance.RETURNED_TO_HEAD
            clearance.clearance_status = next_status
            clearance.is_cleared = True
            clearance.ceo_comment = clean_comment
            clearance.ceo_approved_at = None
            clearance.ceo_approved_by_id = None
            clearance.head_resubmission_count = int(clearance.head_resubmission_count or 0) + 1
            append_clearance_history(
                clearance,
                actor=actor,
                action="ceo_comment",
                previous_status=previous_status,
                next_status=next_status,
                reason=clean_comment,
            )
        else:
            raise ValueError("Unsupported CEO action.")

        clearance.save(
            update_fields=[
                "is_cleared",
                "clearance_status",
                "ceo_comment",
                "ceo_rejection_reason",
                "ceo_approved_at",
                "ceo_approved_by_id",
                "head_resubmission_count",
                "history",
                "updated_at",
            ]
        )
        return clearance


def resubmit_clearance_to_ceo(*, clearance_id: int, actor: User, note: str = "") -> PaymentClearance:
    if actor.effective_role not in ("accounting_head", "admin"):
        raise ValueError("Only Accounting Head can resubmit reports to CEO.")

    with transaction.atomic():
        clearance = PaymentClearance.objects.select_for_update().select_related("transaction_log").get(pk=clearance_id)
        previous_status = clearance.clearance_status
        if previous_status not in (PaymentClearance.RETURNED_TO_HEAD, PaymentClearance.CEO_REJECTED):
            raise ValueError("Only CEO-returned or CEO-rejected reports can be resubmitted.")
        if not clearance.cleared_by_team_id or not clearance.cleared_at:
            raise ValueError("Accounting Team clearance is required before resubmitting to CEO.")

        next_status = PaymentClearance.APPROVED_HEAD
        clearance.clearance_status = next_status
        clearance.is_cleared = True
        clearance.ceo_approved_at = None
        clearance.ceo_approved_by_id = None
        append_clearance_history(
            clearance,
            actor=actor,
            action="head_resubmit_ceo",
            previous_status=previous_status,
            next_status=next_status,
            reason=note.strip(),
        )
        clearance.save(
            update_fields=[
                "is_cleared",
                "clearance_status",
                "ceo_approved_at",
                "ceo_approved_by_id",
                "history",
                "updated_at",
            ]
        )
        return clearance


def apply_transaction_date_filters(qs: QuerySet[TransactionsLog], start: date | None, end: date | None) -> QuerySet[TransactionsLog]:
    if start:
        qs = qs.filter(processed_at__date__gte=start)
    if end:
        qs = qs.filter(processed_at__date__lte=end)
    return qs


def payment_totals(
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

    def base_qs(start: date, end: date) -> QuerySet[TransactionsLog]:
        qs = apply_transaction_date_filters(TransactionsLog.objects.all(), start, end)
        if clearance_status:
            if clearance_status == PaymentClearance.PENDING_TEAM:
                qs = qs.filter(Q(clearance_records__clearance_status=clearance_status) | Q(clearance_records__isnull=True))
            else:
                qs = qs.filter(clearance_records__clearance_status=clearance_status)
        return qs

    def amount_for(start: date, end: date) -> Decimal:
        value = base_qs(start, end).aggregate(total=Sum("amount"))["total"]
        return Decimal(str(value or "0")).quantize(TWO_PLACES)

    scoped = base_qs(custom_start, custom_end)
    cleared = scoped.filter(clearance_records__clearance_status__in=[PaymentClearance.APPROVED_TEAM, PaymentClearance.APPROVED_HEAD])
    pending = scoped.filter(
        Q(clearance_records__clearance_status__in=[PaymentClearance.PENDING_TEAM, PaymentClearance.REJECTED])
        | Q(clearance_records__isnull=True)
    )
    breakdown_rows = (
        PaymentClearance.objects.filter(transaction_log__processed_at__date__gte=custom_start, transaction_log__processed_at__date__lte=custom_end)
        .values("clearance_status")
        .annotate(total=Sum("transaction_log__amount"))
        .order_by("clearance_status")
    )
    breakdown = [
        {"clearance_status": row["clearance_status"], "amount": str(Decimal(str(row["total"] or "0")).quantize(TWO_PLACES))}
        for row in breakdown_rows
    ]

    totals = {
        "daily_total": str(amount_for(today, today)),
        "weekly_total": str(amount_for(week_start, today)),
        "monthly_total": str(amount_for(month_start, today)),
        "yearly_total": str(amount_for(year_start, today)),
        "custom_total": str(amount_for(custom_start, custom_end)),
        "pending_amount": str(Decimal(str(pending.aggregate(total=Sum("amount"))["total"] or "0")).quantize(TWO_PLACES)),
        "cleared_amount": str(Decimal(str(cleared.aggregate(total=Sum("amount"))["total"] or "0")).quantize(TWO_PLACES)),
        "range_type": range_type,
        "start_date": custom_start.isoformat(),
        "end_date": custom_end.isoformat(),
    }
    return {"totals": totals, "breakdown": breakdown}


def replace_transaction_splits(
    *,
    parent: TransactionsLog,
    splits: list[dict[str, Any]],
    user: User,
) -> list[DetailedTransactionLog]:
    _ = user
    total = sum(Decimal(str(s["split_amount"])) for s in splits)
    if (total - parent.amount).copy_abs() > Decimal("0.01"):
        raise ValueError("Sum of splits must equal parent transaction amount (±0.01)")

    with transaction.atomic():
        DetailedTransactionLog.objects.filter(parent_transaction_log=parent).delete()
        created: list[DetailedTransactionLog] = []
        for row in splits:
            created.append(
                DetailedTransactionLog.objects.create(
                    parent_transaction_log=parent,
                    split_amount=Decimal(str(row["split_amount"])).quantize(TWO_PLACES),
                    split_currency_code=str(row["split_currency_code"])[:10],
                    split_currency_rate=Decimal(str(row["split_currency_rate"])),
                    split_type=str(row.get("split_type") or "general")[:50],
                    description=str(row.get("description") or ""),
                )
            )
        parent.transaction_status = "split"
        parent.updated_at = timezone.now()
        parent.save(update_fields=["transaction_status", "updated_at"])
    return created


def settle_split(*, split: DetailedTransactionLog, user: User) -> DetailedTransactionLog:
    split.is_settled = True
    split.settled_at = timezone.now()
    split.settled_by = user
    split.save(update_fields=["is_settled", "settled_at", "settled_by"])
    return split


def transactions_for_report_day(
    target: date,
    *,
    include_settled_only: bool,
) -> QuerySet[TransactionsLog]:
    start = timezone.make_aware(datetime.combine(target, time.min))
    end = timezone.make_aware(datetime.combine(target, time.max))
    qs = (
        TransactionsLog.objects.filter(processed_at__range=(start, end))
        .select_related("reservation", "transaction_type")
        .order_by("processed_at", "id")
    )
    if include_settled_only:
        unsettled = DetailedTransactionLog.objects.filter(
            parent_transaction_log_id=OuterRef("pk"),
            is_settled=False,
        )
        qs = qs.annotate(_has_unsettled_split=Exists(unsettled)).filter(_has_unsettled_split=False)
    return qs


def build_daily_pdf(
    *,
    target: date,
    include_settled_only: bool,
    columns: list[str],
) -> bytes:
    from core.export_services import build_tabular_pdf_bytes

    rows_data = list(transactions_for_report_day(target, include_settled_only=include_settled_only))
    headers = [c.replace("_", " ").title() for c in columns]
    rows = [[_txn_cell(txn, c) for c in columns] for txn in rows_data]
    return build_tabular_pdf_bytes(
        title=f"Daily transactions — {target.isoformat()}",
        headers=headers,
        rows=rows,
    )


def _txn_cell(txn: TransactionsLog, col: str) -> str:
    if col == "id":
        return str(txn.id)
    if col == "processed_at":
        return txn.processed_at.isoformat() if txn.processed_at else ""
    if col == "reservation_id":
        return str(txn.reservation_id)
    if col == "payment_method":
        return str(txn.payment_method or "")
    if col == "amount":
        return str(txn.amount)
    if col == "transaction_status":
        return str(txn.transaction_status or "")
    if col == "payment_reference":
        return str(txn.payment_reference or "")
    if col == "notes":
        return str(txn.notes or "")
    if col == "transaction_type":
        if txn.transaction_type_id and txn.transaction_type:
            return str(txn.transaction_type.type)
        return ""
    if col == "currency_code":
        return reception_services.transaction_currency_api_fields(txn)["currency_code"]
    if col == "currency_rate":
        return reception_services.transaction_currency_api_fields(txn)["currency_rate"]
    if col == "creation_date":
        return txn.creation_date.isoformat() if txn.creation_date else ""
    if col == "created_by":
        return str(txn.created_by or "")
    return ""
