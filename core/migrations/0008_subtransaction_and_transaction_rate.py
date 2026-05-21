"""Managed tables for accounting sub-transactions and per-transaction FX rates."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0007_receptionist_transaction_meta"),
    ]

    operations = [
        migrations.CreateModel(
            name="TransactionRate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("rate", models.DecimalField(decimal_places=10, max_digits=18)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "transaction_log",
                    models.OneToOneField(
                        db_column="transaction_log_id",
                        db_constraint=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="accounting_rate",
                        to="core.transactionslog",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        blank=True,
                        db_column="updated_by_id",
                        db_constraint=False,
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="transaction_rates_updated",
                        to="core.user",
                    ),
                ),
            ],
            options={
                "db_table": "core_transaction_rate",
                "managed": True,
            },
        ),
        migrations.CreateModel(
            name="SubTransaction",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("amount_egp", models.DecimalField(decimal_places=2, max_digits=12)),
                ("split_date", models.DateField()),
                (
                    "status",
                    models.CharField(
                        choices=[("pending", "Pending"), ("cleared", "Cleared")],
                        default="pending",
                        max_length=20,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        db_column="created_by_id",
                        db_constraint=False,
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="sub_transactions_created",
                        to="core.user",
                    ),
                ),
                (
                    "parent_transaction_log",
                    models.ForeignKey(
                        db_column="parent_transaction_log_id",
                        db_constraint=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="sub_transactions",
                        to="core.transactionslog",
                    ),
                ),
            ],
            options={
                "db_table": "core_subtransaction",
                "managed": True,
            },
        ),
        migrations.AddIndex(
            model_name="subtransaction",
            index=models.Index(fields=["parent_transaction_log"], name="subtxn_parent_idx"),
        ),
        migrations.AddIndex(
            model_name="subtransaction",
            index=models.Index(fields=["split_date"], name="subtxn_split_date_idx"),
        ),
    ]
