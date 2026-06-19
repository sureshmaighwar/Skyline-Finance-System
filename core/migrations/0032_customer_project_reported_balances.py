"""QuickBooks snapshot income/cost/profit on CustomerProject."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0031_expense_line_customer_project"),
    ]

    operations = [
        migrations.AddField(
            model_name="customerproject",
            name="reported_costs",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="customerproject",
            name="reported_income",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="customerproject",
            name="reported_profit",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
    ]
