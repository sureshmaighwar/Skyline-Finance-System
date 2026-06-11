"""Serializers for QuickBooks-style accounting documents."""

from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from core.models import Bill


class JournalEntryLineWriteSerializer(serializers.Serializer):
    line_no = serializers.IntegerField(required=False, default=1)
    bank_account_id = serializers.IntegerField()
    debit = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    credit = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    description = serializers.CharField(required=False, allow_blank=True, max_length=500)
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    project_id = serializers.IntegerField(required=False, allow_null=True)
    tax_rate_id = serializers.IntegerField(required=False, allow_null=True)


class JournalEntryWriteSerializer(serializers.Serializer):
    journal_no = serializers.IntegerField(required=False)
    journal_date = serializers.DateField()
    currency_id = serializers.IntegerField()
    exchange_rate = serializers.DecimalField(max_digits=14, decimal_places=6, required=False, allow_null=True)
    memo = serializers.CharField(required=False, allow_blank=True)
    lines = JournalEntryLineWriteSerializer(many=True)
    post = serializers.BooleanField(required=False, default=True)

    def validate_lines(self, value):
        if not value:
            raise serializers.ValidationError("At least one journal line is required.")
        return value


class BankTransferWriteSerializer(serializers.Serializer):
    from_account_id = serializers.IntegerField()
    to_account_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    currency_id = serializers.IntegerField()
    exchange_rate = serializers.DecimalField(max_digits=14, decimal_places=6, required=False, allow_null=True)
    transfer_date = serializers.DateField()
    memo = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        if attrs["from_account_id"] == attrs["to_account_id"]:
            raise serializers.ValidationError({"to_account_id": "From and to accounts must differ."})
        return attrs


class BillPaymentTermWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    days = serializers.IntegerField(min_value=0, required=False, default=0)
    is_active = serializers.BooleanField(required=False, default=True)


class SupplierWriteSerializer(serializers.Serializer):
    currency_id = serializers.IntegerField()
    currency_locked = serializers.BooleanField(required=False, default=False)
    title = serializers.CharField(required=False, allow_blank=True, max_length=50)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    middle_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    suffix = serializers.CharField(required=False, allow_blank=True, max_length=50)
    display_name = serializers.CharField(max_length=255)
    company_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=50)
    mobile = serializers.CharField(required=False, allow_blank=True, max_length=50)
    fax = serializers.CharField(required=False, allow_blank=True, max_length=50)
    other = serializers.CharField(required=False, allow_blank=True, max_length=100)
    website = serializers.URLField(required=False, allow_blank=True)
    email_cc = serializers.EmailField(required=False, allow_blank=True)
    email_bcc = serializers.EmailField(required=False, allow_blank=True)
    street_address_1 = serializers.CharField(required=False, allow_blank=True, max_length=255)
    street_address_2 = serializers.CharField(required=False, allow_blank=True, max_length=255)
    city = serializers.CharField(required=False, allow_blank=True, max_length=100)
    province = serializers.CharField(required=False, allow_blank=True, max_length=100)
    postal_code = serializers.CharField(required=False, allow_blank=True, max_length=20)
    country = serializers.CharField(required=False, allow_blank=True, max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True)
    business_id_no = serializers.CharField(required=False, allow_blank=True, max_length=100)
    cost_rate_per_hr = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, allow_null=True
    )
    billing_rate_per_hr = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, allow_null=True
    )
    payment_term_id = serializers.IntegerField(required=False, allow_null=True)
    account_no = serializers.CharField(required=False, allow_blank=True, max_length=100)
    default_expense_category_id = serializers.IntegerField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, default=True)


class CustomerWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    currency_id = serializers.IntegerField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, default=True)


class BillCategoryLineWriteSerializer(serializers.Serializer):
    category_id = serializers.IntegerField(required=False, allow_null=True)
    chart_account_id = serializers.IntegerField(required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True, max_length=500)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    tax_rate_id = serializers.IntegerField(required=False, allow_null=True)
    billable = serializers.BooleanField(required=False, default=False)
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    project_id = serializers.IntegerField(required=False, allow_null=True)
    line_memo = serializers.CharField(required=False, allow_blank=True, max_length=500)
    sort_order = serializers.IntegerField(required=False, default=0)


class BillItemLineWriteSerializer(serializers.Serializer):
    product_service_id = serializers.IntegerField(required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True, max_length=500)
    qty = serializers.DecimalField(max_digits=14, decimal_places=4, required=False, default=Decimal("1"))
    rate = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    tax_rate_id = serializers.IntegerField(required=False, allow_null=True)
    billable = serializers.BooleanField(required=False, default=False)
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    project_id = serializers.IntegerField(required=False, allow_null=True)
    line_memo = serializers.CharField(required=False, allow_blank=True, max_length=500)
    sort_order = serializers.IntegerField(required=False, default=0)


class BillWriteSerializer(serializers.Serializer):
    supplier_id = serializers.IntegerField()
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    bill_no = serializers.CharField(required=False, allow_blank=True, max_length=50)
    bill_date = serializers.DateField()
    due_date = serializers.DateField(required=False, allow_null=True)
    term_id = serializers.IntegerField(required=False, allow_null=True)
    payment_term_id = serializers.IntegerField(required=False, allow_null=True)
    mailing_address = serializers.CharField(required=False, allow_blank=True)
    currency_id = serializers.IntegerField()
    exchange_rate = serializers.DecimalField(max_digits=14, decimal_places=6, required=False, allow_null=True)
    amounts_are = serializers.ChoiceField(
        choices=[Bill.AMOUNTS_EXCLUSIVE, Bill.AMOUNTS_INCLUSIVE],
        default=Bill.AMOUNTS_EXCLUSIVE,
    )
    memo = serializers.CharField(required=False, allow_blank=True)
    category_lines = BillCategoryLineWriteSerializer(many=True, required=False, default=list)
    item_lines = BillItemLineWriteSerializer(many=True, required=False, default=list)

    def validate(self, attrs):
        if attrs.get("payment_term_id") and not attrs.get("term_id"):
            attrs["term_id"] = attrs["payment_term_id"]
        cat = attrs.get("category_lines") or []
        items = attrs.get("item_lines") or []
        if not cat and not items:
            raise serializers.ValidationError("At least one category or item line is required.")
        return attrs


class BillPaymentLineWriteSerializer(serializers.Serializer):
    bill_id = serializers.IntegerField()
    credit_applied = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, default=Decimal("0")
    )
    payment_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0"))


class BillPaymentWriteSerializer(serializers.Serializer):
    payment_account_id = serializers.IntegerField()
    payment_date = serializers.DateField()
    currency_id = serializers.IntegerField()
    exchange_rate = serializers.DecimalField(max_digits=14, decimal_places=6, required=False, allow_null=True)
    memo = serializers.CharField(required=False, allow_blank=True)
    lines = BillPaymentLineWriteSerializer(many=True)

    def validate_lines(self, value):
        if not value:
            raise serializers.ValidationError("At least one bill payment line is required.")
        return value
