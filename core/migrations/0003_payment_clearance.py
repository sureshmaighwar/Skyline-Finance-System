from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_create_managed_tables_if_missing"),
    ]

    operations = [
        migrations.CreateModel(
            name="PaymentClearance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_cleared", models.BooleanField(default=False)),
                (
                    "clearance_status",
                    models.CharField(
                        choices=[
                            ("pending_team", "Pending Team"),
                            ("approved_team", "Approved Team"),
                            ("pending_head", "Pending Head"),
                            ("approved_head", "Approved Head"),
                            ("rejected", "Rejected"),
                        ],
                        default="pending_team",
                        max_length=30,
                    ),
                ),
                ("payer_name", models.CharField(blank=True, max_length=150)),
                ("payee_name", models.CharField(blank=True, max_length=150)),
                ("cleared_at", models.DateTimeField(blank=True, null=True)),
                ("uncheck_reason", models.TextField(blank=True, null=True)),
                ("cleared_by_team_id", models.BigIntegerField(blank=True, null=True)),
                ("cleared_by_head_id", models.BigIntegerField(blank=True, null=True)),
                ("history", models.JSONField(blank=True, default=list)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "transaction_log",
                    models.ForeignKey(
                        db_column="transaction_log_id",
                        db_constraint=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="clearance_records",
                        to="core.transactionslog",
                    ),
                ),
            ],
            options={
                "db_table": "core_paymentclearance",
                "managed": True,
                "indexes": [
                    models.Index(fields=["clearance_status"], name="paymentclearance_status_idx"),
                    models.Index(fields=["is_cleared"], name="paymentclearance_cleared_idx"),
                    models.Index(fields=["updated_at"], name="paymentclearance_updated_idx"),
                ],
                "unique_together": {("transaction_log",)},
            },
        ),
    ]
