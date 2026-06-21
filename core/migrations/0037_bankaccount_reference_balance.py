"""QuickBooks reference balance on BankAccount (separate from live starting_balance)."""

from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0036_import_run_and_raw_ledger_row"),
    ]

    operations = [
        migrations.AddField(
            model_name="bankaccount",
            name="reference_balance",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                default=Decimal("0"),
                max_digits=14,
            ),
        ),
    ]
