"""Serializers for expenses module."""

from __future__ import annotations

from rest_framework import serializers

from core.models import Expense


class ExpenseLineWriteSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False)
    category_id = serializers.IntegerField(required=False, allow_null=True)
    chart_account_id = serializers.IntegerField(required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True, max_length=500)
    line_memo = serializers.CharField(required=False, allow_blank=True, max_length=500)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    tax_rate_id = serializers.IntegerField(required=False, allow_null=True)
    billable = serializers.BooleanField(required=False, default=False)
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    project_id = serializers.IntegerField(required=False, allow_null=True)
    project_room_id = serializers.IntegerField(required=False, allow_null=True)
    sort_order = serializers.IntegerField(required=False, default=0)


class ExpenseCreateUpdateSerializer(serializers.Serializer):
    ref_no = serializers.IntegerField(required=False)
    payee_room_id = serializers.IntegerField(required=False, allow_null=True)
    supplier_id = serializers.IntegerField(required=False, allow_null=True)
    payment_account_id = serializers.IntegerField()
    payment_date = serializers.DateField()
    payment_method_id = serializers.IntegerField(required=False, allow_null=True)
    currency_id = serializers.IntegerField()
    tax_mode = serializers.ChoiceField(
        choices=[Expense.TAX_EXCLUSIVE, Expense.TAX_INCLUSIVE, Expense.TAX_OUT_OF_SCOPE],
        default=Expense.TAX_EXCLUSIVE,
    )
    memo = serializers.CharField(required=False, allow_blank=True)
    lines = ExpenseLineWriteSerializer(many=True)

    def validate(self, attrs):
        if not attrs.get("payee_room_id") and not attrs.get("supplier_id"):
            raise serializers.ValidationError({"payee_room_id": "Payee or supplier is required."})
        lines = attrs.get("lines") or []
        if not lines or not any(ln.get("category_id") for ln in lines):
            raise serializers.ValidationError({"lines": "At least one category line is required."})
        if not any((ln.get("amount") or 0) > 0 for ln in lines):
            raise serializers.ValidationError({"lines": "At least one line must have an amount greater than zero."})
        return attrs


class ExpenseBulkDeleteSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False)


class ExpenseListingCategorySerializer(serializers.Serializer):
    category_id = serializers.IntegerField(required=False, allow_null=True)


class ExpensePaymentAccountWriteSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)
    name = serializers.CharField(max_length=255)
    currency_id = serializers.IntegerField()
    is_active = serializers.BooleanField(required=False, default=True)


class ExpenseCategoryWriteSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20)
    name = serializers.CharField(max_length=255)
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, default=True)


class ExpenseTaxRateWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    rate_percent = serializers.DecimalField(max_digits=6, decimal_places=2)
    is_active = serializers.BooleanField(required=False, default=True)


class ExpensePaymentMethodWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    is_active = serializers.BooleanField(required=False, default=True)
