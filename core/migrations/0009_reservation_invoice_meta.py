"""Managed table for walk-in reservation guest invoice currency."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0008_subtransaction_and_transaction_rate"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReservationInvoiceMeta",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reservation_id", models.BigIntegerField(db_index=True, unique=True)),
                ("currency_code", models.CharField(max_length=10)),
                ("invoice_amount", models.DecimalField(decimal_places=2, max_digits=12)),
                ("rate_to_egp", models.DecimalField(decimal_places=4, max_digits=14)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "core_reservationinvoicemeta",
                "managed": True,
            },
        ),
    ]
