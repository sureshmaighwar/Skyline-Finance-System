"""Serializers for bank accounts module."""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from core.bank_constants import (
    ACCOUNT_TYPE_CODES,
    DETAIL_TYPES_BY_ACCOUNT,
    SIDE_CHOICES,
    TRANSACTION_KIND_CHOICES,
)


class BankAccountWriteSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    account_type = serializers.CharField(max_length=64)
    detail_type = serializers.CharField(required=False, allow_blank=True, default="")
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    is_subaccount = serializers.BooleanField(required=False, default=False)
    currency_id = serializers.IntegerField()
    starting_balance = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    balance_as_of_date = serializers.DateField(required=False, allow_null=True)
    receptionist_register = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs):
        account_type = attrs.get("account_type") or ""
        if account_type not in ACCOUNT_TYPE_CODES:
            raise serializers.ValidationError({"account_type": "Invalid account type."})
        detail = (attrs.get("detail_type") or "").strip()
        allowed = {code for code, _ in DETAIL_TYPES_BY_ACCOUNT.get(account_type, [])}
        if detail and allowed and detail not in allowed:
            raise serializers.ValidationError({"detail_type": "Invalid detail type for account type."})
        if attrs.get("is_subaccount") and not attrs.get("parent_id"):
            raise serializers.ValidationError({"parent_id": "Parent account is required for subaccounts."})
        return attrs


class BankRegisterEntryWriteSerializer(serializers.Serializer):
    entry_date = serializers.DateField()
    transaction_type_id = serializers.IntegerField()
    unit_room_id = serializers.IntegerField(required=False, allow_null=True)
    unit_label = serializers.CharField(required=False, allow_blank=True, allow_null=True, default="")
    memo = serializers.CharField(required=False, allow_blank=True, default="")
    category_id = serializers.IntegerField(required=False, allow_null=True)
    chart_account_id = serializers.IntegerField(required=False, allow_null=True)
    side = serializers.ChoiceField(choices=[c[0] for c in SIDE_CHOICES])
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    product_service_id = serializers.IntegerField(required=False, allow_null=True)
    entry_currency_id = serializers.IntegerField(required=False, allow_null=True)
    exchange_rate = serializers.DecimalField(
        max_digits=14, decimal_places=6, required=False, allow_null=True
    )

    def validate(self, attrs):
        if attrs.get("unit_label") is None:
            attrs["unit_label"] = ""
        raw_amount = attrs.get("amount")
        if raw_amount is not None and abs(Decimal(str(raw_amount))) <= 0:
            raise serializers.ValidationError({"amount": "Amount cannot be zero."})
        return attrs


class BankTransactionTypeWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    kind = serializers.ChoiceField(choices=[c[0] for c in TRANSACTION_KIND_CHOICES], default="other")
    is_active = serializers.BooleanField(required=False, default=True)


class BankProductServiceWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    is_active = serializers.BooleanField(required=False, default=True)
