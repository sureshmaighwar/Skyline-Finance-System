"""Add per-entry FX snapshot fields to bank register entries."""

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0039_alter_bankregisterentry_source_type"),
    ]

    operations = [
        migrations.AddField(
            model_name="bankregisterentry",
            name="entry_currency",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="register_entries_as_entry_currency",
                to="core.currency",
            ),
        ),
        migrations.AddField(
            model_name="bankregisterentry",
            name="exchange_rate",
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="bankregisterentry",
            name="foreign_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
