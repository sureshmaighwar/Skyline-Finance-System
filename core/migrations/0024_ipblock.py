# Generated migration for core_ipblock table.

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_alter_bankregisterentry_source_type_invoice_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="IpBlock",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ip_address", models.GenericIPAddressField(db_index=True, unique=True)),
                ("reason", models.CharField(blank=True, max_length=255)),
                ("is_auto", models.BooleanField(default=False)),
                ("blocked_until", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        db_column="created_by_id",
                        null=True,
                        on_delete=django.db.models.deletion.DO_NOTHING,
                        related_name="ip_blocks_created",
                        to="core.user",
                    ),
                ),
            ],
            options={
                "db_table": "core_ipblock",
                "ordering": ("-created_at",),
                "managed": True,
            },
        ),
    ]
