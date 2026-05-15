from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_payment_clearance"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymentclearance",
            name="head_received_from_name",
            field=models.CharField(blank=True, max_length=150),
        ),
        migrations.AddField(
            model_name="paymentclearance",
            name="head_received_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="currency",
            name="arabic_name",
            field=models.CharField(blank=True, max_length=100),
        ),
    ]
