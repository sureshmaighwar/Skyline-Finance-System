"""Serializers for QuickBooks-style accounting documents."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from rest_framework import serializers

from core.models import Bill

TWO = Decimal("0.01")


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
    name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    display_name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    currency_id = serializers.IntegerField(required=False, allow_null=True)
    title = serializers.CharField(required=False, allow_blank=True, max_length=50)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    middle_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    suffix = serializers.CharField(required=False, allow_blank=True, max_length=50)
    company_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=50)
    mobile = serializers.CharField(required=False, allow_blank=True, max_length=50)
    fax = serializers.CharField(required=False, allow_blank=True, max_length=50)
    email_cc = serializers.EmailField(required=False, allow_blank=True)
    email_bcc = serializers.EmailField(required=False, allow_blank=True)
    other = serializers.CharField(required=False, allow_blank=True, max_length=100)
    website = serializers.URLField(required=False, allow_blank=True)
    is_sub_customer = serializers.BooleanField(required=False, default=False)
    parent_customer_id = serializers.IntegerField(required=False, allow_null=True)
    billing_address_line_1 = serializers.CharField(required=False, allow_blank=True, max_length=255)
    billing_address_line_2 = serializers.CharField(required=False, allow_blank=True, max_length=255)
    billing_city = serializers.CharField(required=False, allow_blank=True, max_length=100)
    billing_province = serializers.CharField(required=False, allow_blank=True, max_length=100)
    billing_postal_code = serializers.CharField(required=False, allow_blank=True, max_length=20)
    billing_country = serializers.CharField(required=False, allow_blank=True, max_length=100)
    shipping_same_as_billing = serializers.BooleanField(required=False, default=True)
    shipping_address_line_1 = serializers.CharField(required=False, allow_blank=True, max_length=255)
    shipping_address_line_2 = serializers.CharField(required=False, allow_blank=True, max_length=255)
    shipping_city = serializers.CharField(required=False, allow_blank=True, max_length=100)
    shipping_province = serializers.CharField(required=False, allow_blank=True, max_length=100)
    shipping_postal_code = serializers.CharField(required=False, allow_blank=True, max_length=20)
    shipping_country = serializers.CharField(required=False, allow_blank=True, max_length=100)
    payment_term_id = serializers.IntegerField(required=False, allow_null=True)
    primary_payment_method_id = serializers.IntegerField(required=False, allow_null=True)
    sales_form_delivery = serializers.CharField(required=False, allow_blank=True, max_length=20)
    invoice_language = serializers.CharField(required=False, allow_blank=True, max_length=20)
    sales_tax_registration = serializers.CharField(required=False, allow_blank=True, max_length=100)
    opening_balance = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0")
    )
    opening_balance_as_of = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        display = (attrs.get("display_name") or attrs.get("name") or "").strip()
        if not display and not self.partial:
            raise serializers.ValidationError({"display_name": "Customer display name is required."})
        if display:
            attrs["display_name"] = display
        parent_id = attrs.get("parent_customer_id")
        if attrs.get("is_sub_customer") and not parent_id:
            raise serializers.ValidationError({"parent_customer_id": "Parent customer is required for sub-customers."})
        return attrs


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

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        chart_id = attrs.get("chart_account_id")
        category_id = attrs.get("category_id")
        if chart_id:
            attrs["category_id"] = None
            from core.models import BankAccount

            if not BankAccount.objects.filter(pk=chart_id).exists():
                raise serializers.ValidationError({"chart_account_id": "Chart account not found."})
        elif category_id:
            from core.models import ExpenseCategory

            if not ExpenseCategory.objects.filter(pk=category_id).exists():
                raise serializers.ValidationError({"category_id": "Expense category not found."})
        return attrs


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
        choices=[Bill.AMOUNTS_EXCLUSIVE, Bill.AMOUNTS_INCLUSIVE, Bill.AMOUNTS_OUT_OF_SCOPE],
        default=Bill.AMOUNTS_EXCLUSIVE,
    )
    memo = serializers.CharField(required=False, allow_blank=True)
    category_lines = BillCategoryLineWriteSerializer(many=True, required=False, default=list)
    item_lines = BillItemLineWriteSerializer(many=True, required=False, default=list)

    def validate(self, attrs):
        if attrs.get("payment_term_id") and not attrs.get("term_id"):
            attrs["term_id"] = attrs["payment_term_id"]
        if not attrs.get("currency_id"):
            raise serializers.ValidationError({"currency_id": "Currency is required."})

        cat_raw = attrs.get("category_lines") or []
        items_raw = attrs.get("item_lines") or []
        cat: list[dict[str, Any]] = []
        for row in cat_raw:
            amount = Decimal(str(row.get("amount") or "0")).quantize(TWO, rounding=ROUND_HALF_UP)
            if amount > 0:
                cat.append(row)
        items: list[dict[str, Any]] = []
        for row in items_raw:
            qty = Decimal(str(row.get("qty") or "1"))
            rate = Decimal(str(row.get("rate") or "0"))
            amount = Decimal(str(row.get("amount") or "0")).quantize(TWO, rounding=ROUND_HALF_UP)
            if amount <= 0:
                amount = (qty * rate).quantize(TWO, rounding=ROUND_HALF_UP)
            if amount > 0:
                items.append(row)

        attrs["category_lines"] = cat
        attrs["item_lines"] = items
        if not cat and not items:
            raise serializers.ValidationError("At least one category or item line is required.")

        for index, row in enumerate(cat):
            if not row.get("chart_account_id") and not row.get("category_id"):
                raise serializers.ValidationError(
                    {"category_lines": f"Line {index + 1} requires a category account."}
                )

        from core.accounting_docs_services import compute_bill_totals

        totals = compute_bill_totals(cat, items, amounts_are=attrs.get("amounts_are", Bill.AMOUNTS_EXCLUSIVE))
        if totals["total"] <= 0:
            raise serializers.ValidationError({"category_lines": "Bill total must be greater than zero."})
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


class InvoiceLineWriteSerializer(serializers.Serializer):
    service_date = serializers.DateField(required=False, allow_null=True)
    product_service_id = serializers.IntegerField(required=False, allow_null=True)
    description = serializers.CharField(required=False, allow_blank=True, max_length=500)
    qty = serializers.DecimalField(max_digits=14, decimal_places=4, required=False, default=Decimal("1"))
    rate = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    tax_rate_id = serializers.IntegerField(required=False, allow_null=True)
    sort_order = serializers.IntegerField(required=False, default=0)


class InvoiceWriteSerializer(serializers.Serializer):
    customer_room_id = serializers.IntegerField(required=False, allow_null=True)
    customer_unit_label = serializers.CharField(required=False, allow_blank=True, max_length=255)
    customer_email = serializers.EmailField(required=False, allow_blank=True)
    bill_to = serializers.CharField(required=False, allow_blank=True)
    invoice_no = serializers.CharField(required=False, allow_blank=True, max_length=50)
    invoice_date = serializers.DateField()
    due_date = serializers.DateField(required=False, allow_null=True)
    term_id = serializers.IntegerField(required=False, allow_null=True)
    payment_term_id = serializers.IntegerField(required=False, allow_null=True)
    currency_id = serializers.IntegerField()
    exchange_rate = serializers.DecimalField(max_digits=14, decimal_places=6, required=False, allow_null=True)
    amounts_are = serializers.ChoiceField(
        choices=[
            "exclusive",
            "inclusive",
            "out_of_scope",
        ],
        default="exclusive",
    )
    discount_type = serializers.ChoiceField(choices=["percent", "amount"], default="percent")
    discount_value = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    deposit_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=Decimal("0"))
    note_to_customer = serializers.CharField(required=False, allow_blank=True)
    statement_memo = serializers.CharField(required=False, allow_blank=True)
    memo = serializers.CharField(required=False, allow_blank=True)
    form_settings = serializers.JSONField(required=False)
    lines = InvoiceLineWriteSerializer(many=True)

    def validate(self, attrs):
        if attrs.get("payment_term_id") and not attrs.get("term_id"):
            attrs["term_id"] = attrs["payment_term_id"]
        if not attrs.get("lines"):
            raise serializers.ValidationError({"lines": "At least one invoice line is required."})
        if not attrs.get("customer_room_id") and not (attrs.get("customer_unit_label") or "").strip():
            raise serializers.ValidationError({"customer_room_id": "Customer (room or unit) is required."})
        return attrs


class InvoicePaymentLineWriteSerializer(serializers.Serializer):
    invoice_id = serializers.IntegerField()
    credit_applied = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, default=Decimal("0")
    )
    payment_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0"))


class InvoicePaymentWriteSerializer(serializers.Serializer):
    customer_room_id = serializers.IntegerField(required=False, allow_null=True)
    customer_unit_label = serializers.CharField(required=False, allow_blank=True, max_length=255)
    customer_email = serializers.EmailField(required=False, allow_blank=True)
    send_later = serializers.BooleanField(required=False, default=False)
    payment_date = serializers.DateField()
    payment_method_id = serializers.IntegerField(required=False, allow_null=True)
    reference_no = serializers.CharField(required=False, allow_blank=True, max_length=100)
    deposit_account_id = serializers.IntegerField()
    amount_received = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    currency_id = serializers.IntegerField()
    exchange_rate = serializers.DecimalField(max_digits=14, decimal_places=6, required=False, allow_null=True)
    memo = serializers.CharField(required=False, allow_blank=True)
    lines = InvoicePaymentLineWriteSerializer(many=True, required=False, default=list)


class ProjectWriteSerializer(serializers.Serializer):
    customer_id = serializers.IntegerField()
    name = serializers.CharField(max_length=255)
    status = serializers.ChoiceField(
        choices=["in_progress", "completed", "cancelled"],
        required=False,
        default="in_progress",
    )
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    external_ref = serializers.CharField(required=False, allow_blank=True, max_length=100)
    budget_amount = serializers.DecimalField(
        max_digits=14, decimal_places=2, required=False, allow_null=True
    )
    room_id = serializers.IntegerField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False, default=True)
