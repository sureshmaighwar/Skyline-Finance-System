"""QuickBooks Suppliers.xls snapshot open balance on Supplier."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0032_customer_project_reported_balances"),
    ]

    operations = [
        migrations.AddField(
            model_name="supplier",
            name="reported_open_balance",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
