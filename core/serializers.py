"""DRF serializers."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth.password_validation import validate_password

from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from core.models import Currency, PaymentClearance, User
from core.sanitization import strip_html_tags


class RateToEgpField(serializers.DecimalField):
    """Accept user rates with extra precision; store rounded to 4 decimal places."""

    def __init__(self, **kwargs):
        kwargs.setdefault("max_digits", 10)
        kwargs.setdefault("decimal_places", 4)
        super().__init__(**kwargs)

    def to_internal_value(self, data):
        from decimal import ROUND_HALF_UP, Decimal

        if data in (None, ""):
            return super().to_internal_value(data)
        rounded = Decimal(str(data)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        if rounded <= 0:
            raise serializers.ValidationError("Rate must be greater than zero.")
        return rounded


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    username_field = "identifier"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["identifier"] = serializers.CharField(required=False, allow_blank=True)
        self.fields["mobile"] = serializers.CharField(required=False, allow_blank=True)
        self.fields["email"] = serializers.CharField(required=False, allow_blank=True)
        self.fields["username"] = serializers.CharField(required=False, allow_blank=True)

    @classmethod
    def get_token(cls, user: User):
        token = super().get_token(user)
        token["role"] = user.effective_role
        token["user_type_id"] = user.user_type_id
        ut = getattr(user, "user_type", None)
        token["user_type"] = ut.type if ut is not None else None
        return token

    def validate(self, attrs: dict) -> dict:
        from django.contrib.auth import authenticate

        identifier = (
            attrs.get("identifier")
            or attrs.get("mobile")
            or attrs.get("email")
            or attrs.get("username")
            or ""
        )
        password = attrs.get("password") or ""
        if not identifier or not password:
            raise serializers.ValidationError("Enter your mobile number and password.")
        self.user = authenticate(
            request=self.context.get("request"),
            username=str(identifier).strip(),
            password=password,
        )
        if self.user is None:
            raise serializers.ValidationError("No active account found with the given credentials.")
        refresh = RefreshToken.for_user(self.user)
        return {"refresh": str(refresh), "access": str(refresh.access_token)}


class CurrencySerializer(serializers.ModelSerializer):
    last_updated_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Currency
        fields = (
            "id",
            "code",
            "name",
            "arabic_name",
            "conversion_rate_to_egp",
            "is_fixed",
            "is_active",
            "created_at",
            "updated_at",
            "last_updated_by_name",
        )
        read_only_fields = ("id", "is_fixed", "created_at", "updated_at", "last_updated_by_name")

    def get_last_updated_by_name(self, obj: Currency) -> str:
        from core.services import user_label

        user = obj.updated_by or obj.created_by
        if user is None:
            return "—"
        return user_label(user)


class CurrencyWriteSerializer(serializers.ModelSerializer):
    code = serializers.CharField(max_length=10, required=False, allow_blank=True)
    conversion_rate_to_egp = RateToEgpField()

    class Meta:
        model = Currency
        fields = ("code", "name", "arabic_name", "conversion_rate_to_egp")

    def validate_code(self, value: str) -> str:
        raw = (value or "").strip().upper()
        if not raw:
            return ""
        if len(raw) < 3:
            raise serializers.ValidationError("Currency code must be at least 3 characters (e.g. AED, USD).")
        if raw == "EGP":
            raise serializers.ValidationError("EGP is fixed and cannot be created manually.")
        if Currency.objects.filter(code__iexact=raw).exists():
            raise serializers.ValidationError(f"Currency code '{raw}' already exists.")
        return raw[:10]


class CurrencyUpdateSerializer(serializers.ModelSerializer):
    conversion_rate_to_egp = RateToEgpField()

    class Meta:
        model = Currency
        fields = ("name", "arabic_name", "conversion_rate_to_egp", "is_active")


class SplitRowSerializer(serializers.Serializer):
    split_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    split_currency_code = serializers.CharField(max_length=10)
    split_currency_rate = serializers.DecimalField(max_digits=10, decimal_places=4)
    split_type = serializers.CharField(max_length=50, default="general")
    description = serializers.CharField(required=False, allow_blank=True, default="")


class TransactionRateSerializer(serializers.Serializer):
    rate = serializers.DecimalField(max_digits=18, decimal_places=2)

    def validate_rate(self, value) -> Decimal:
        from decimal import Decimal

        from core.accounting_services import validate_rate

        return validate_rate(Decimal(str(value)))


class TransactionSplitSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=("auto", "manual"))
    replace_existing = serializers.BooleanField(required=False, default=False)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)
    date = serializers.DateField(required=False)
    splits = serializers.ListField(
        child=serializers.DictField(),
        required=False,
        allow_empty=True,
    )

    def validate(self, attrs: dict) -> dict:
        from decimal import Decimal

        from core.accounting_services import MAX_AMOUNT_EGP

        mode = attrs.get("mode")
        if mode == "manual":
            splits = attrs.get("splits")
            if splits:
                attrs["manual_splits"] = splits
            elif attrs.get("date") is not None and attrs.get("amount") is not None:
                amt = Decimal(str(attrs["amount"]))
                if amt <= 0:
                    raise serializers.ValidationError({"amount": "Amount must be greater than zero."})
                if amt > MAX_AMOUNT_EGP:
                    raise serializers.ValidationError({"amount": "Amount exceeds 10M EGP limit."})
                attrs["manual_splits"] = [{"date": attrs["date"].isoformat(), "amount": str(amt)}]
            else:
                raise serializers.ValidationError("Manual split requires splits[] or date + amount.")
        return attrs


class SubTransactionUpdateSerializer(serializers.Serializer):
    split_date = serializers.DateField(required=False)
    amount_egp = serializers.DecimalField(max_digits=12, decimal_places=2, required=False)

    def validate(self, attrs: dict) -> dict:
        if not attrs.get("split_date") and attrs.get("amount_egp") is None:
            raise serializers.ValidationError("Provide split_date and/or amount_egp to update.")
        return attrs


class CustomRoomTotalQuerySerializer(serializers.Serializer):
    room_id = serializers.IntegerField(required=False, allow_null=True)
    from_date = serializers.DateField(required=False)
    to_date = serializers.DateField(required=False)

    def validate(self, attrs: dict) -> dict:
        from django.utils import timezone

        today = timezone.localdate()
        start = attrs.get("from_date") or today
        end = attrs.get("to_date") or start
        min_allowed = today - timedelta(days=365 * 2)
        if start < min_allowed or end < min_allowed:
            raise serializers.ValidationError("Date range is limited to the past 2 years.")
        if end < start:
            raise serializers.ValidationError("End date must be on or after start date.")
        attrs["from_date"] = start
        attrs["to_date"] = end
        return attrs


class ReceptionistTransactionSerializer(serializers.Serializer):
    reservation_id = serializers.IntegerField()
    transaction_type = serializers.CharField(max_length=32)
    currency_code = serializers.CharField(max_length=10)
    currency_rate = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    payment_reference = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    idempotency_key = serializers.CharField(required=False, allow_blank=True, default="")
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, default="")

    def validate_notes(self, value: str) -> str:
        return strip_html_tags(value)

    def validate_reason(self, value: str) -> str:
        return strip_html_tags(value)

    def validate(self, attrs: dict) -> dict:
        from core import reception_services

        reception_services.validate_reception_payment_rules(
            payment_method=str(attrs.get("transaction_type") or ""),
            currency_code=str(attrs.get("currency_code") or ""),
            notes=str(attrs.get("notes") or ""),
        )
        return attrs


class CreateReservationSerializer(serializers.Serializer):
    firstname = serializers.CharField(max_length=100)
    lastname = serializers.CharField(max_length=100)
    phone_country_code = serializers.CharField(max_length=8, required=False, allow_blank=True, default="")
    phone_number = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    room_id = serializers.IntegerField()
    check_in = serializers.DateField()
    check_out = serializers.DateField()
    currency = serializers.CharField(max_length=10)
    total_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    platform_id = serializers.IntegerField(required=False, allow_null=True)
    guest_email = serializers.EmailField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate_firstname(self, value: str) -> str:
        return strip_html_tags(value)

    def validate_lastname(self, value: str) -> str:
        return strip_html_tags(value)


class HideTransactionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, default="Confirmed by receptionist")

    def validate_reason(self, value: str) -> str:
        cleaned = strip_html_tags((value or "").strip()) or "Confirmed by receptionist"
        return cleaned


class DropdownUserSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "firstname", "lastname", "email", "mobile", "full_name")

    def get_full_name(self, obj: User) -> str:
        return obj.get_full_name()


class PaymentClearanceListSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    transaction_id = serializers.IntegerField()
    reservation_id = serializers.IntegerField()
    amount = serializers.CharField()
    payment_method = serializers.CharField(allow_blank=True, allow_null=True)
    transaction_type = serializers.CharField(allow_blank=True, allow_null=True)
    transaction_status = serializers.CharField()
    currency_code = serializers.CharField(allow_blank=True, allow_null=True)
    currency_rate = serializers.CharField(allow_blank=True, allow_null=True)
    processed_at = serializers.CharField(allow_blank=True, allow_null=True)
    clearance = serializers.DictField()


class PaymentClearanceToggleSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=("check", "uncheck"))
    payer_id = serializers.IntegerField(required=False)
    payee_id = serializers.IntegerField(required=False)
    approval_date = serializers.DateField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)

    def validate(self, attrs: dict) -> dict:
        action = attrs.get("action")
        if action == "uncheck" and len(str(attrs.get("reason") or "").strip()) < 10:
            raise serializers.ValidationError("A reversal reason of at least 10 characters is required.")
        return attrs


class CEOActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=("approve", "reject", "comment"))
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)
    comment = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)

    def validate(self, attrs: dict) -> dict:
        action = attrs.get("action")
        if action == "reject":
            reason = str(attrs.get("reason") or "").strip()
            if len(reason) < 10:
                raise serializers.ValidationError({"reason": "A rejection reason of at least 10 characters is required."})
        if action == "comment":
            comment = str(attrs.get("comment") or attrs.get("reason") or "").strip()
            if len(comment) < 10:
                raise serializers.ValidationError({"comment": "A comment of at least 10 characters is required."})
        return attrs


class CEOBulkActionSerializer(serializers.Serializer):
    clearance_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=100)
    action = serializers.ChoiceField(choices=("approve", "reject", "comment"))
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)
    comment = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)

    def validate(self, attrs: dict) -> dict:
        action = attrs.get("action")
        if action == "reject":
            reason = str(attrs.get("reason") or "").strip()
            if len(reason) < 10:
                raise serializers.ValidationError({"reason": "A rejection reason of at least 10 characters is required."})
        if action == "comment":
            comment = str(attrs.get("comment") or attrs.get("reason") or "").strip()
            if len(comment) < 10:
                raise serializers.ValidationError({"comment": "A comment of at least 10 characters is required."})
        return attrs


class HeadResubmitToCEOSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)


class PaymentClearanceBulkToggleSerializer(serializers.Serializer):
    clearance_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=100)
    action = serializers.ChoiceField(choices=("check", "uncheck"))
    payer_id = serializers.IntegerField(required=False)
    payee_id = serializers.IntegerField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True)

    def validate(self, attrs: dict) -> dict:
        action = attrs.get("action")
        if action == "check" and not attrs.get("payee_id"):
            raise serializers.ValidationError("Payee is required for bulk approval.")
        if action == "uncheck" and len(str(attrs.get("reason") or "").strip()) < 10:
            raise serializers.ValidationError("A reversal reason of at least 10 characters is required.")
        return attrs


class PaymentUpdateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    payment_method = serializers.ChoiceField(choices=("Cash", "Instapay", "Visa", "Other"), required=False)
    currency_code = serializers.CharField(max_length=10, required=False)
    currency_rate = serializers.DecimalField(max_digits=14, decimal_places=4, required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, default="Confirmed by receptionist")

    def validate_notes(self, value: str) -> str:
        return strip_html_tags(value or "")

    def validate_reason(self, value: str) -> str:
        cleaned = strip_html_tags((value or "").strip()) or "Confirmed by receptionist"
        return cleaned


class PaymentDeleteSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, trim_whitespace=True, default="Confirmed by receptionist")

    def validate_reason(self, value: str) -> str:
        cleaned = (value or "").strip() or "Confirmed by receptionist"
        return cleaned


class PaymentTotalsQuerySerializer(serializers.Serializer):
    range_type = serializers.ChoiceField(choices=("daily", "weekly", "monthly", "yearly", "custom"), required=False, default="daily")
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    clearance_status = serializers.ChoiceField(
        choices=[choice[0] for choice in PaymentClearance.CLEARANCE_STATUS_CHOICES],
        required=False,
    )


class AdminUserCreateSerializer(serializers.Serializer):
    firstname = serializers.CharField(max_length=100)
    lastname = serializers.CharField(max_length=100)
    email = serializers.EmailField(required=False, allow_blank=True)
    mobile = serializers.CharField(max_length=20)
    password = serializers.CharField(write_only=True, min_length=10)
    user_type_id = serializers.IntegerField()
    role = serializers.ChoiceField(
        choices=["receptionist", "accounting_team", "accounting_head", "admin"],
    )
    is_active = serializers.BooleanField(default=True)

    def validate_password(self, value: str) -> str:
        validate_password(value)
        return value


class AdminUserUpdateSerializer(serializers.Serializer):
    firstname = serializers.CharField(max_length=100, required=False)
    lastname = serializers.CharField(max_length=100, required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    mobile = serializers.CharField(max_length=20, required=False, allow_blank=True)
    user_type_id = serializers.IntegerField(required=False)
    role = serializers.ChoiceField(
        choices=["receptionist", "accounting_team", "accounting_head", "admin"],
        required=False,
    )
    is_active = serializers.BooleanField(required=False)


class ResetPasswordSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True, min_length=10)

    def validate_new_password(self, value: str) -> str:
        validate_password(value)
        return value


class DailyReportSerializer(serializers.Serializer):
    date = serializers.DateField()
    include_settled_only = serializers.BooleanField(default=False)
    column_selection = serializers.ListField(child=serializers.CharField(), required=False)


class ColumnConfigSerializer(serializers.Serializer):
    columns = serializers.ListField(child=serializers.CharField())
