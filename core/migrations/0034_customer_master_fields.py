"""Expand core_customer for QuickBooks-style customer master."""

from django.db import migrations, models
import django.db.models.deletion
from decimal import Decimal


def copy_name_to_display_name(apps, schema_editor):
    Customer = apps.get_model("core", "Customer")
    for row in Customer.objects.all().iterator():
        if not row.display_name:
            row.display_name = row.name or ""
            row.save(update_fields=["display_name"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0033_supplier_reported_open_balance"),
    ]

    operations = [
        migrations.AddField(
            model_name="customer",
            name="display_name",
            field=models.CharField(default="", max_length=255),
        ),
        migrations.RunPython(copy_name_to_display_name, migrations.RunPython.noop),
        migrations.AddField(
            model_name="customer",
            name="title",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
        migrations.AddField(
            model_name="customer",
            name="first_name",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="middle_name",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="last_name",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="suffix",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
        migrations.AddField(
            model_name="customer",
            name="company_name",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="customer",
            name="email",
            field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="customer",
            name="phone",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
        migrations.AddField(
            model_name="customer",
            name="mobile",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
        migrations.AddField(
            model_name="customer",
            name="fax",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
        migrations.AddField(
            model_name="customer",
            name="email_cc",
            field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="customer",
            name="email_bcc",
            field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AddField(
            model_name="customer",
            name="other",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="website",
            field=models.URLField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="customer",
            name="is_sub_customer",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="customer",
            name="parent_customer",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="sub_customers",
                to="core.customer",
            ),
        ),
        migrations.AddField(
            model_name="customer",
            name="billing_address_line_1",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="customer",
            name="billing_address_line_2",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="customer",
            name="billing_city",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="billing_province",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="billing_postal_code",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="customer",
            name="billing_country",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="shipping_same_as_billing",
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name="customer",
            name="shipping_address_line_1",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="customer",
            name="shipping_address_line_2",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
        migrations.AddField(
            model_name="customer",
            name="shipping_city",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="shipping_province",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="shipping_postal_code",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="customer",
            name="shipping_country",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="payment_term",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="customers",
                to="core.billpaymentterm",
            ),
        ),
        migrations.AddField(
            model_name="customer",
            name="primary_payment_method",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="customers",
                to="core.expensepaymentmethod",
            ),
        ),
        migrations.AddField(
            model_name="customer",
            name="sales_form_delivery",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="customer",
            name="invoice_language",
            field=models.CharField(blank=True, default="en", max_length=20),
        ),
        migrations.AddField(
            model_name="customer",
            name="sales_tax_registration",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.AddField(
            model_name="customer",
            name="opening_balance",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="customer",
            name="opening_balance_as_of",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="customer",
            name="notes",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="customer",
            name="created_by",
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name="customers_created",
                to="core.user",
            ),
        ),
        migrations.AddField(
            model_name="customer",
            name="updated_by",
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name="customers_updated",
                to="core.user",
            ),
        ),
        migrations.AddIndex(
            model_name="customer",
            index=models.Index(fields=["display_name"], name="core_custom_display_6a8f2d_idx"),
        ),
        migrations.AddIndex(
            model_name="customer",
            index=models.Index(fields=["company_name"], name="core_custom_company_9b1c4e_idx"),
        ),
        migrations.AddIndex(
            model_name="customer",
            index=models.Index(fields=["email"], name="core_custom_email_2f7a91_idx"),
        ),
    ]
