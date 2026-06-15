from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0024_ipblock"),
    ]

    operations = [
        migrations.AlterField(
            model_name="bankregisterentry",
            name="source_type",
            field=models.CharField(
                choices=[
                    ("manual", "Manual"),
                    ("receptionist", "Receptionist"),
                    ("journal", "Journal"),
                    ("transfer", "Transfer"),
                    ("bill_payment", "Bill Payment"),
                    ("invoice_payment", "Invoice Payment"),
                    ("expense", "Expense"),
                ],
                default="manual",
                max_length=20,
            ),
        ),
    ]
