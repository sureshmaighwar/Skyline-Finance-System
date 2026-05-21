"""Managed table for receptionist soft-delete of transactions."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0006_security_audit_log"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReceptionistTransactionMeta",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("transaction_log_id", models.BigIntegerField(db_index=True, unique=True)),
                ("is_hidden", models.BooleanField(default=False)),
                ("hidden_reason", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "core_receptionisttransactionmeta",
                "managed": True,
            },
        ),
    ]
