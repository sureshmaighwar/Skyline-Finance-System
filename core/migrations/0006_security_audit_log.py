"""Append-only security audit log (managed table)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0005_ceo_clearance_workflow"),
    ]

    operations = [
        migrations.CreateModel(
            name="SecurityAuditLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "actor_label",
                    models.CharField(
                        blank=True,
                        help_text="Masked identifier if user FK cannot be set",
                        max_length=254,
                    ),
                ),
                ("ip_address", models.GenericIPAddressField(blank=True, null=True)),
                ("user_agent", models.CharField(blank=True, max_length=512)),
                ("action", models.CharField(db_index=True, max_length=80)),
                ("resource_type", models.CharField(blank=True, max_length=80)),
                ("resource_id", models.CharField(blank=True, max_length=64)),
                ("success", models.BooleanField(default=True)),
                ("detail", models.TextField(blank=True)),
                ("before_snapshot", models.TextField(blank=True)),
                ("after_snapshot", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        db_column="user_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="security_audit_logs",
                        to="core.user",
                    ),
                ),
            ],
            options={
                "db_table": "core_securityauditlog",
                "ordering": ("-created_at",),
                "managed": True,
            },
        ),
    ]
