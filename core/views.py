"""API views."""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO, StringIO

from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.db import IntegrityError, transaction as db_transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse
from django.utils import timezone
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import ViewSet
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import (
    Currency,
    DetailedTransactionLog,
    PaymentClearance,
    Reservation,
    ReservationInvoiceMeta,
    SecurityAuditLog,
    SubTransaction,
    TransactionsLog,
    User,
    UsersProfile,
    UserType,
)
from core.permissions import (
    IsAccountingHeadOrAbove,
    IsAccountingTeamOrAbove,
    IsAdmin,
    IsCEO,
    IsCEOOrAdmin,
    IsReceptionistOrAbove,
)
from core.serializers import (
    AdminUserCreateSerializer,
    AdminUserUpdateSerializer,
    ColumnConfigSerializer,
    CurrencySerializer,
    CurrencyUpdateSerializer,
    CurrencyWriteSerializer,
    CustomTokenObtainPairSerializer,
    DailyReportSerializer,
    DropdownUserSerializer,
    CEOActionSerializer,
    CEOBulkActionSerializer,
    HeadResubmitToCEOSerializer,
    PaymentClearanceBulkToggleSerializer,
    PaymentClearanceToggleSerializer,
    PaymentDeleteSerializer,
    PaymentTotalsQuerySerializer,
    PaymentUpdateSerializer,
    CreateReservationSerializer,
    HideTransactionSerializer,
    ReceptionistTransactionSerializer,
    ResetPasswordSerializer,
    SplitRowSerializer,
    CustomRoomTotalQuerySerializer,
    TransactionRateSerializer,
    TransactionSplitSerializer,
)
from core import accounting_services, reception_services, services
from core.audit import write_audit
from core.audit_helpers import audit_financial_export
from core.throttles import AuthRefreshThrottle, ExportThrottle, FinancialWritesThrottle, SearchReadMixin, SearchThrottle
from core.ip_block_service import record_ip_login_failure
from core.auth_cookies import attach_jwt_cookies, clear_jwt_cookies
from core.login_security import clear_login_failures, is_account_locked, record_login_failure
from core.user_identity import normalize_user_email, normalize_user_mobile
from core.utils import fail, ok


def _normalized_digits(value: str) -> str:
    return "".join(character for character in value if character.isdigit())


def _build_reservation_search_filter(value: str) -> Q:
    q = (value or "").strip()
    if not q:
        return Q()

    if "@" in q:
        return Q(user__email__icontains=q)

    digits = _normalized_digits(q)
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


class HealthView(APIView):
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        from django.conf import settings as dj_settings
        from django.core.cache import cache
        from django.db import connection

        db_ok = True
        try:
            connection.ensure_connection()
        except Exception:
            db_ok = False

        cache_ok = True
        try:
            cache.set("skyline_health_ping", "1", 10)
            cache_ok = cache.get("skyline_health_ping") == "1"
        except Exception:
            cache_ok = False

        cache_backend = dj_settings.CACHES["default"]["BACKEND"].rsplit(".", 1)[-1]
        healthy = db_ok and cache_ok
        status = "healthy" if healthy else "degraded"
        http_status = 200 if healthy or dj_settings.DEBUG else 503
        return ok(
            {
                "status": status,
                "database": "connected" if db_ok else "error",
                "cache": "ok" if cache_ok else "error",
                "cache_backend": cache_backend,
                "version": getattr(dj_settings, "APP_VERSION", "2.0"),
                "timestamp": timezone.now().isoformat(),
            },
            message="OK" if healthy else "Degraded",
            status=http_status,
        )


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfCookieView(APIView):
    """Ensures csrftoken cookie is set for SPA clients (read by JS from document.cookie)."""

    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def get(self, request: Request) -> Response:
        return ok({"csrf": "cookie"}, message="CSRF cookie set")


class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def post(self, request: Request) -> Response:
        identifier_raw = (
            request.data.get("mobile")
            or request.data.get("identifier")
            or request.data.get("email")
            or request.data.get("username")
            or ""
        ).strip()
        locked, lock_msg = is_account_locked(identifier_raw)
        if locked:
            write_audit(
                action=SecurityAuditLog.ACTION_AUTH_LOCKOUT,
                request=request,
                actor_label=identifier_raw[:254],
                success=False,
                detail="login blocked by lockout policy",
            )
            return fail("locked", lock_msg or "Account temporarily locked.", status=429, details={})

        ser = CustomTokenObtainPairSerializer(data=request.data)
        if not ser.is_valid():
            record_login_failure(identifier_raw)
            record_ip_login_failure(request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR"), request=request)
            write_audit(
                action=SecurityAuditLog.ACTION_AUTH_LOGIN_FAIL,
                request=request,
                actor_label=identifier_raw[:254],
                success=False,
                detail=str(ser.errors),
            )
            return fail("unauthorized", "Incorrect mobile number or password. Please check and try again.", status=401, details=ser.errors)

        clear_login_failures(identifier_raw)
        user = ser.user
        ut = getattr(user, "user_type", None)
        access = ser.validated_data["access"]
        refresh = ser.validated_data["refresh"]

        user_payload = {
            "id": user.id,
            "firstname": user.firstname,
            "lastname": user.lastname,
            "email": user.email or "",
            "mobile": user.mobile or "",
            "role": user.effective_role,
            "user_type": ut.type if ut is not None else None,
        }
        data_out: dict = {"user": user_payload}
        if getattr(settings, "EXPOSE_JWT_IN_LOGIN_JSON", False):
            data_out["access"] = access
            data_out["refresh"] = refresh

        resp = ok(data_out, message="Logged in")
        attach_jwt_cookies(resp, access, refresh)
        write_audit(
            action=SecurityAuditLog.ACTION_AUTH_LOGIN,
            request=request,
            user=user,
            success=True,
            detail="session established",
        )
        return resp


class RefreshView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AuthRefreshThrottle]

    def post(self, request: Request) -> Response:
        payload: dict = dict(request.data) if hasattr(request.data, "keys") else {}
        if not payload.get("refresh"):
            ref = request.COOKIES.get(getattr(settings, "JWT_REFRESH_COOKIE_NAME", "skyline_refresh"))
            if ref:
                payload["refresh"] = ref
        ser = TokenRefreshSerializer(data=payload)
        if not ser.is_valid():
            return fail("unauthorized", "Invalid refresh token.", status=401, details=ser.errors)

        access = ser.validated_data["access"]
        new_refresh = ser.validated_data.get("refresh")
        data_out: dict = {}
        if getattr(settings, "EXPOSE_JWT_IN_LOGIN_JSON", False):
            data_out["access"] = access
            if new_refresh:
                data_out["refresh"] = new_refresh

        resp = ok(data_out, message="Refreshed")
        if new_refresh:
            attach_jwt_cookies(resp, access, new_refresh)
        else:
            attach_jwt_cookies(resp, access, None)
        return resp


class LogoutView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [AnonRateThrottle]

    def post(self, request: Request) -> Response:
        refresh = (request.data.get("refresh") if isinstance(request.data, dict) else None) or request.COOKIES.get(
            getattr(settings, "JWT_REFRESH_COOKIE_NAME", "skyline_refresh")
        )
        if refresh:
            try:
                token = RefreshToken(refresh)
                token.blacklist()
            except Exception:
                pass
        uid = getattr(request.user, "pk", None) if getattr(request.user, "is_authenticated", False) else None
        write_audit(
            action=SecurityAuditLog.ACTION_AUTH_LOGOUT,
            request=request,
            user=request.user if uid else None,
            success=True,
            detail="logout",
        )
        resp = ok(message="Logged out")
        clear_jwt_cookies(resp)
        return resp


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        user = request.user
        ut = getattr(user, "user_type", None)
        return ok(
            {
                "id": user.id,
                "firstname": user.firstname,
                "lastname": user.lastname,
                "email": user.email,
                "mobile": user.mobile,
                "role": user.effective_role,
                "user_type_id": user.user_type_id,
                "user_type": ut.type if ut is not None else None,
                "is_active": user.is_active,
            },
            message="OK",
        )


class ReservationSearchView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def get(self, request: Request) -> Response:
        q = (request.query_params.get("q") or "").strip()
        email = (request.query_params.get("email") or "").strip()
        phone = (request.query_params.get("phone") or "").strip()
        reservation_id = (request.query_params.get("reservation_id") or "").strip()
        status = (request.query_params.get("status") or "all").strip().lower()
        ordering = (request.query_params.get("ordering") or "latest").strip().lower()
        try:
            page = max(int(request.query_params.get("page") or 1), 1)
        except ValueError:
            page = 1

        try:
            limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
        except ValueError:
            limit = 20

        qs = Reservation.objects.select_related("user", "room", "platform")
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

        ordering_map = {
            "latest": ("-check_in", "-id"),
            "oldest": ("check_in", "id"),
            "guest_asc": ("user__firstname", "user__lastname", "id"),
            "guest_desc": ("-user__firstname", "-user__lastname", "-id"),
            "reservation_asc": ("id",),
            "reservation_desc": ("-id",),
        }
        qs = qs.order_by(*(ordering_map.get(ordering) or ordering_map["latest"]))

        total = qs.count()
        start = (page - 1) * limit
        end = start + limit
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
            )[start:end]
        )
        results = [
            {
                "id": row["id"],
                "reservation_id_display": row["ota_reservation_id"] or str(row["id"]),
                "room_name": row["room__room_name"] or "",
                "room_number": row["room__room_number"] or "",
                "check_in": row["check_in"].isoformat(),
                "check_out": row["check_out"].isoformat(),
                "total_payment": str(row["total_payment"]),
                "actually_paid": str(row["actually_paid"]),
                "platform_name": row["platform__name"] or "",
                "user_email": row["user__email"] or "",
                "user_phone": row["user__mobile"] or "",
                "user_name": f"{row['user__firstname'] or ''} {row['user__lastname'] or ''}".strip(),
                "canceled": bool(row["canceled"]),
            }
            for row in rows
        ]
        total_pages = max((total + limit - 1) // limit, 1)
        return ok({"count": total, "page": page, "limit": limit, "total_pages": total_pages, "results": results})


class CurrentStayReservationsView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def get(self, request: Request) -> Response:
        q = (request.query_params.get("q") or "").strip()
        email = (request.query_params.get("email") or "").strip()
        phone = (request.query_params.get("phone") or "").strip()
        reservation_id = (request.query_params.get("reservation_id") or "").strip()
        status = (request.query_params.get("status") or "available").strip().lower()
        ordering = (request.query_params.get("ordering") or "latest").strip().lower()
        try:
            page = max(int(request.query_params.get("page") or 1), 1)
        except ValueError:
            page = 1
        try:
            limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
        except ValueError:
            limit = 20
        desk_date = (request.query_params.get("desk_date") or "").strip() or None
        stay_date_from = (request.query_params.get("stay_date_from") or "").strip() or None
        stay_date_to = (request.query_params.get("stay_date_to") or "").strip() or None
        balance_due_only = (request.query_params.get("balance_due_only") or "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        has_stay_range = bool(stay_date_from and stay_date_to)
        payload = reception_services.list_reservations(
            q=q,
            email=email,
            phone=phone,
            reservation_id=reservation_id,
            status=status,
            ordering=ordering,
            page=page,
            limit=limit,
            current_stay_only=not has_stay_range,
            desk_date=desk_date,
            stay_date_from=stay_date_from,
            stay_date_to=stay_date_to,
            balance_due_only=balance_due_only,
        )
        payload["desk_date"] = reception_services.desk_today(desk_date).isoformat()
        return ok(payload)


class CreateReservationView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def post(self, request: Request) -> Response:
        ser = CreateReservationSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        data = ser.validated_data
        try:
            reservation = reception_services.create_walk_in_reservation(
                firstname=str(data["firstname"]),
                lastname=str(data["lastname"]),
                phone_country_code=str(data.get("phone_country_code") or ""),
                phone_number=str(data.get("phone_number") or ""),
                room_id=int(data["room_id"]),
                check_in=data["check_in"],
                check_out=data["check_out"],
                currency_code=str(data["currency"]),
                total_amount=Decimal(str(data["total_amount"])),
                platform_id=data.get("platform_id"),
                guest_email=str(data.get("guest_email") or "").strip() or None,
                notes=str(data.get("notes") or "").strip() or None,
            )
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        except IntegrityError as exc:
            return fail(
                "validation_error",
                reception_services.integrity_error_message(exc),
                status=400,
                details={"detail": str(exc)[:300]} if settings.DEBUG else {},
            )
        reservation = Reservation.objects.select_related("user", "room", "platform").get(pk=reservation.pk)
        meta = ReservationInvoiceMeta.objects.filter(reservation_id=reservation.id).first()
        return ok(
            reception_services.serialize_reservation_instance(reservation, meta=meta),
            message="Reservation created successfully.",
            status=201,
        )


class RoomDropdownView(SearchReadMixin, APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def get(self, request: Request) -> Response:
        q = (request.query_params.get("q") or request.query_params.get("search") or "").strip()
        return ok(reception_services.list_active_rooms(q=q))


class PlatformDropdownView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def get(self, request: Request) -> Response:
        return ok(reception_services.list_booking_platforms())


class PaymentCollectionStatsView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def get(self, request: Request) -> Response:
        range_type = (request.query_params.get("range_type") or "daily").strip().lower()
        start_raw = (request.query_params.get("start_date") or "").strip()
        end_raw = (request.query_params.get("end_date") or "").strip()
        start_date = end_date = None
        if start_raw:
            try:
                start_date = date.fromisoformat(start_raw)
            except ValueError:
                return fail("validation_error", "Invalid start_date.", status=400)
        if end_raw:
            try:
                end_date = date.fromisoformat(end_raw)
            except ValueError:
                return fail("validation_error", "Invalid end_date.", status=400)
        receptionist_id = request.user.id if request.user.effective_role == "receptionist" else None
        head_id = request.query_params.get("receptionist_id")
        if head_id and request.user.effective_role in ("accounting_team", "accounting_head", "admin"):
            try:
                receptionist_id = int(head_id)
            except ValueError:
                pass
        desk_date = (request.query_params.get("desk_date") or "").strip() or None
        stats = reception_services.payment_collection_stats(
            range_type=range_type,
            start_date=start_date,
            end_date=end_date,
            receptionist_user_id=receptionist_id,
            desk_date=desk_date,
        )
        return ok(stats)


class HideTransactionView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def patch(self, request: Request, transaction_id: int) -> Response:
        try:
            txn = TransactionsLog.objects.select_related("reservation", "transaction_type").get(pk=transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Payment transaction not found.", status=404)
        if request.user.effective_role == "receptionist":
            actor_email = (request.user.email or "").strip().lower()
            created_by = (txn.created_by or "").strip().lower()
            if txn.processed_by != request.user.id and actor_email != created_by:
                return fail("forbidden", "You cannot hide this payment.", status=403)
            if not reception_services.receptionist_within_edit_window(txn):
                return fail("forbidden", "Payments can only be hidden within 30 minutes of creation.", status=403)
        ser = HideTransactionSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            reception_services.hide_transaction_from_receptionist(
                transaction_log_id=txn.id,
                reason=ser.validated_data["reason"],
            )
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        detail = services.serialize_transaction_detail(txn)
        detail.update(reception_services.enrich_payment_row(txn, actor_role=request.user.effective_role, hidden_ids={txn.id}))
        return ok(detail, message="Payment hidden from receptionist view.")


class ReceptionistTransactionCreateView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def post(self, request: Request) -> Response:
        ser = ReceptionistTransactionSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        data = ser.validated_data
        reason = str(data.get("reason") or "").strip()
        if request.user.effective_role == "accounting_head" and len(reason) < 10:
            return fail("validation_error", "Accounting Head must provide a create reason of at least 10 characters.", status=400)
        try:
            txn = services.create_receptionist_transaction(
                user=request.user,
                reservation_id=int(data["reservation_id"]),
                transaction_type=str(data["transaction_type"]),
                currency_code=str(data["currency_code"]),
                currency_rate=(Decimal(str(data["currency_rate"])) if data.get("currency_rate") is not None else None),
                amount=Decimal(str(data["amount"])),
                payment_reference=str(data.get("payment_reference") or ""),
                notes=str(data.get("notes") or ""),
                idempotency_key=(str(data.get("idempotency_key") or "").strip() or None),
            )
        except Reservation.DoesNotExist:
            return fail("not_found", "Reservation not found.", status=404)
        except ValueError as e:
            return fail("validation_error", str(e), status=400)
        except IntegrityError as exc:
            return fail(
                "validation_error",
                reception_services.transaction_integrity_error_message(exc),
                status=400,
                details={"detail": str(exc)[:300]} if settings.DEBUG else {},
            )
        clearance = services.ensure_payment_clearances([txn]).get(txn.id)
        if clearance and reason:
            services.append_clearance_history(
                clearance,
                actor=request.user,
                action="payment_create",
                previous_status=clearance.clearance_status,
                next_status=clearance.clearance_status,
                reason=reason,
            )
            clearance.save(update_fields=["history", "updated_at"])
        return ok(
            {"transaction_id": txn.id, "transaction": {"id": txn.id, "processed_at": txn.processed_at.isoformat()}},
            message="Transaction recorded successfully",
            status=201,
        )


class TransactionListView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        qs = TransactionsLog.objects.select_related("reservation", "transaction_type").order_by("-processed_at", "-id")
        search = (request.query_params.get("q") or request.query_params.get("search") or "").strip()
        if search:
            search_filter = (
                Q(payment_method__icontains=search)
                | Q(transaction_status__icontains=search)
                | Q(created_by__icontains=search)
                | Q(payment_reference__icontains=search)
            )
            if search.isdigit():
                search_filter |= Q(id=int(search)) | Q(reservation_id=int(search))
            qs = qs.filter(search_filter)
        rid = request.query_params.get("reservation_id")
        if rid and rid.isdigit():
            qs = qs.filter(reservation_id=int(rid))
        dfrom = request.query_params.get("date_from")
        dto = request.query_params.get("date_to")
        if dfrom:
            try:
                df = datetime.fromisoformat(dfrom).date()
                qs = qs.filter(processed_at__date__gte=df)
            except ValueError:
                pass
        if dto:
            try:
                dt = datetime.fromisoformat(dto).date()
                qs = qs.filter(processed_at__date__lte=dt)
            except ValueError:
                pass
        method = (request.query_params.get("method") or "").strip()
        if method:
            qs = qs.filter(payment_method__iexact=method)
        transaction_status = (request.query_params.get("status") or "").strip()
        if transaction_status:
            qs = qs.filter(transaction_status__iexact=transaction_status)
        amount_min = (request.query_params.get("amount_min") or "").strip()
        if amount_min:
            try:
                qs = qs.filter(amount__gte=Decimal(amount_min))
            except (ArithmeticError, ValueError):
                pass
        amount_max = (request.query_params.get("amount_max") or "").strip()
        if amount_max:
            try:
                qs = qs.filter(amount__lte=Decimal(amount_max))
            except (ArithmeticError, ValueError):
                pass
        team_approval = (request.query_params.get("team_approval") or "").strip().lower()
        if team_approval == "approved":
            qs = qs.filter(clearance_records__clearance_status__in=[PaymentClearance.APPROVED_TEAM, PaymentClearance.APPROVED_HEAD])
        elif team_approval in ("not_approved", "pending"):
            qs = qs.filter(
                Q(clearance_records__isnull=True)
                | Q(clearance_records__clearance_status__in=[PaymentClearance.PENDING_TEAM, PaymentClearance.REJECTED])
            )
        head_approval = (request.query_params.get("head_approval") or "").strip().lower()
        if head_approval == "approved":
            qs = qs.filter(clearance_records__clearance_status=PaymentClearance.APPROVED_HEAD)
        elif head_approval in ("not_approved", "pending"):
            qs = qs.exclude(clearance_records__clearance_status=PaymentClearance.APPROVED_HEAD)
        approval_from = request.query_params.get("approval_date_from")
        approval_to = request.query_params.get("approval_date_to")
        if approval_from:
            try:
                approval_date = datetime.fromisoformat(approval_from).date()
                qs = qs.filter(Q(clearance_records__cleared_at__date__gte=approval_date) | Q(clearance_records__head_received_at__date__gte=approval_date))
            except ValueError:
                pass
        if approval_to:
            try:
                approval_date = datetime.fromisoformat(approval_to).date()
                qs = qs.filter(Q(clearance_records__cleared_at__date__lte=approval_date) | Q(clearance_records__head_received_at__date__lte=approval_date))
            except ValueError:
                pass
        ordering = (request.query_params.get("ordering") or "processed_desc").strip().lower()
        ordering_map = {
            "processed_desc": ("-processed_at", "-id"),
            "processed_asc": ("processed_at", "id"),
            "amount_desc": ("-amount", "-id"),
            "amount_asc": ("amount", "id"),
            "reservation_desc": ("-reservation_id", "-id"),
            "reservation_asc": ("reservation_id", "id"),
            "status_asc": ("transaction_status", "-processed_at"),
            "status_desc": ("-transaction_status", "-processed_at"),
            "method_asc": ("payment_method", "-processed_at"),
            "method_desc": ("-payment_method", "-processed_at"),
        }
        qs = qs.order_by(*(ordering_map.get(ordering) or ordering_map["processed_desc"])).distinct()
        page = max(int(request.query_params.get("page") or 1), 1)
        limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
        start = (page - 1) * limit
        end = start + limit
        total = qs.count()
        total_pages = max((total + limit - 1) // limit, 1)
        transactions = list(qs[start:end])
        clearance_map = services.ensure_payment_clearances(transactions)
        rows = []
        for t in transactions:
            currency_fields = reception_services.transaction_currency_api_fields(t)
            clearance = clearance_map.get(t.id)
            rows.append(
                {
                    "id": t.id,
                    "reservation_id": t.reservation_id,
                    "amount": str(t.amount),
                    "currency_code": currency_fields["currency_code"],
                    "currency_rate": currency_fields["currency_rate"],
                    "transaction_type": t.transaction_type.type if t.transaction_type_id else None,
                    "payment_method": t.payment_method,
                    "payment_reference": t.payment_reference,
                    "transaction_status": t.transaction_status,
                    "processed_at": t.processed_at.isoformat() if t.processed_at else None,
                    "created_by": t.created_by,
                    "processed_by": t.processed_by,
                    "notes": t.notes or "",
                    "clearance": services.serialize_payment_clearance_row(t, clearance)["clearance"] if clearance else None,
                }
            )
        return ok({"count": total, "page": page, "limit": limit, "total_pages": total_pages, "results": rows})


class DeletedTransactionListView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        try:
            page = max(int(request.query_params.get("page") or 1), 1)
        except (TypeError, ValueError):
            page = 1
        try:
            limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
        except (TypeError, ValueError):
            limit = 20

        filters: dict[str, object] = {
            "search": (request.query_params.get("q") or request.query_params.get("search") or "").strip(),
            "reservation_id": (request.query_params.get("reservation_id") or "").strip(),
            "method": (request.query_params.get("method") or "").strip(),
        }
        for key in ("date_from", "date_to"):
            raw = (request.query_params.get(key) or "").strip()
            if not raw:
                continue
            try:
                filters[key] = datetime.fromisoformat(raw).date()
            except ValueError:
                return fail("validation_error", f"{key.replace('_', ' ').title()} is invalid.", status=400)
        return ok(services.list_deleted_transactions(filters=filters, page=page, limit=limit))


class PaymentTransactionDetailView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def get_object(self, transaction_id: int) -> TransactionsLog:
        return TransactionsLog.objects.select_related("reservation", "transaction_type").get(pk=transaction_id)

    def _can_view(self, request: Request, txn: TransactionsLog) -> bool:
        role = request.user.effective_role
        if role in ("accounting_team", "accounting_head", "admin"):
            return True
        actor_email = (request.user.email or "").strip().lower()
        created_by = (txn.created_by or "").strip().lower()
        return txn.processed_by == request.user.id or (actor_email and actor_email == created_by)

    def get(self, request: Request, transaction_id: int) -> Response:
        try:
            txn = self.get_object(transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Payment transaction not found.", status=404)
        if not self._can_view(request, txn):
            return fail("forbidden", "You cannot view this payment.", status=403)
        return ok(services.serialize_transaction_detail(txn))

    def patch(self, request: Request, transaction_id: int) -> Response:
        try:
            txn = self.get_object(transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Payment transaction not found.", status=404)
        role = request.user.effective_role
        if role in ("accounting_team", "accounting_head") and not accounting_services.accounting_within_edit_window(txn):
            return fail("forbidden", "Edit/Delete expired. Contact Admin.", status=403)
        ser = PaymentUpdateSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            updated = services.update_payment_transaction(txn=txn, actor=request.user, values=ser.validated_data)
        except PermissionError as exc:
            return fail("forbidden", str(exc), status=403)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        return ok(services.serialize_transaction_detail(updated), message="Payment updated with audit reason.")

    def delete(self, request: Request, transaction_id: int) -> Response:
        try:
            txn = self.get_object(transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Payment transaction not found.", status=404)
        role = request.user.effective_role
        if role in ("accounting_team", "accounting_head") and not accounting_services.accounting_within_edit_window(txn):
            return fail("forbidden", "Edit/Delete expired. Contact Admin.", status=403)
        ser = PaymentDeleteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            deleted = services.delete_payment_transaction(txn=txn, actor=request.user, reason=ser.validated_data["reason"])
        except PermissionError as exc:
            return fail("forbidden", str(exc), status=403)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        return ok(services.serialize_transaction_detail(deleted), message="Payment deleted with audit reason.")


class MyTransactionsView(APIView):
    permission_classes = [IsAuthenticated, IsReceptionistOrAbove]

    def get(self, request: Request) -> Response:
        uid = request.user.id
        email = (getattr(request.user, "email", None) or "").strip()
        status_filter = (request.query_params.get("status") or "").strip()
        method_filter = (request.query_params.get("method") or "").strip()
        reservation_id = (request.query_params.get("reservation_id") or "").strip()
        ordering = (request.query_params.get("ordering") or "processed_desc").strip().lower()
        try:
            page = max(int(request.query_params.get("page") or 1), 1)
        except ValueError:
            page = 1
        try:
            limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
        except ValueError:
            limit = 20

        role = request.user.effective_role
        hidden = reception_services.hidden_transaction_ids()
        qs = (
            TransactionsLog.objects.filter(Q(processed_by=uid) | Q(created_by=email))
            .select_related("reservation", "reservation__room", "transaction_type")
        )
        if role == "receptionist":
            qs = qs.exclude(id__in=hidden)
        if reservation_id.isdigit():
            qs = qs.filter(reservation_id=int(reservation_id))
        if status_filter:
            qs = qs.filter(transaction_status__iexact=status_filter)
        if method_filter:
            qs = qs.filter(payment_method__iexact=method_filter)

        dfrom = request.query_params.get("date_from")
        dto = request.query_params.get("date_to")
        if dfrom:
            try:
                qs = qs.filter(processed_at__date__gte=datetime.fromisoformat(dfrom).date())
            except ValueError:
                pass
        if dto:
            try:
                qs = qs.filter(processed_at__date__lte=datetime.fromisoformat(dto).date())
            except ValueError:
                pass

        ordering_map = {
            "processed_desc": ("-processed_at", "-id"),
            "processed_asc": ("processed_at", "id"),
            "amount_desc": ("-amount", "-id"),
            "amount_asc": ("amount", "id"),
            "reservation_desc": ("-reservation_id", "-id"),
            "reservation_asc": ("reservation_id", "id"),
            "status_asc": ("transaction_status", "-processed_at"),
            "status_desc": ("-transaction_status", "-processed_at"),
            "method_asc": ("payment_method", "-processed_at"),
            "method_desc": ("-payment_method", "-processed_at"),
        }
        qs = qs.order_by(*(ordering_map.get(ordering) or ordering_map["processed_desc"]))
        total = qs.count()
        start = (page - 1) * limit
        end = start + limit
        transactions = list(qs[start:end])
        clearance_map = services.ensure_payment_clearances(transactions)
        rows = []
        for t in transactions:
            currency_fields = reception_services.transaction_currency_api_fields(t)
            clearance = clearance_map.get(t.id)
            row = {
                "id": t.id,
                "reservation_id": t.reservation_id,
                "amount": str(t.amount),
                "currency_code": currency_fields["currency_code"],
                "currency_rate": currency_fields["currency_rate"],
                "payment_method": t.payment_method,
                "transaction_type": t.transaction_type.type if t.transaction_type_id else None,
                "processed_at": t.processed_at.isoformat() if t.processed_at else None,
                "transaction_status": t.transaction_status,
                "notes": t.notes or "",
                "clearance": services.serialize_payment_clearance_row(t, clearance)["clearance"] if clearance else None,
            }
            row.update(reception_services.enrich_payment_row(t, actor_role=role, hidden_ids=hidden))
            rows.append(row)
        total_pages = max((total + limit - 1) // limit, 1)
        return ok({"count": total, "page": page, "limit": limit, "total_pages": total_pages, "results": rows})


class ReceptionistDropdownView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        users = User.objects.filter(is_active=True, profile__role__iexact="receptionist").order_by("firstname", "lastname", "email")
        return ok(DropdownUserSerializer(users, many=True).data)


class AccountingTeamDropdownView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        users = User.objects.filter(is_active=True, profile__role__iexact="accounting_team").order_by("firstname", "lastname", "email")
        return ok(DropdownUserSerializer(users, many=True).data)


def _payment_clearance_queryset(request: Request):
    role = request.user.effective_role
    qs = (
        TransactionsLog.objects.select_related(
            "transaction_type",
            "reservation",
            "reservation__room",
            "reservation__user",
            "reservation__platform",
            "accounting_rate",
        )
        .order_by("-processed_at", "-id")
    )

    hidden = reception_services.hidden_transaction_ids()
    if hidden:
        qs = qs.exclude(id__in=hidden)
    qs = qs.exclude(transaction_status__in=["cancelled", "failed"])

    search = (request.query_params.get("q") or request.query_params.get("search") or "").strip()
    if search:
        search_filter = (
            Q(payment_method__icontains=search)
            | Q(transaction_status__icontains=search)
            | Q(created_by__icontains=search)
            | Q(payment_reference__icontains=search)
            | Q(transaction_type__type__icontains=search)
            | Q(reservation__ota_source__icontains=search)
            | Q(reservation__ota_reservation_id__icontains=search)
            | Q(reservation__user__firstname__icontains=search)
            | Q(reservation__user__lastname__icontains=search)
            | Q(reservation__user__email__icontains=search)
            | Q(reservation__user__mobile__icontains=search)
            | Q(reservation__room__room_number__icontains=search)
            | Q(reservation__room__room_name__icontains=search)
            | Q(reservation__platform__name__icontains=search)
            | Q(clearance_records__payer_name__icontains=search)
            | Q(clearance_records__payee_name__icontains=search)
            | Q(clearance_records__head_received_from_name__icontains=search)
        )
        if search.isdigit():
            search_filter |= Q(id=int(search)) | Q(reservation_id=int(search))
        qs = qs.filter(search_filter)

    date_from = request.query_params.get("date_from")
    date_to = request.query_params.get("date_to")
    if date_from:
        try:
            qs = qs.filter(processed_at__date__gte=datetime.fromisoformat(date_from).date())
        except ValueError:
            pass
    if date_to:
        try:
            qs = qs.filter(processed_at__date__lte=datetime.fromisoformat(date_to).date())
        except ValueError:
            pass

    reservation_id = (request.query_params.get("reservation_id") or "").strip()
    if reservation_id.isdigit():
        qs = qs.filter(reservation_id=int(reservation_id))

    transaction_status = (request.query_params.get("status") or "").strip()
    if transaction_status:
        qs = qs.filter(transaction_status__iexact=transaction_status)

    method = (request.query_params.get("method") or request.query_params.get("transaction_type") or "").strip()
    if method:
        qs = qs.filter(payment_method__iexact=method)

    amount_min = (request.query_params.get("amount_min") or "").strip()
    if amount_min:
        try:
            qs = qs.filter(amount__gte=Decimal(amount_min))
        except (ArithmeticError, ValueError):
            pass
    amount_max = (request.query_params.get("amount_max") or "").strip()
    if amount_max:
        try:
            qs = qs.filter(amount__lte=Decimal(amount_max))
        except (ArithmeticError, ValueError):
            pass

    cleared_by = (request.query_params.get("cleared_by") or "").strip()
    if cleared_by.isdigit():
        qs = qs.filter(Q(clearance_records__cleared_by_team_id=int(cleared_by)) | Q(clearance_records__cleared_by_head_id=int(cleared_by)))

    workflow_queues: dict[str, list[str]] = {
        "team_pending": [PaymentClearance.PENDING_TEAM, PaymentClearance.REJECTED],
        "head_pending": [PaymentClearance.APPROVED_TEAM],
        "ceo_returns": [PaymentClearance.RETURNED_TO_HEAD, PaymentClearance.CEO_REJECTED],
        "sent_to_ceo": [PaymentClearance.APPROVED_HEAD, PaymentClearance.CEO_APPROVED],
    }
    queue = (request.query_params.get("queue") or "").strip().lower()
    if not queue:
        if role == "accounting_team":
            queue = "team_pending"
        elif role == "accounting_head":
            queue = "head_pending"

    if queue == "all":
        pass
    elif queue in workflow_queues:
        qs = qs.filter(clearance_records__clearance_status__in=workflow_queues[queue])
        if queue == "head_pending":
            qs = qs.filter(
                clearance_records__cleared_by_team_id__isnull=False,
                clearance_records__cleared_at__isnull=False,
            )
    else:
        team_approval = (request.query_params.get("team_approval") or "").strip().lower()
        if team_approval == "approved":
            qs = qs.filter(clearance_records__clearance_status__in=[PaymentClearance.APPROVED_TEAM, PaymentClearance.APPROVED_HEAD])
        elif team_approval in ("not_approved", "pending"):
            qs = qs.filter(
                Q(clearance_records__isnull=True)
                | Q(clearance_records__clearance_status__in=[PaymentClearance.PENDING_TEAM, PaymentClearance.REJECTED])
            )

        head_approval = (request.query_params.get("head_approval") or "").strip().lower()
        if head_approval == "approved":
            qs = qs.filter(clearance_records__clearance_status=PaymentClearance.APPROVED_HEAD)
        elif head_approval in ("not_approved", "pending"):
            qs = qs.exclude(clearance_records__clearance_status=PaymentClearance.APPROVED_HEAD)

    approval_from = request.query_params.get("approval_date_from")
    approval_to = request.query_params.get("approval_date_to")
    if approval_from:
        try:
            approval_date = datetime.fromisoformat(approval_from).date()
            qs = qs.filter(Q(clearance_records__cleared_at__date__gte=approval_date) | Q(clearance_records__head_received_at__date__gte=approval_date))
        except ValueError:
            pass
    if approval_to:
        try:
            approval_date = datetime.fromisoformat(approval_to).date()
            qs = qs.filter(Q(clearance_records__cleared_at__date__lte=approval_date) | Q(clearance_records__head_received_at__date__lte=approval_date))
        except ValueError:
            pass

    clearance_status = (request.query_params.get("clearance_status") or "").strip()
    if queue not in workflow_queues and clearance_status:
        if clearance_status == PaymentClearance.PENDING_TEAM:
            qs = qs.filter(Q(clearance_records__clearance_status=clearance_status) | Q(clearance_records__isnull=True))
        else:
            qs = qs.filter(clearance_records__clearance_status=clearance_status)

    ordering = (request.query_params.get("ordering") or "processed_desc").strip().lower()
    ordering_map = {
        "processed_desc": ("-processed_at", "-id"),
        "processed_asc": ("processed_at", "id"),
        "transaction_desc": ("-id",),
        "transaction_asc": ("id",),
        "amount_desc": ("-amount", "-id"),
        "amount_asc": ("amount", "id"),
        "reservation_desc": ("-reservation_id", "-id"),
        "reservation_asc": ("reservation_id", "id"),
        "room_desc": ("-reservation__room__room_number", "-id"),
        "room_asc": ("reservation__room__room_number", "id"),
        "check_in_desc": ("-reservation__check_in", "-id"),
        "check_in_asc": ("reservation__check_in", "id"),
        "check_out_desc": ("-reservation__check_out", "-id"),
        "check_out_asc": ("reservation__check_out", "id"),
        "method_asc": ("payment_method", "-processed_at"),
        "method_desc": ("-payment_method", "-processed_at"),
        "currency_asc": ("payment_method", "-processed_at"),
        "currency_desc": ("-payment_method", "-processed_at"),
        "status_asc": ("transaction_status", "-processed_at"),
        "status_desc": ("-transaction_status", "-processed_at"),
        "completion_asc": ("transaction_status", "-processed_at"),
        "completion_desc": ("-transaction_status", "-processed_at"),
        "paid_asc": ("reservation__actually_paid", "-processed_at"),
        "paid_desc": ("-reservation__actually_paid", "-processed_at"),
    }
    return qs.order_by(*(ordering_map.get(ordering) or ordering_map["processed_desc"])).distinct()


CLEARANCE_EXPORT_COLUMNS = {
    "clearance": "Clearance Status",
    "transaction": "Transaction",
    "reservation": "Reservation",
    "method": "Method",
    "amount": "Amount",
    "currency": "Currency",
    "rate": "Rate",
    "status": "Payment Status",
    "processed": "Processed",
    "payer": "Payer",
    "payee": "Payee",
    "cleared_at": "Cleared At",
    "team_user": "Team User ID",
    "head_user": "Head User ID",
    "head_received_from": "Head Received From",
    "head_received_at": "Head Received At",
    "reason": "Last Reversal Reason",
    "audit": "Audit History",
}


def _clearance_export_value(row: dict, column: str) -> str:
    clearance = row["clearance"]
    if column == "clearance":
        return str(clearance.get("clearance_status") or "")
    if column == "transaction":
        return str(row["transaction_id"])
    if column == "reservation":
        return str(row["reservation_id"])
    if column == "method":
        return str(row.get("payment_method") or "")
    if column == "amount":
        return str(row.get("amount") or "")
    if column == "currency":
        return str(row.get("currency_code") or "EGP")
    if column == "rate":
        return str(row.get("currency_rate") or "")
    if column == "status":
        return str(row.get("transaction_status") or "")
    if column == "processed":
        return str(row.get("processed_at") or "")
    if column == "payer":
        return str(clearance.get("payer_name") or "")
    if column == "payee":
        return str(clearance.get("payee_name") or "")
    if column == "cleared_at":
        return str(clearance.get("cleared_at") or "")
    if column == "team_user":
        return str(clearance.get("cleared_by_team_id") or "")
    if column == "head_user":
        return str(clearance.get("cleared_by_head_id") or "")
    if column == "head_received_from":
        return str(clearance.get("head_received_from_name") or "")
    if column == "head_received_at":
        return str(clearance.get("head_received_at") or "")
    if column == "reason":
        return str(clearance.get("uncheck_reason") or "")
    if column == "audit":
        return json.dumps(clearance.get("history") or [], ensure_ascii=False)
    return ""


class PaymentClearanceListView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        qs = _payment_clearance_queryset(request)

        try:
            page = max(int(request.query_params.get("page") or 1), 1)
        except ValueError:
            page = 1
        try:
            limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
        except ValueError:
            limit = 20

        total = qs.count()
        start = (page - 1) * limit
        end = start + limit
        transactions = list(qs[start:end])
        clearance_map = services.ensure_payment_clearances(transactions)
        rows = [
            accounting_services.serialize_clearance_for_team(txn, clearance_map[txn.id])
            for txn in transactions
            if txn.id in clearance_map
        ]
        total_pages = max((total + limit - 1) // limit, 1)
        return ok({"count": total, "page": page, "limit": limit, "total_pages": total_pages, "results": rows})


class PaymentClearanceToggleView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def patch(self, request: Request, clearance_id: int) -> Response:
        ser = PaymentClearanceToggleSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        data = ser.validated_data
        try:
            clearance_row = PaymentClearance.objects.select_related("transaction_log").get(pk=clearance_id)
        except PaymentClearance.DoesNotExist:
            return fail("not_found", "Payment clearance row not found.", status=404)
        txn = clearance_row.transaction_log
        if str(data["action"]) == "check" and request.user.effective_role == "accounting_team":
            try:
                accounting_services.validate_team_approve_clearance(txn)
            except ValueError as exc:
                return fail("validation_error", str(exc), status=400)
        try:
            clearance = services.toggle_payment_clearance(
                clearance_id=clearance_id,
                actor=request.user,
                action=str(data["action"]),
                payer_id=data.get("payer_id"),
                payee_id=data.get("payee_id"),
                reason=str(data.get("reason") or ""),
                approval_date=data.get("approval_date"),
            )
        except PaymentClearance.DoesNotExist:
            return fail("not_found", "Payment clearance row not found.", status=404)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        txn = clearance.transaction_log
        if data["action"] == "check" and clearance.clearance_status == PaymentClearance.APPROVED_TEAM:
            accounting_services.sync_subtransaction_clearance_status(
                transaction_log_id=txn.id,
                team_approved=True,
            )
        elif data["action"] == "uncheck" and clearance.clearance_status in (
            PaymentClearance.PENDING_TEAM,
            PaymentClearance.REJECTED,
        ):
            accounting_services.sync_subtransaction_clearance_status(
                transaction_log_id=txn.id,
                team_approved=False,
            )
        return ok(
            {
                "clearance": accounting_services.serialize_clearance_for_team(txn, clearance)["clearance"],
                "row": accounting_services.serialize_clearance_for_team(txn, clearance),
            },
            message="Payment clearance updated successfully",
        )


class PaymentClearanceBulkToggleView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def patch(self, request: Request) -> Response:
        ser = PaymentClearanceBulkToggleSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        data = ser.validated_data
        updated: list[dict] = []
        errors: list[dict] = []
        seen_ids = list(dict.fromkeys(data["clearance_ids"]))
        for clearance_id in seen_ids:
            try:
                if str(data["action"]) == "check" and request.user.effective_role == "accounting_team":
                    pre = PaymentClearance.objects.select_related("transaction_log").get(pk=clearance_id)
                    accounting_services.validate_team_approve_clearance(pre.transaction_log)
                clearance = services.toggle_payment_clearance(
                    clearance_id=clearance_id,
                    actor=request.user,
                    action=str(data["action"]),
                    payer_id=data.get("payer_id"),
                    payee_id=data.get("payee_id"),
                    reason=data.get("reason") or "",
                )
                updated.append(services.serialize_payment_clearance_row(clearance.transaction_log, clearance)["clearance"])
            except PaymentClearance.DoesNotExist:
                errors.append({"id": clearance_id, "error": "Payment clearance row not found."})
            except ValueError as exc:
                errors.append({"id": clearance_id, "error": str(exc)})
        status_code = 207 if errors and updated else 400 if errors and not updated else 200
        action_label = "approved" if data["action"] == "check" else "reversed"
        return ok({"updated": updated, "errors": errors}, message=f"{len(updated)} payment(s) {action_label}.", status=status_code)


class PaymentClearanceExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        raw_columns = (request.query_params.get("columns") or "").split(",")
        columns = [column.strip() for column in raw_columns if column.strip() in CLEARANCE_EXPORT_COLUMNS]
        if not columns:
            columns = ["clearance", "transaction", "reservation", "method", "amount", "currency", "status", "processed", "payer", "payee"]

        try:
            limit = min(max(int(request.query_params.get("limit") or 5000), 1), 10000)
        except ValueError:
            limit = 5000

        transactions = list(_payment_clearance_queryset(request)[:limit])
        clearance_map = services.ensure_payment_clearances(transactions)
        rows = [services.serialize_payment_clearance_row(txn, clearance_map[txn.id]) for txn in transactions if txn.id in clearance_map]

        from core.export_services import build_csv_text, csv_response

        headers = [CLEARANCE_EXPORT_COLUMNS[column] for column in columns]
        body = [[_clearance_export_value(row, column) for column in columns] for row in rows]
        return csv_response(build_csv_text(headers, body), filename="payment_clearance_report.csv")


class TransactionExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        qs = TransactionsLog.objects.select_related("reservation", "transaction_type").order_by("-processed_at")[:5000]
        from core.export_services import build_csv_text, csv_response

        headers = [
            "id",
            "reservation_id",
            "amount",
            "currency_code",
            "currency_rate",
            "transaction_type",
            "payment_method",
            "payment_reference",
            "transaction_status",
            "processed_at",
            "created_by",
            "processed_by",
        ]
        body = []
        for t in qs:
            currency_fields = reception_services.transaction_currency_api_fields(t)
            body.append(
                [
                    t.id,
                    t.reservation_id,
                    str(t.amount),
                    currency_fields["currency_code"],
                    currency_fields["currency_rate"],
                    t.transaction_type.type if t.transaction_type_id else "",
                    t.payment_method or "",
                    t.payment_reference or "",
                    t.transaction_status or "",
                    t.processed_at.isoformat() if t.processed_at else "",
                    t.created_by or "",
                    t.processed_by or "",
                ]
            )
        audit_financial_export(request, "transactions_export.csv")
        return csv_response(build_csv_text(headers, body), filename="transactions_export.csv")


class CurrencyViewSet(ViewSet):
    permission_classes = [IsAuthenticated]

    def _generate_currency_code(self, name: str) -> str:
        cleaned = re.sub(r"[^A-Za-z]", "", name or "").upper()
        base = (cleaned[:3] or "CUR").ljust(3, "X")
        candidate = base
        suffix = 1
        while Currency.objects.filter(code=candidate).exists():
            suffix += 1
            candidate = f"{base[: max(1, 10 - len(str(suffix)))]}{suffix}"
        return candidate[:10]

    def list(self, request: Request) -> Response:
        services.ensure_egp_row()
        qs = list(
            Currency.objects.filter(is_active=True)
            .select_related("created_by", "updated_by")
            .order_by("code")
        )
        egp = [c for c in qs if c.code == "EGP"]
        rest = sorted([c for c in qs if c.code != "EGP"], key=lambda c: c.code)
        ordered = egp + rest
        return ok(CurrencySerializer(ordered, many=True).data)

    def create(self, request: Request) -> Response:
        if not IsAccountingTeamOrAbove().has_permission(request, self):
            return fail("forbidden", "Insufficient permissions.", status=403)
        ser = CurrencyWriteSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid currency data.", status=400, details=ser.errors)
        submitted_code = (ser.validated_data.get("code") or "").strip()
        code = submitted_code or self._generate_currency_code(str(ser.validated_data["name"]))
        actor = request.user if request.user.is_authenticated else None
        c = Currency.objects.create(
            code=code,
            name=ser.validated_data["name"],
            arabic_name=ser.validated_data.get("arabic_name") or "",
            conversion_rate_to_egp=ser.validated_data["conversion_rate_to_egp"],
            is_fixed=False,
            is_active=True,
            created_by=actor,
            updated_by=actor,
        )
        return ok(CurrencySerializer(c).data, message="Created", status=201)

    def update(self, request: Request, pk: str | None = None) -> Response:
        if not IsAccountingTeamOrAbove().has_permission(request, self):
            return fail("forbidden", "Insufficient permissions.", status=403)
        try:
            c = Currency.objects.get(pk=int(pk))
        except (ValueError, Currency.DoesNotExist):
            return fail("not_found", "Currency not found.", status=404)
        if c.code == "EGP" or c.is_fixed:
            body = request.data
            if "conversion_rate_to_egp" in body or "is_fixed" in body:
                return fail("forbidden", "EGP rate and fixed flag cannot be changed.", status=403)
        ser = CurrencyUpdateSerializer(c, data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid currency data.", status=400, details=ser.errors)
        ser.save()
        if request.user.is_authenticated:
            c.updated_by = request.user
            c.save(update_fields=["updated_by", "updated_at"])
        return ok(CurrencySerializer(c).data, message="Updated")

    def destroy(self, request: Request, pk: str | None = None) -> Response:
        if not IsAccountingTeamOrAbove().has_permission(request, self):
            return fail("forbidden", "Insufficient permissions.", status=403)
        try:
            c = Currency.objects.get(pk=int(pk))
        except (ValueError, Currency.DoesNotExist):
            return fail("not_found", "Currency not found.", status=404)
        if c.code == "EGP":
            return fail("forbidden", "EGP cannot be deleted.", status=403)
        c.is_active = False
        if request.user.is_authenticated:
            c.updated_by = request.user
        c.save(update_fields=["is_active", "updated_at", "updated_by"])
        return ok({"id": c.id, "is_active": c.is_active}, message="Soft deleted")


class TransactionSplitsView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request, transaction_id: int) -> Response:
        try:
            parent = TransactionsLog.objects.get(pk=transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Transaction not found.", status=404)
        splits = DetailedTransactionLog.objects.filter(parent_transaction_log=parent).select_related("settled_by")
        data = [
            {
                "id": s.id,
                "parent_transaction_log_id": s.parent_transaction_log_id,
                "split_amount": str(s.split_amount),
                "split_currency_code": s.split_currency_code,
                "split_currency_rate": str(s.split_currency_rate),
                "split_type": s.split_type,
                "description": s.description,
                "is_settled": s.is_settled,
                "settled_at": s.settled_at.isoformat() if s.settled_at else None,
                "settled_by_id": s.settled_by_id,
                "created_at": s.created_at.isoformat(),
            }
            for s in splits
        ]
        return ok({"parent_id": parent.id, "splits": data})

    def post(self, request: Request, transaction_id: int) -> Response:
        try:
            parent = TransactionsLog.objects.get(pk=transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Transaction not found.", status=404)
        rows = request.data if isinstance(request.data, list) else request.data.get("splits")
        if not isinstance(rows, list) or not rows:
            return fail("validation_error", "Body must be a non-empty array of splits.", status=400)
        ser = SplitRowSerializer(data=rows, many=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid splits.", status=400, details=ser.errors)
        try:
            created = services.replace_transaction_splits(parent=parent, splits=ser.validated_data, user=request.user)
        except ValueError as e:
            return fail("validation_error", str(e), status=400)
        return ok({"created": len(created)}, message="Splits saved", status=201)


class SettleSplitView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def patch(self, request: Request, split_id: int) -> Response:
        try:
            s = DetailedTransactionLog.objects.select_related("parent_transaction_log").get(pk=split_id)
        except DetailedTransactionLog.DoesNotExist:
            return fail("not_found", "Split not found.", status=404)
        services.settle_split(split=s, user=request.user)
        return ok({"id": s.id, "is_settled": True}, message="Settled")


class UnsettledSplitsView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        qs = (
            DetailedTransactionLog.objects.filter(is_settled=False)
            .select_related("parent_transaction_log", "parent_transaction_log__reservation")
            .order_by("-created_at")[:500]
        )
        data = [
            {
                "id": s.id,
                "parent_transaction_log_id": s.parent_transaction_log_id,
                "split_amount": str(s.split_amount),
                "split_currency_code": s.split_currency_code,
                "split_type": s.split_type,
                "description": s.description,
                "created_at": s.created_at.isoformat(),
            }
            for s in qs
        ]
        return ok({"count": len(data), "results": data})


class AdminUserViewSet(ViewSet):
    permission_classes = [IsAuthenticated, IsAdmin]

    def list(self, request: Request) -> Response:
        page = max(int(request.query_params.get("page") or 1), 1)
        limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
        search = (request.query_params.get("search") or "").strip()
        user_type = request.query_params.get("user_type")
        is_active_q = request.query_params.get("is_active")
        qs = User.objects.select_related("user_type", "profile").all().order_by("-id")
        if search:
            qs = qs.filter(
                Q(email__icontains=search)
                | Q(mobile__icontains=search)
                | Q(username__icontains=search)
                | Q(firstname__icontains=search)
                | Q(lastname__icontains=search)
            )
        if user_type and user_type.isdigit():
            qs = qs.filter(user_type_id=int(user_type))
        if is_active_q is not None:
            qs = qs.filter(is_active=is_active_q.lower() in ("1", "true", "yes"))
        total = qs.count()
        start = (page - 1) * limit
        rows = []
        for u in qs[start : start + limit]:
            prof = getattr(u, "profile", None)
            rows.append(
                {
                    "id": u.id,
                    "firstname": u.firstname,
                    "lastname": u.lastname,
                    "email": u.email or "",
                    "mobile": u.mobile or "",
                    "is_active": u.is_active,
                    "user_type_id": u.user_type_id,
                    "role": prof.role if prof else None,
                }
            )
        return ok({"count": total, "page": page, "limit": limit, "results": rows})

    def create(self, request: Request) -> Response:
        ser = AdminUserCreateSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        d = ser.validated_data
        mobile = normalize_user_mobile(d.get("mobile"))
        email = normalize_user_email(d.get("email"))
        if not mobile:
            return fail("validation_error", "Mobile number is required.", status=400)
        if User.objects.filter(mobile=mobile).exists():
            return fail("conflict", "Mobile number already exists.", status=409)
        if User.objects.filter(username=mobile).exists():
            return fail("conflict", "Mobile number is already used as a username.", status=409)
        if email and User.objects.filter(email__iexact=email).exists():
            return fail("conflict", "Email already exists.", status=409)
        try:
            ut = UserType.objects.get(pk=int(d["user_type_id"]))
        except (ValueError, UserType.DoesNotExist):
            return fail("validation_error", "Invalid user_type_id.", status=400)
        now = timezone.now()
        with db_transaction.atomic():
            u = User(
                email=email,
                firstname=(d["firstname"] or "")[:100],
                lastname=(d["lastname"] or "")[:100],
                mobile=mobile,
                is_active=bool(d.get("is_active", True)),
                is_verified=True,
                auth_provider="mobile",
                product_announcement_opt_in=False,
                user_type=ut,
                username=mobile,
            )
            u.set_password(d["password"])
            u.last_login = now
            u.save()
            UsersProfile.objects.create(
                user=u,
                role=d["role"],
                phone=mobile,
                avatar="",
                currency_preference="EGP",
                language="en",
                bio="",
                timezone="UTC",
                created_at=now,
                updated_at=now,
            )
        return ok({"id": u.id}, message="User created", status=201)

    def update(self, request: Request, pk: str | None = None) -> Response:
        ser = AdminUserUpdateSerializer(data=request.data, partial=True)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            u = User.objects.select_related("profile").get(pk=int(pk))
        except (ValueError, User.DoesNotExist):
            return fail("not_found", "User not found.", status=404)
        d = ser.validated_data
        next_email = normalize_user_email(d.get("email")) if "email" in d else None
        next_mobile = normalize_user_mobile(d.get("mobile")) if "mobile" in d else None
        if "email" in d:
            if next_email and User.objects.filter(email__iexact=next_email).exclude(pk=u.pk).exists():
                return fail("conflict", "Email already exists.", status=409)
        if "mobile" in d:
            if not next_mobile:
                return fail("validation_error", "Mobile number is required.", status=400)
            if User.objects.filter(mobile=next_mobile).exclude(pk=u.pk).exists():
                return fail("conflict", "Mobile number already exists.", status=409)
            if User.objects.filter(username=next_mobile).exclude(pk=u.pk).exists():
                return fail("conflict", "Mobile number is already used as a username.", status=409)
        if "user_type_id" in d and d["user_type_id"] is not None:
            try:
                u.user_type = UserType.objects.get(pk=int(d["user_type_id"]))
            except (ValueError, UserType.DoesNotExist):
                return fail("validation_error", "Invalid user_type_id.", status=400)
        for field in ("firstname", "lastname", "is_active"):
            if field in d and d[field] is not None:
                val = d[field]
                if field in ("firstname", "lastname"):
                    val = (str(val) or "")[:100]
                setattr(u, field, val)
        if "email" in d:
            u.email = next_email
        if "mobile" in d:
            u.mobile = next_mobile
            u.username = next_mobile
        u.save()
        if "mobile" in d and next_mobile and hasattr(u, "profile"):
            prof = u.profile
            prof.phone = next_mobile
            prof.updated_at = timezone.now()
            prof.save(update_fields=["phone", "updated_at"])
        if "role" in d and d["role"] is not None:
            now = timezone.now()
            prof, created = UsersProfile.objects.get_or_create(
                user=u,
                defaults={
                    "role": d["role"],
                    "phone": u.mobile or "",
                    "avatar": "",
                    "currency_preference": "EGP",
                    "language": "en",
                    "bio": "",
                    "timezone": "UTC",
                    "created_at": now,
                    "updated_at": now,
                },
            )
            if not created and prof.role != d["role"]:
                prof.role = d["role"]
                prof.updated_at = now
                prof.save(update_fields=["role", "updated_at"])
        return ok({"id": u.id}, message="Updated")

    def destroy(self, request: Request, pk: str | None = None) -> Response:
        try:
            u = User.objects.get(pk=int(pk))
        except (ValueError, User.DoesNotExist):
            return fail("not_found", "User not found.", status=404)
        u.is_active = False
        u.save(update_fields=["is_active"])
        return ok({"id": u.id, "is_active": False}, message="Soft deleted")


class AdminUserResetPasswordView(APIView):
    permission_classes = [IsAuthenticated, IsAdmin]

    def post(self, request: Request, user_id: int) -> Response:
        ser = ResetPasswordSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            u = User.objects.get(pk=int(user_id))
        except (ValueError, User.DoesNotExist):
            return fail("not_found", "User not found.", status=404)
        u.set_password(ser.validated_data["new_password"])
        u.save(update_fields=["password"])
        return ok({"id": u.id}, message="Password updated")


class DailyPdfReportView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingHeadOrAbove]
    throttle_classes = [ExportThrottle]

    def post(self, request: Request) -> FileResponse | Response:
        ser = DailyReportSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        d = ser.validated_data
        cols = d.get("column_selection") or services.get_report_columns(request.user)
        pdf_bytes = services.build_daily_pdf(
            target=d["date"],
            include_settled_only=bool(d.get("include_settled_only")),
            columns=cols,
        )
        return FileResponse(
            BytesIO(pdf_bytes),
            as_attachment=True,
            filename=f"daily-transactions-{d['date'].isoformat()}.pdf",
            content_type="application/pdf",
        )


class PaymentTotalsReportView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        ser = PaymentTotalsQuerySerializer(data=request.query_params)
        if not ser.is_valid():
            return fail("validation_error", "Invalid query parameters", status=400, details=ser.errors)
        data = ser.validated_data
        try:
            payload = accounting_services.payment_totals_enriched(
                range_type=str(data.get("range_type") or "daily"),
                start_date=data.get("start_date"),
                end_date=data.get("end_date"),
                clearance_status=data.get("clearance_status"),
            )
        except Exception as exc:
            return fail("server_error", f"Could not compute payment totals: {exc}", status=500)
        return ok(payload)


class TransactionRateUpdateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def patch(self, request: Request, transaction_id: int) -> Response:
        ser = TransactionRateSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid rate", status=400, details=ser.errors)
        try:
            txn = TransactionsLog.objects.select_related("accounting_rate").get(pk=transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Transaction not found.", status=404)
        try:
            row = accounting_services.upsert_transaction_rate(
                txn=txn,
                rate=ser.validated_data["rate"],
                actor=request.user,
                request=request,
            )
        except PermissionError as exc:
            return fail("forbidden", str(exc), status=403)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        txn.refresh_from_db()
        return ok(
            {
                "transaction_id": txn.id,
                "rate": str(row.rate),
                "amount_egp": str(accounting_services.amount_egp(txn)),
                "currency_code": accounting_services.effective_currency_code(txn),
            },
            message="Conversion rate updated.",
        )


class TransactionSplitCreateView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def get(self, request: Request, transaction_id: int) -> Response:
        try:
            return ok(accounting_services.get_split_context(transaction_id))
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Transaction not found.", status=404)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)

    def post(self, request: Request, transaction_id: int) -> Response:
        ser = TransactionSplitSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid split payload", status=400, details=ser.errors)
        try:
            parent = TransactionsLog.objects.select_related(
                "reservation",
                "reservation__room",
                "accounting_rate",
                "transaction_type",
            ).get(pk=transaction_id)
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Transaction not found.", status=404)
        data = ser.validated_data
        try:
            created, unsettled = accounting_services.split_transaction(
                parent=parent,
                actor=request.user,
                mode=str(data["mode"]),
                manual_splits=data.get("manual_splits"),
                replace_existing=bool(data.get("replace_existing")),
                request=request,
            )
        except PermissionError as exc:
            return fail("forbidden", str(exc), status=403)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        except Exception as exc:
            import logging

            from django.db import IntegrityError

            logging.getLogger(__name__).exception("split_transaction failed for %s", transaction_id)
            if isinstance(exc, IntegrityError):
                return fail(
                    "validation_error",
                    "Could not save split (database constraint). Sub-transactions may already exist — refresh and try again.",
                    status=400,
                )
            return fail("server_error", str(exc) or "Split failed.", status=500)
        parent = TransactionsLog.objects.select_related(
            "reservation",
            "reservation__room",
            "accounting_rate",
            "transaction_type",
        ).get(pk=parent.pk)
        clearance_map = services.ensure_payment_clearances([parent])
        clearance = clearance_map.get(parent.id)
        if clearance is None:
            return fail("server_error", "Could not load clearance row after split.", status=500)
        return ok(
            {
                "sub_transactions": [accounting_services.serialize_sub_transaction(s) for s in created],
                "unsettled_egp": str(unsettled),
                "split_context": accounting_services.get_split_context(parent.id),
                "row": accounting_services.serialize_clearance_for_team(parent, clearance),
            },
            message="Sub-transaction(s) added.",
            status=201,
        )


class SubTransactionsListView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request, transaction_id: int) -> Response:
        try:
            return ok(accounting_services.get_sub_transactions_payload(transaction_id))
        except TransactionsLog.DoesNotExist:
            return fail("not_found", "Transaction not found.", status=404)


class SubTransactionDetailView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]
    throttle_classes = [FinancialWritesThrottle]

    def patch(self, request: Request, sub_id: int) -> Response:
        from core.serializers import SubTransactionUpdateSerializer

        ser = SubTransactionUpdateSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid sub-transaction payload", status=400, details=ser.errors)
        data = ser.validated_data
        try:
            st = accounting_services.update_sub_transaction(
                sub_id=sub_id,
                actor=request.user,
                split_date=data.get("split_date"),
                amount_egp=data.get("amount_egp"),
                request=request,
            )
            parent = TransactionsLog.objects.select_related(
                "reservation", "reservation__room", "transaction_type", "accounting_rate"
            ).get(pk=st.parent_transaction_log_id)
            payload = accounting_services.get_sub_transactions_payload(parent.id)
            return ok(
                {
                    "sub_transaction": accounting_services.serialize_sub_transaction(st),
                    "parent_id": parent.id,
                    "sub_transactions": payload["sub_transactions"],
                },
                message="Sub-transaction updated.",
            )
        except SubTransaction.DoesNotExist:
            return fail("not_found", "Sub-transaction not found.", status=404)
        except PermissionError as exc:
            return fail("forbidden", str(exc), status=403)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)

    def delete(self, request: Request, sub_id: int) -> Response:
        try:
            st = SubTransaction.objects.select_related("parent_transaction_log").get(pk=sub_id)
            parent_id = st.parent_transaction_log_id
        except SubTransaction.DoesNotExist:
            return fail("not_found", "Sub-transaction not found.", status=404)
        try:
            accounting_services.delete_sub_transaction(sub_id=sub_id, actor=request.user, request=request)
            payload = accounting_services.get_sub_transactions_payload(parent_id)
            return ok(
                {"parent_id": parent_id, "sub_transactions": payload["sub_transactions"]},
                message="Sub-transaction deleted.",
            )
        except PermissionError as exc:
            return fail("forbidden", str(exc), status=403)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)


class CustomRoomTotalReportView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingTeamOrAbove]

    def get(self, request: Request) -> Response:
        params = {
            "room_id": request.query_params.get("room_id"),
            "from_date": request.query_params.get("from") or request.query_params.get("from_date"),
            "to_date": request.query_params.get("to") or request.query_params.get("to_date"),
        }
        if params["room_id"] in ("", None):
            params["room_id"] = None
        else:
            try:
                params["room_id"] = int(params["room_id"])
            except (TypeError, ValueError):
                return fail("validation_error", "room_id must be an integer.", status=400)
        ser = CustomRoomTotalQuerySerializer(data=params)
        if not ser.is_valid():
            return fail("validation_error", "Invalid query", status=400, details=ser.errors)
        try:
            payload = accounting_services.custom_room_total(
                room_id=ser.validated_data.get("room_id"),
                date_from=ser.validated_data["from_date"],
                date_to=ser.validated_data["to_date"],
            )
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        return ok(payload)


def _ceo_clearance_queryset(request: Request, *, mode: str):
    """mode: 'review' (pending CEO) or 'history' (CEO acted)."""
    qs = PaymentClearance.objects.select_related(
        "transaction_log",
        "transaction_log__transaction_type",
        "transaction_log__reservation",
        "transaction_log__reservation__room",
        "transaction_log__reservation__user",
        "transaction_log__reservation__platform",
    ).order_by("-transaction_log__processed_at", "-id")
    if mode == "review":
        qs = qs.filter(
            clearance_status=PaymentClearance.APPROVED_HEAD,
            ceo_approved_at__isnull=True,
            cleared_by_head_id__isnull=False,
            head_received_at__isnull=False,
            cleared_by_team_id__isnull=False,
            cleared_at__isnull=False,
        )
    else:
        qs = qs.filter(
            clearance_status__in=[
                PaymentClearance.CEO_APPROVED,
                PaymentClearance.CEO_REJECTED,
                PaymentClearance.RETURNED_TO_HEAD,
            ]
        )

    search = (request.query_params.get("q") or request.query_params.get("search") or "").strip()
    if search:
        if search.isdigit():
            qs = qs.filter(Q(transaction_log_id=int(search)) | Q(transaction_log__reservation_id=int(search)))
        else:
            qs = qs.filter(
                Q(transaction_log__payment_method__icontains=search)
                | Q(transaction_log__transaction_type__type__icontains=search)
                | Q(transaction_log__payment_reference__icontains=search)
                | Q(transaction_log__reservation__ota_source__icontains=search)
                | Q(transaction_log__reservation__ota_reservation_id__icontains=search)
                | Q(transaction_log__reservation__user__firstname__icontains=search)
                | Q(transaction_log__reservation__user__lastname__icontains=search)
                | Q(transaction_log__reservation__user__email__icontains=search)
                | Q(transaction_log__reservation__user__mobile__icontains=search)
                | Q(transaction_log__reservation__room__room_number__icontains=search)
                | Q(transaction_log__reservation__room__room_name__icontains=search)
                | Q(transaction_log__reservation__platform__name__icontains=search)
                | Q(payer_name__icontains=search)
                | Q(payee_name__icontains=search)
                | Q(head_received_from_name__icontains=search)
            )

    reservation_id = (request.query_params.get("reservation_id") or "").strip()
    if reservation_id.isdigit():
        qs = qs.filter(transaction_log__reservation_id=int(reservation_id))

    date_from = request.query_params.get("date_from")
    date_to = request.query_params.get("date_to")
    if date_from:
        try:
            qs = qs.filter(transaction_log__processed_at__date__gte=datetime.fromisoformat(date_from).date())
        except ValueError:
            pass
    if date_to:
        try:
            qs = qs.filter(transaction_log__processed_at__date__lte=datetime.fromisoformat(date_to).date())
        except ValueError:
            pass

    method = (request.query_params.get("method") or "").strip()
    if method:
        qs = qs.filter(transaction_log__payment_method__iexact=method)

    clearance_status = (request.query_params.get("clearance_status") or "").strip()
    if clearance_status and mode == "history":
        qs = qs.filter(clearance_status=clearance_status)

    ordering = (request.query_params.get("ordering") or "processed_desc").strip().lower()
    ordering_map = {
        "processed_desc": ("-transaction_log__processed_at", "-id"),
        "processed_asc": ("transaction_log__processed_at", "id"),
        "amount_desc": ("-transaction_log__amount", "-id"),
        "amount_asc": ("transaction_log__amount", "id"),
        "reservation_desc": ("-transaction_log__reservation_id", "-id"),
        "reservation_asc": ("transaction_log__reservation_id", "id"),
        "status_asc": ("clearance_status", "-transaction_log__processed_at"),
        "status_desc": ("-clearance_status", "-transaction_log__processed_at"),
    }
    return qs.order_by(*(ordering_map.get(ordering) or ordering_map["processed_desc"]))


def _paginate_clearance_rows(request: Request, qs) -> dict:
    try:
        page = max(int(request.query_params.get("page") or 1), 1)
    except ValueError:
        page = 1
    try:
        limit = min(max(int(request.query_params.get("limit") or 20), 1), 100)
    except ValueError:
        limit = 20

    total = qs.count()
    start = (page - 1) * limit
    items = list(qs[start : start + limit])
    rows = [services.serialize_payment_clearance_row(item.transaction_log, item) for item in items]
    total_pages = max((total + limit - 1) // limit, 1)
    return {"count": total, "page": page, "limit": limit, "total_pages": total_pages, "results": rows}


class CEOReviewListView(APIView):
    permission_classes = [IsAuthenticated, IsCEOOrAdmin]

    def get(self, request: Request) -> Response:
        qs = _ceo_clearance_queryset(request, mode="review")
        return ok(_paginate_clearance_rows(request, qs))


class CEOHistoryListView(APIView):
    permission_classes = [IsAuthenticated, IsCEOOrAdmin]

    def get(self, request: Request) -> Response:
        qs = _ceo_clearance_queryset(request, mode="history")
        return ok(_paginate_clearance_rows(request, qs))


class CEOActionView(APIView):
    permission_classes = [IsAuthenticated, IsCEOOrAdmin]

    def patch(self, request: Request, clearance_id: int) -> Response:
        ser = CEOActionSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        data = ser.validated_data
        try:
            clearance = services.apply_ceo_action(
                clearance_id=clearance_id,
                actor=request.user,
                action=str(data["action"]),
                reason=str(data.get("reason") or ""),
                comment=str(data.get("comment") or ""),
            )
        except PaymentClearance.DoesNotExist:
            return fail("not_found", "Report not found.", status=404)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        row = services.serialize_payment_clearance_row(clearance.transaction_log, clearance)
        return ok(row, message=f"Report {data['action']}d successfully.")


class CEOBulkActionView(APIView):
    permission_classes = [IsAuthenticated, IsCEOOrAdmin]

    def patch(self, request: Request) -> Response:
        ser = CEOBulkActionSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        data = ser.validated_data
        updated: list[dict] = []
        errors: list[dict] = []
        for clearance_id in list(dict.fromkeys(data["clearance_ids"])):
            try:
                clearance = services.apply_ceo_action(
                    clearance_id=clearance_id,
                    actor=request.user,
                    action=str(data["action"]),
                    reason=str(data.get("reason") or ""),
                    comment=str(data.get("comment") or ""),
                )
                updated.append(services.serialize_payment_clearance_row(clearance.transaction_log, clearance))
            except PaymentClearance.DoesNotExist:
                errors.append({"id": clearance_id, "error": "Report not found."})
            except ValueError as exc:
                errors.append({"id": clearance_id, "error": str(exc)})
        status_code = 207 if errors and updated else 400 if errors and not updated else 200
        return ok({"updated": updated, "errors": errors}, message=f"{len(updated)} report(s) updated.", status=status_code)


class HeadResubmitToCEOView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingHeadOrAbove]

    def patch(self, request: Request, clearance_id: int) -> Response:
        ser = HeadResubmitToCEOSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        try:
            clearance = services.resubmit_clearance_to_ceo(
                clearance_id=clearance_id,
                actor=request.user,
                note=str(ser.validated_data.get("note") or ""),
            )
        except PaymentClearance.DoesNotExist:
            return fail("not_found", "Payment clearance row not found.", status=404)
        except ValueError as exc:
            return fail("validation_error", str(exc), status=400)
        row = services.serialize_payment_clearance_row(clearance.transaction_log, clearance)
        return ok(row, message="Report resubmitted to CEO for review.")


class CEOReviewExportCsvView(APIView):
    permission_classes = [IsAuthenticated, IsCEOOrAdmin]
    throttle_classes = [ExportThrottle]

    def get(self, request: Request) -> HttpResponse:
        raw_columns = (request.query_params.get("columns") or "").split(",")
        columns = [column.strip() for column in raw_columns if column.strip() in CLEARANCE_EXPORT_COLUMNS]
        if not columns:
            columns = ["clearance", "transaction", "reservation", "method", "amount", "currency", "status", "processed", "payer", "payee"]

        mode = (request.query_params.get("mode") or "review").strip().lower()
        qs = _ceo_clearance_queryset(request, mode="history" if mode == "history" else "review")
        try:
            limit = min(max(int(request.query_params.get("limit") or 5000), 1), 10000)
        except ValueError:
            limit = 5000

        items = list(qs[:limit])
        rows = [services.serialize_payment_clearance_row(item.transaction_log, item) for item in items]

        from core.export_services import build_csv_text, csv_response

        headers = [CLEARANCE_EXPORT_COLUMNS[column] for column in columns]
        body = [[_clearance_export_value(row, column) for column in columns] for row in rows]
        return csv_response(build_csv_text(headers, body), filename=f"ceo_{mode}_report.csv")


class ColumnConfigView(APIView):
    permission_classes = [IsAuthenticated, IsAccountingHeadOrAbove]

    def get(self, request: Request) -> Response:
        cols = services.get_report_columns(request.user)
        return ok({"columns": cols, "available": services.default_report_columns()})

    def put(self, request: Request) -> Response:
        ser = ColumnConfigSerializer(data=request.data)
        if not ser.is_valid():
            return fail("validation_error", "Invalid payload", status=400, details=ser.errors)
        services.set_report_columns(request.user, ser.validated_data["columns"])
        return ok({"columns": ser.validated_data["columns"]}, message="Saved")
