"""FX enrichment fields on register entries and optional EGP reference on COA."""

from decimal import Decimal

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0040_bankregisterentry_fx_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="bankaccount",
            name="reference_balance_egp",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="bankregisterentry",
            name="foreign_debit",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="bankregisterentry",
            name="foreign_credit",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="bankregisterentry",
            name="line_currency",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="register_entries_as_line_currency",
                to="core.currency",
            ),
        ),
        migrations.AlterField(
            model_name="importrun",
            name="mode",
            field=models.CharField(
                choices=[
                    ("initial_migration", "Initial migration"),
                    ("incremental", "Incremental"),
                    ("foreign_currency_enrichment", "Foreign currency enrichment"),
                ],
                default="incremental",
                max_length=32,
            ),
        ),
    ]
