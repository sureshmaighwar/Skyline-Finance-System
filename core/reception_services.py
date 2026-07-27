"""Reception desk: reservations, payment collection stats, soft-hide metadata."""

from __future__ import annotations

import re
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

RECEPTION_TZ = ZoneInfo("Africa/Cairo")

from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction as db_transaction
from django.db.models import Q, Sum
from django.utils import timezone

from core.models import (
    Currency,
    Platform,
    ReceptionistTransactionMeta,
    Reservation,
    ReservationInvoiceMeta,
    Room,
    TransactionsLog,
    User,
    UsersProfile,
    UserType,
)
from core.user_identity import normalize_user_email, normalize_user_mobile

TWO_PLACES = Decimal("0.01")
FOUR_PLACES = Decimal("0.0001")
BOOKING_TAX_RATE = Decimal("0.10")
E164_MOBILE_RE = re.compile(r"^\+[0-9]{10,15}$")


def _allocate_walk_in_reference() -> str:
    """Unique OTA reference — empty string breaks unique (ota_source, ota_reservation_id)."""
    for _ in range(8):
        ref = f"WI-{secrets.token_hex(6).upper()}"
        if not Reservation.objects.filter(ota_source="walk_in", ota_reservation_id=ref).exists():
            return ref
    raise ValueError("Could not allocate a unique reservation reference. Please try again.")


def compute_stay_pricing(*, check_in: date, check_out: date, price_per_night: Decimal) -> dict[str, Any]:
    nights = max(1, (check_out - check_in).days)
    subtotal = (price_per_night * nights).quantize(TWO_PLACES)
    tax = (subtotal * BOOKING_TAX_RATE).quantize(TWO_PLACES)
    suggested_total = (subtotal + tax).quantize(TWO_PLACES)
    return {
        "nights": nights,
        "price_per_night": str(price_per_night.quantize(TWO_PLACES)),
        "subtotal": str(subtotal),
        "tax_rate": str(BOOKING_TAX_RATE),
        "tax_amount": str(tax),
        "suggested_total": str(suggested_total),
    }


EDIT_WINDOW_MINUTES = 30
ROUND_HALF_UP = "ROUND_HALF_UP"

RECEPTION_PAYMENT_METHODS = frozenset({"Cash", "Instapay", "Visa", "Other", "Others"})


def read_transaction_currency(txn: TransactionsLog) -> tuple[str, Decimal]:
    """Return (code, EGP-per-unit rate), preferring DB columns over gateway JSON."""
    code_raw = getattr(txn, "currency_code", None)
    rate_raw = getattr(txn, "currency_rate", None)
    if code_raw and str(code_raw).strip() and rate_raw is not None:
        try:
            rate = Decimal(str(rate_raw))
            if rate > 0:
                return str(code_raw).upper().strip()[:10], rate.quantize(FOUR_PLACES)
        except Exception:
            pass
    meta = txn.gateway_response if isinstance(txn.gateway_response, dict) else {}
    rc = meta.get("receptionist_currency") if isinstance(meta.get("receptionist_currency"), dict) else {}
    code = (rc.get("code") or "EGP").upper().strip()[:10]
    try:
        rate = Decimal(str(rc.get("rate") or "1"))
    except Exception:
        rate = Decimal("1")
    if rate <= 0:
        rate = Decimal("1")
    return code, rate.quantize(FOUR_PLACES)


def sync_transaction_currency(
    txn: TransactionsLog,
    *,
    code: str,
    rate: Decimal,
    amount_egp: Decimal | None = None,
) -> None:
    """Persist currency on DB columns and keep gateway_response JSON in sync."""
    code_norm = (code or "EGP").upper().strip()[:10]
    rate_norm = Decimal(str(rate)).quantize(FOUR_PLACES)
    if rate_norm <= 0:
        rate_norm = Decimal("1")
    txn.currency_code = code_norm
    txn.currency_rate = rate_norm
    meta = txn.gateway_response if isinstance(txn.gateway_response, dict) else {}
    rc = meta.get("receptionist_currency") if isinstance(meta.get("receptionist_currency"), dict) else {}
    rc["code"] = code_norm
    rc["rate"] = str(rate_norm)
    if amount_egp is not None:
        rc["amount_egp"] = str(amount_egp.quantize(TWO_PLACES))
    meta["receptionist_currency"] = rc
    txn.gateway_response = meta


def transaction_currency_api_fields(txn: TransactionsLog) -> dict[str, str]:
    code, rate = read_transaction_currency(txn)
    return {"currency_code": code, "currency_rate": str(rate)}


def transaction_amount_egp(txn: TransactionsLog) -> Decimal:
    """EGP value of a payment row (amount × stored receptionist rate)."""
    amount = Decimal(str(txn.amount))
    _code, rate = read_transaction_currency(txn)
    return (amount * rate).quantize(TWO_PLACES)


def compute_reservation_trigger_paid(reservation_id: int) -> Decimal:
    """Raw DB trigger sum (SUM amount, non-failed/cancelled/pending). For integrity checks only."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT COALESCE(SUM(amount), 0)
            FROM transactions_log
            WHERE reservation_id = %s
              AND LOWER(COALESCE(transaction_status, '')) NOT IN ('failed', 'cancelled', 'pending')
            """,
            [reservation_id],
        )
        raw = cursor.fetchone()[0]
    return Decimal(str(raw or 0)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def compute_reservation_paid_egp(reservation_id: int, *, desk_visible_only: bool = True) -> Decimal:
    """Sum guest payments for reception balance (default: desk-visible completed payments)."""
    if not desk_visible_only:
        return compute_reservation_trigger_paid(reservation_id)

    hidden = hidden_transaction_ids()
    total = Decimal("0")
    qs = TransactionsLog.objects.filter(
        reservation_id=reservation_id,
        transaction_status__iexact="completed",
    ).exclude(id__in=hidden)
    for txn in qs.iterator():
        total += transaction_amount_egp(txn)
    return total.quantize(TWO_PLACES)


def sync_reservation_actually_paid(reservation_id: int) -> Decimal:
    """Align reservation.actually_paid with payment ledger (EGP)."""
    paid = compute_reservation_paid_egp(reservation_id)
    Reservation.objects.filter(pk=reservation_id).update(
        actually_paid=paid,
        updated_at=timezone.now(),
    )
    return paid


def get_reservation_invoice_meta_map(reservation_ids: list[int]) -> dict[int, ReservationInvoiceMeta]:
    if not reservation_ids:
        return {}
    rows = ReservationInvoiceMeta.objects.filter(reservation_id__in=reservation_ids)
    return {int(row.reservation_id): row for row in rows}


def invoice_meta_payload(
    *,
    total_payment: Decimal | str,
    actually_paid: Decimal | str,
    meta: ReservationInvoiceMeta | None,
) -> dict[str, str]:
    """Guest invoice display fields; ledger amounts remain EGP in total_payment."""
    total_egp = Decimal(str(total_payment or 0)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    paid_egp = Decimal(str(actually_paid or 0)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    remaining_egp = max(total_egp - paid_egp, Decimal("0")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if meta is not None:
        code = (meta.currency_code or "EGP").upper()[:10]
        invoice_amount = meta.invoice_amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        rate = Decimal(str(meta.rate_to_egp or "1")).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
    else:
        code = "EGP"
        invoice_amount = total_egp
        rate = Decimal("1.0000")
    if rate > 0:
        remaining_invoice = (remaining_egp / rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    else:
        remaining_invoice = remaining_egp
    return {
        "currency_code": code,
        "invoice_amount": str(invoice_amount),
        "invoice_rate_to_egp": str(rate),
        "remaining_egp": str(remaining_egp),
        "remaining_invoice": str(remaining_invoice),
    }


def normalize_payment_method(method: str) -> str:
    value = (method or "").strip()
    if value.lower() in ("others", "other"):
        return "Other"
    return value


def validate_reception_payment_rules(*, payment_method: str, currency_code: str, notes: str) -> str:
    method = normalize_payment_method(payment_method)
    if method not in RECEPTION_PAYMENT_METHODS:
        raise ValueError("Payment method must be Cash, Instapay, Visa, or Other.")
    code = (currency_code or "").upper().strip()
    if method in ("Instapay", "Visa") and code != "EGP":
        raise ValueError("Instapay and Visa payments must use EGP currency.")
    if method == "Other" and len((notes or "").strip()) < 1:
        raise ValueError("Notes are required when payment method is Other.")
    return method


def desk_today(desk_date: str | None = None) -> date:
    """Business calendar day for reception (Cairo), or explicit YYYY-MM-DD from the browser."""
    if desk_date:
        try:
            return date.fromisoformat(desk_date.strip()[:10])
        except ValueError:
            pass
    return timezone.now().astimezone(RECEPTION_TZ).date()


def parse_optional_date(value: date | str | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def filter_current_stay(qs, *, desk_date: str | None = None):
    """In-house on desk day: checked in on or before today, checkout on or after today."""
    today = desk_today(desk_date)
    return qs.filter(check_in__lte=today, check_out__gte=today)


def serialize_reservation_instance(
    reservation: Reservation,
    *,
    meta: ReservationInvoiceMeta | None = None,
) -> dict[str, Any]:
    user = reservation.user
    room = reservation.room
    platform = reservation.platform
    room_number = (room.room_number if room else "") or ""
    room_name = (room.room_name if room else "") or ""
    paid = compute_reservation_paid_egp(reservation.id)
    invoice_fields = invoice_meta_payload(
        total_payment=reservation.total_payment,
        actually_paid=paid,
        meta=meta,
    )
    return {
        "id": reservation.id,
        "reservation_id_display": reservation.ota_reservation_id or str(reservation.id),
        "room_name": room_name,
        "room_number": room_number,
        "room_display": format_room_label(
            room_number=room_number or None,
            room_name=room_name or None,
            room_id=room.id if room else None,
        ),
        "check_in": reservation.check_in.isoformat(),
        "check_out": reservation.check_out.isoformat(),
        "total_payment": str(reservation.total_payment),
        "actually_paid": str(paid),
        "platform_name": (platform.name if platform else "") or "",
        "user_email": (user.email if user else "") or "",
        "user_phone": (user.mobile if user else "") or "",
        "user_name": f"{(user.firstname if user else '') or ''} {(user.lastname if user else '') or ''}".strip(),
        "canceled": bool(reservation.canceled),
        **invoice_fields,
    }


def enrich_payment_row(
    txn: TransactionsLog,
    *,
    actor_role: str,
    hidden_ids: set[int],
) -> dict[str, Any]:
    ref = transaction_reference_time(txn)
    editable_until = None
    if ref is not None:
        if timezone.is_naive(ref):
            ref = timezone.make_aware(ref, timezone.get_current_timezone())
        editable_until = (ref + timedelta(minutes=EDIT_WINDOW_MINUTES)).isoformat()
    within = receptionist_within_edit_window(txn)
    is_hidden = txn.id in hidden_ids
    accounting = actor_role in ("accounting_team", "accounting_head", "admin")
    # Receptionist desk: only the 30-minute window (never accounting bypass on this UI).
    can_mutate = within if actor_role == "receptionist" else (accounting or within)
    room_name = ""
    if txn.reservation_id and getattr(txn, "reservation", None):
        room = getattr(txn.reservation, "room", None)
        if room:
            room_name = room.room_name or ""
    return {
        "room_name": room_name,
        "is_hidden": is_hidden,
        "can_edit": can_mutate and not is_hidden,
        "can_delete": can_mutate and not is_hidden,
        "editable_until": editable_until,
        "creation_date": ref.isoformat() if ref else None,
    }


def _format_date_field(value: date | datetime | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value[:10]
    if isinstance(value, datetime):
        return value.date().isoformat()
    return value.isoformat()


def reservation_row_dict(row: dict[str, Any], *, meta: ReservationInvoiceMeta | None = None) -> dict[str, Any]:
    room_number = row["room__room_number"] or ""
    room_name = row["room__room_name"] or ""
    paid = row["actually_paid"]
    invoice_fields = invoice_meta_payload(
        total_payment=row["total_payment"],
        actually_paid=paid,
        meta=meta,
    )
    return {
        "id": row["id"],
        "reservation_id_display": row["ota_reservation_id"] or str(row["id"]),
        "room_name": room_name,
        "room_number": room_number,
        "room_display": format_room_label(room_number=room_number or None, room_name=room_name or None),
        "check_in": _format_date_field(row["check_in"]),
        "check_out": _format_date_field(row["check_out"]),
        "total_payment": str(row["total_payment"]),
        "actually_paid": str(paid),
        "platform_name": row["platform__name"] or "",
        "user_email": row["user__email"] or "",
        "user_phone": row["user__mobile"] or "",
        "user_name": f"{row['user__firstname'] or ''} {row['user__lastname'] or ''}".strip(),
        "canceled": bool(row["canceled"]),
        **invoice_fields,
    }


def _build_reservation_search_filter(value: str) -> Q:
    q = (value or "").strip()
    if not q:
        return Q()
    if "@" in q:
        return Q(user__email__icontains=q)
    digits = "".join(character for character in q if character.isdigit())
    if digits and len(digits) >= 3 and (q.startswith("+") or q.replace(" ", "").replace("-", "").isdigit()):
        phone_filter = Q(user__mobile__icontains=digits)
        if q.isdigit():
            phone_filter |= Q(id=int(q)) | Q(ota_reservation_id__istartswith=q)
        return phone_filter
    if q.isdigit():
        return Q(id=int(q)) | Q(ota_reservation_id__istartswith=q)
    if len(q) < 2:
        return Q(pk__in=[])
    base_filter = (
        Q(ota_reservation_id__istartswith=q)
        | Q(user__email__istartswith=q)
        | Q(user__firstname__istartswith=q)
        | Q(user__lastname__istartswith=q)
        | Q(room__room_name__istartswith=q)
        | Q(room__room_number__istartswith=q)
        | Q(platform__name__istartswith=q)
    )
    name_parts = [part for part in q.split() if part]
    if len(name_parts) > 1:
        full_name_filter = Q()
        for part in name_parts:
            full_name_filter &= Q(user__firstname__istartswith=part) | Q(user__lastname__istartswith=part)
        base_filter |= full_name_filter
    return base_filter


def list_reservations(
    *,
    q: str = "",
    email: str = "",
    phone: str = "",
    reservation_id: str = "",
    status: str = "available",
    ordering: str = "latest",
    page: int = 1,
    limit: int = 20,
    current_stay_only: bool = True,
    desk_date: str | None = None,
    stay_date_from: date | str | None = None,
    stay_date_to: date | str | None = None,
    balance_due_only: bool = False,
) -> dict[str, Any]:
    qs = Reservation.objects.select_related("user", "room", "platform")
    range_from = parse_optional_date(stay_date_from)
    range_to = parse_optional_date(stay_date_to)
    use_stay_range = range_from is not None and range_to is not None
    if use_stay_range:
        qs = qs.filter(check_in__lte=range_to, check_out__gte=range_from)
    elif current_stay_only:
        qs = filter_current_stay(qs, desk_date=desk_date)
    if q:
        qs = qs.filter(_build_reservation_search_filter(q))
    if email:
        qs = qs.filter(user__email__iexact=email)
    if phone:
        qs = qs.filter(user__mobile__icontains=phone)
    if reservation_id:
        if reservation_id.isdigit():
            qs = qs.filter(Q(id=int(reservation_id)) | Q(ota_reservation_id__iexact=reservation_id))
        else:
            qs = qs.filter(ota_reservation_id__iexact=reservation_id)
    if status == "available":
        qs = qs.filter(canceled=False)
    elif status == "canceled":
        qs = qs.filter(canceled=True)

    if balance_due_only:
        due_ids: list[int] = []
        threshold = Decimal("0.01")
        for row in qs.values("id", "total_payment"):
            rid = int(row["id"])
            total = Decimal(str(row["total_payment"] or 0))
            paid = compute_reservation_paid_egp(rid)
            if paid < total - threshold:
                due_ids.append(rid)
        qs = qs.filter(id__in=due_ids) if due_ids else qs.none()

    ordering_map = {
        "latest": ("-check_in", "-id"),
        "oldest": ("check_in", "id"),
        "guest_asc": ("user__firstname", "user__lastname", "id"),
        "guest_desc": ("-user__firstname", "-user__lastname", "-id"),
        "reservation_desc": ("-id",),
        "reservation_asc": ("id",),
    }
    qs = qs.order_by(*(ordering_map.get(ordering) or ordering_map["latest"]))
    total = qs.count()
    start = (page - 1) * limit
    rows = list(
        qs.values(
            "id",
            "ota_reservation_id",
            "check_in",
            "check_out",
            "total_payment",
            "actually_paid",
            "canceled",
            "room__room_name",
            "room__room_number",
            "platform__name",
            "user__email",
            "user__mobile",
            "user__firstname",
            "user__lastname",
        )[start : start + limit]
    )
    for row in rows:
        row["actually_paid"] = compute_reservation_paid_egp(int(row["id"]))
    meta_map = get_reservation_invoice_meta_map([int(row["id"]) for row in rows])
    results = [reservation_row_dict(row, meta=meta_map.get(int(row["id"]))) for row in rows]
    total_pages = max((total + limit - 1) // limit, 1)
    payload: dict[str, Any] = {
        "count": total,
        "page": page,
        "limit": limit,
        "total_pages": total_pages,
        "results": results,
        "balance_due_only": balance_due_only,
    }
    if use_stay_range:
        payload["filter_mode"] = "stay_range"
        payload["stay_date_from"] = range_from.isoformat()
        payload["stay_date_to"] = range_to.isoformat()
    else:
        payload["filter_mode"] = "current_stay"
    return payload


def format_room_label(*, room_number: str | None, room_name: str | None, room_id: int | None = None) -> str:
    """Display label aligned with Stayline admin picker: ``102 · Standard Double Room``."""
    number = (room_number or "").strip() or (str(room_id) if room_id is not None else "")
    name = (room_name or "").strip()
    if number and name:
        return f"{number} · {name}"
    return number or name or ""


def list_active_rooms(*, q: str = "") -> list[dict[str, Any]]:
    qs = Room.objects.filter(is_available=True).order_by("room_number", "room_name")
    term = (q or "").strip()
    if term:
        qs = qs.filter(Q(room_name__icontains=term) | Q(room_number__icontains=term))
    rows: list[dict[str, Any]] = []
    for row in qs[:80]:
        rate = row.websites_price_per_night
        rows.append(
        {
            "id": row.id,
            "room_name": row.room_name,
            "room_number": row.room_number,
                "label": format_room_label(room_number=row.room_number, room_name=row.room_name, room_id=row.id),
                "websites_price_per_night": str(rate.quantize(TWO_PLACES)) if rate is not None else None,
                "price_per_night": str(rate.quantize(TWO_PLACES)) if rate is not None else None,
            }
        )
    return rows


def list_booking_platforms() -> list[dict[str, Any]]:
    return [
        {"id": row.id, "name": row.name}
        for row in Platform.objects.filter(is_active=True).order_by("name")
    ]


def resolve_walk_in_platform_id(platform_id: int | None = None) -> int:
    """Reception desk reservations always use Walk-in source."""
    if platform_id:
        explicit = Platform.objects.filter(pk=platform_id, is_active=True).first()
        if explicit is not None:
            return int(explicit.id)
    for label in ("Walk-in", "Walk in", "Walk-In"):
        match = Platform.objects.filter(name__iexact=label, is_active=True).first()
        if match is not None:
            return int(match.id)
    fuzzy = Platform.objects.filter(name__icontains="walk", is_active=True).order_by("name").first()
    if fuzzy is not None:
        return int(fuzzy.id)
    raise ValueError("Walk-in booking source is not configured. Add an active 'Walk-in' platform in the database.")


def _guest_user_type() -> UserType | None:
    return (
        UserType.objects.filter(type__iexact="Customer").first()
        or UserType.objects.filter(type__icontains="customer").order_by("id").first()
        or UserType.objects.order_by("id").first()
    )


def _normalize_guest_mobile(phone_country_code: str, phone_number: str) -> str | None:
    """DB check: Mobile IS NULL OR matches ^\\+[0-9]{10,15}$ (see new_schema users_mobile_check)."""
    raw = f"{(phone_country_code or '').strip()}{(phone_number or '').strip()}"
    if not raw:
        return None
    candidate = raw if raw.startswith("+") else f"+{raw.lstrip('+')}"
    candidate = candidate[:20]
    return candidate if E164_MOBILE_RE.match(candidate) else None


def _staff_role_for_user(user: User) -> str:
    profile = UsersProfile.objects.filter(user_id=user.id).first()
    return (profile.role or "").strip().lower() if profile else ""


def integrity_error_message(exc: IntegrityError) -> str:
    raw = str(exc).lower()
    if "users_mobile_check" in raw or ("mobile" in raw and "check" in raw):
        return (
            "Phone must be a full international number (e.g. +201234567890) or leave phone empty. "
            "Country code alone is not valid."
        )
    if "users_email" in raw or ("email" in raw and "unique" in raw):
        return "This email is already registered. Use another email or leave it blank for an auto-generated guest email."
    if "users_username" in raw or ("username" in raw and "unique" in raw):
        return "Could not assign a unique username for this guest. Try a different email or leave email blank."
    if "uniq_reservation_ota_ref" in raw or "ota_reservation" in raw:
        return "Duplicate reservation reference. Please try saving again."
    if "auth_provider" in raw:
        return "Invalid guest account metadata. Contact support if this persists."
    return f"Could not save reservation: {str(exc)[:220]}"


def transaction_integrity_error_message(exc: IntegrityError) -> str:
    raw = str(exc).lower()
    if "reservations_actually_paid_total_check" in raw or (
        "actually_paid" in raw and "total_payment" in raw and "check" in raw
    ):
        return (
            "Payment would exceed the reservation invoice total on the ledger. "
            "Collect only the remaining balance shown, or ask accounting to review hidden or duplicate payments."
        )
    if "payment_reference" in raw and "unique" in raw:
        return "This payment reference is already used. Enter a different reference or leave it blank."
    if "transactions_log_amount_check" in raw:
        return "Payment amount cannot be zero."
    if "transactions_log_status_check" in raw:
        return "Invalid payment status for this transaction."
    return f"Could not save payment: {str(exc)[:220]}"


def create_walk_in_reservation(
    *,
    firstname: str,
    lastname: str,
    phone_country_code: str,
    phone_number: str,
    room_id: int,
    check_in: date,
    check_out: date,
    currency_code: str,
    total_amount: Decimal,
    platform_id: int | None = None,
    guest_email: str | None = None,
    notes: str | None = None,
) -> Reservation:
    if check_out <= check_in:
        raise ValueError("Check-out must be after check-in.")
    if total_amount <= 0:
        raise ValueError("Total amount must be greater than zero.")
    room = Room.objects.filter(pk=room_id, is_available=True).first()
    if room is None:
        raise ValueError("Selected room is not available.")
    code = currency_code.upper().strip()[:10]
    currency = Currency.objects.filter(code=code, is_active=True).first()
    if currency is None:
        raise ValueError("Unknown or inactive currency code.")
    total_egp = (total_amount * Decimal(str(currency.conversion_rate_to_egp))).quantize(
        TWO_PLACES,
        rounding=ROUND_HALF_UP,
    )

    user_type = _guest_user_type()
    if user_type is None:
        raise ValueError("No user type configured in the database.")

    mobile = normalize_user_mobile(_normalize_guest_mobile(phone_country_code, phone_number))
    email = normalize_user_email(guest_email)

    now = timezone.now()
    walk_in_platform_id = resolve_walk_in_platform_id(platform_id)
    platform = Platform.objects.filter(pk=walk_in_platform_id, is_active=True).first()
    if platform is None:
        raise ValueError("Walk-in booking source is not available.")

    note_text = (notes or "").strip() or None
    walk_in_ref = _allocate_walk_in_reference()
    policy_rate = Decimal("1.00")

    with db_transaction.atomic():
        guest = None
        if mobile:
            guest = User.objects.filter(mobile=mobile).first()
        if guest is None and email:
            guest = User.objects.filter(email__iexact=email).first()
        if guest is None:
            staff_role = ""
        else:
            staff_role = _staff_role_for_user(guest)
            if staff_role and staff_role not in ("guest", "customer", ""):
                raise ValueError("This phone or email belongs to a staff account. Use another contact.")

        if guest is None:
            unusable_password = make_password(secrets.token_urlsafe(32))
            guest = User.objects.create(
                firstname=firstname[:100],
                lastname=lastname[:100],
                email=email,
                mobile=mobile,
                user_type=user_type,
                username=(mobile or f"guest{secrets.token_hex(6)}")[:150],
                preferred_language="en",
                is_active=True,
                is_verified=True,
                auth_provider="mobile" if mobile else "guest",
                product_announcement_opt_in=False,
                password=unusable_password,
                last_login=now,
            )
        else:
            guest.firstname = firstname[:100]
            guest.lastname = lastname[:100]
            if mobile:
                guest.mobile = mobile
            guest.user_type = user_type
            guest.save(update_fields=["firstname", "lastname", "mobile", "user_type"])
        reservation = Reservation.objects.create(
            user=guest,
            room=room,
            platform=platform,
            creation_date=now,
            check_in=check_in,
            check_out=check_out,
            notes=note_text,
            total_payment=total_egp,
            actually_paid=Decimal("0.00"),
            confirmed=False,
            canceled=False,
            hold=False,
            cancelation_policy_rate=policy_rate,
            created_at=now,
            updated_at=now,
            ota_source="walk_in",
            ota_reservation_id=walk_in_ref,
        )
        applied_rate = Decimal(str(currency.conversion_rate_to_egp)).quantize(FOUR_PLACES, rounding=ROUND_HALF_UP)
        ReservationInvoiceMeta.objects.update_or_create(
            reservation_id=reservation.id,
            defaults={
                "currency_code": code,
                "invoice_amount": total_amount.quantize(TWO_PLACES, rounding=ROUND_HALF_UP),
                "rate_to_egp": applied_rate,
            },
        )
    return reservation


def hidden_transaction_ids() -> set[int]:
    return set(
        ReceptionistTransactionMeta.objects.filter(is_hidden=True).values_list("transaction_log_id", flat=True)
    )


def cancel_transaction_for_reception_hide(txn: TransactionsLog, *, reason: str) -> bool:
    """Mark a payment cancelled so DB trigger excludes it; keep audit in gateway JSON."""
    status = (txn.transaction_status or "").strip().lower()
    if status in ("failed", "cancelled", "pending"):
        return False

    meta = txn.gateway_response if isinstance(txn.gateway_response, dict) else {}
    hide_meta = meta.get("receptionist_hide") if isinstance(meta.get("receptionist_hide"), dict) else {}
    if not hide_meta.get("original_status"):
        hide_meta["original_status"] = txn.transaction_status
    hide_meta["hidden_at"] = timezone.now().isoformat()
    hide_meta["hidden_reason"] = (reason or "").strip()[:2000]
    meta["receptionist_hide"] = hide_meta
    txn.gateway_response = meta
    txn.transaction_status = "cancelled"
    txn.updated_at = timezone.now()
    txn.save(update_fields=["transaction_status", "gateway_response", "updated_at"])
    return True


def hide_transaction_from_receptionist(*, transaction_log_id: int, reason: str) -> ReceptionistTransactionMeta:
    reason = (reason or "").strip() or "Confirmed by receptionist"
    meta, _ = ReceptionistTransactionMeta.objects.get_or_create(transaction_log_id=transaction_log_id)
    meta.is_hidden = True
    meta.hidden_reason = reason[:2000]
    meta.save(update_fields=["is_hidden", "hidden_reason", "updated_at"])
    txn = TransactionsLog.objects.filter(pk=transaction_log_id).first()
    if txn:
        cancel_transaction_for_reception_hide(txn, reason=reason)
        if txn.reservation_id:
            sync_reservation_actually_paid(txn.reservation_id)
    return meta


def transaction_reference_time(txn: TransactionsLog) -> datetime | None:
    """Use processed time first — matches Payment History UI and legacy rows."""
    return txn.processed_at or txn.creation_date


def receptionist_within_edit_window(txn: TransactionsLog) -> bool:
    ref = transaction_reference_time(txn)
    if ref is None:
        return False
    if timezone.is_naive(ref):
        ref = timezone.make_aware(ref, timezone.get_current_timezone())
    return timezone.now() - ref <= timedelta(minutes=EDIT_WINDOW_MINUTES)


def _parse_range(
    *,
    range_type: str,
    start_date: date | None,
    end_date: date | None,
    desk_date: str | None = None,
) -> tuple[datetime, datetime]:
    today = desk_today(desk_date)
    rt = (range_type or "daily").lower()
    if rt == "custom" and start_date and end_date:
        start = timezone.make_aware(datetime.combine(start_date, datetime.min.time()))
        end = timezone.make_aware(datetime.combine(end_date, datetime.max.time()))
        return start, end
    if rt == "weekly":
        start_d = today - timedelta(days=today.weekday())
        end_d = start_d + timedelta(days=6)
    elif rt == "monthly":
        start_d = today.replace(day=1)
        if today.month == 12:
            end_d = today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
        else:
            end_d = today.replace(month=today.month + 1, day=1) - timedelta(days=1)
    elif rt == "yearly":
        start_d = today.replace(month=1, day=1)
        end_d = today.replace(month=12, day=31)
    else:
        start_d = end_d = today
    start = timezone.make_aware(datetime.combine(start_d, datetime.min.time()))
    end = timezone.make_aware(datetime.combine(end_d, datetime.max.time()))
    return start, end


def payment_collection_stats(
    *,
    range_type: str = "daily",
    start_date: date | None = None,
    end_date: date | None = None,
    receptionist_user_id: int | None = None,
    desk_date: str | None = None,
) -> dict[str, Any]:
    start_dt, end_dt = _parse_range(
        range_type=range_type,
        start_date=start_date,
        end_date=end_date,
        desk_date=desk_date,
    )
    hidden = hidden_transaction_ids()

    qs = TransactionsLog.objects.filter(
        processed_at__gte=start_dt,
        processed_at__lte=end_dt,
        transaction_status__iexact="completed",
    ).exclude(id__in=hidden)
    if receptionist_user_id:
        qs = qs.filter(processed_by=receptionist_user_id)

    cash_by_currency: dict[str, Decimal] = {}
    cash_egp_total = Decimal("0")
    instapay_egp = Decimal("0")
    visa_egp = Decimal("0")
    other_egp_total = Decimal("0")
    other_rows: list[dict[str, str]] = []
    total_egp = Decimal("0")

    currency_totals: dict[str, Decimal] = {}
    currency_counts: dict[str, int] = {}
    method_totals: dict[str, Decimal] = {"Instapay": Decimal("0"), "Visa": Decimal("0"), "Other": Decimal("0")}
    method_counts: dict[str, int] = {"Instapay": 0, "Visa": 0, "Other": 0}
    method_currency_counts: dict[str, dict[str, int]] = {
        "Instapay": {},
        "Visa": {},
        "Other": {},
    }
    egp_collected_raw = Decimal("0")

    for txn in qs.iterator():
        method = normalize_payment_method(txn.payment_method or "")
        amount_egp = transaction_amount_egp(txn)
        code, _rate = read_transaction_currency(txn)
        amount = Decimal(str(txn.amount)).quantize(TWO_PLACES)

        currency_totals[code] = currency_totals.get(code, Decimal("0")) + amount
        currency_counts[code] = currency_counts.get(code, 0) + 1
        if code == "EGP":
            egp_collected_raw += amount

        if method in method_totals:
            method_totals[method] += amount
            method_counts[method] += 1
            method_currency_counts[method][code] = method_currency_counts[method].get(code, 0) + 1

        if method == "Cash":
            cash_by_currency[code] = cash_by_currency.get(code, Decimal("0")) + amount
            cash_egp_total += amount_egp
            total_egp += amount_egp
        elif method == "Instapay":
            instapay_egp += amount
            total_egp += amount_egp
        elif method == "Visa":
            visa_egp += amount
            total_egp += amount_egp
        elif method == "Other":
            other_egp_total += amount_egp
            other_rows.append(
                {
                    "currency": code,
                    "amount": str(amount),
                    "notes": (txn.notes or "")[:200],
                    "amount_egp": str(amount_egp),
                }
            )
            total_egp += amount_egp

    target_qs = filter_current_stay(Reservation.objects.filter(canceled=False), desk_date=desk_date)
    invoiced_total = Decimal("0")
    target_outstanding = Decimal("0")
    egp_paid_on_active_stays = Decimal("0")
    for res in target_qs.only("id", "total_payment", "actually_paid"):
        invoice = Decimal(str(res.total_payment or 0)).quantize(TWO_PLACES)
        paid_egp = compute_reservation_paid_egp(res.id)
        invoiced_total += invoice
        egp_paid_on_active_stays += paid_egp
        remaining = (invoice - paid_egp).quantize(TWO_PLACES)
        if remaining > 0:
            target_outstanding += remaining

    collected = total_egp.quantize(TWO_PLACES)
    egp_collected_raw = egp_collected_raw.quantize(TWO_PLACES)
    if invoiced_total > 0:
        progress_pct = float(min((egp_paid_on_active_stays / invoiced_total) * 100, 100.0))
    elif target_outstanding <= 0:
        progress_pct = 100.0
    else:
        progress_pct = 0.0

    cash_breakdown = [f"{code} {amt}" for code, amt in sorted(cash_by_currency.items())]

    def _dominant_currency(counts: dict[str, int]) -> str:
        if not counts:
            return "EGP"
        if len(counts) > 1:
            return "MIXED"
        return next(iter(counts.keys()))

    currency_buckets = [
        {
            "currency_code": code,
            "total": str(currency_totals[code].quantize(TWO_PLACES)),
            "count": currency_counts[code],
        }
        for code in sorted(currency_totals.keys(), key=lambda c: (c != "EGP", c))
    ]

    method_buckets = {
        name: {
            "total": str(method_totals[name].quantize(TWO_PLACES)),
            "currency_code": _dominant_currency(method_currency_counts[name]),
            "count": method_counts[name],
        }
        for name in ("Instapay", "Visa", "Other")
    }

    return {
        "range_type": range_type,
        "start_date": start_dt.date().isoformat(),
        "end_date": end_dt.date().isoformat(),
        "target_amount": str(target_outstanding.quantize(TWO_PLACES)),
        "invoiced_amount_egp": str(invoiced_total.quantize(TWO_PLACES)),
        "collected_amount_egp": str(collected),
        "progress_percent": round(progress_pct, 2),
        "cash_breakdown": cash_breakdown,
        "cash_by_currency": {k: str(v) for k, v in cash_by_currency.items()},
        "cash_egp_total": str(cash_egp_total.quantize(TWO_PLACES)),
        "instapay_egp": str(instapay_egp.quantize(TWO_PLACES)),
        "visa_egp": str(visa_egp.quantize(TWO_PLACES)),
        "other_egp_total": str(other_egp_total.quantize(TWO_PLACES)),
        "other_rows": other_rows,
        "currency_buckets": currency_buckets,
        "method_buckets": method_buckets,
        "egp_collected_raw": str(egp_collected_raw),
        "egp_paid_on_active_stays": str(egp_paid_on_active_stays.quantize(TWO_PLACES)),
        "transaction_count": qs.count(),
        "active_reservation_count": target_qs.count(),
        "desk_date": desk_today(desk_date).isoformat(),
    }
