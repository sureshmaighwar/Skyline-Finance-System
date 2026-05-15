from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0004_head_clearance_and_currency_arabic_name"),
    ]

    operations = [
        migrations.AddField(
            model_name="paymentclearance",
            name="ceo_comment",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="paymentclearance",
            name="ceo_rejection_reason",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="paymentclearance",
            name="ceo_approved_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="paymentclearance",
            name="ceo_approved_by_id",
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="paymentclearance",
            name="head_resubmission_count",
            field=models.IntegerField(default=0),
        ),
        migrations.AlterField(
            model_name="paymentclearance",
            name="clearance_status",
            field=models.CharField(
                choices=[
                    ("pending_team", "Pending Team"),
                    ("approved_team", "Approved Team"),
                    ("pending_head", "Pending Head"),
                    ("approved_head", "Approved Head"),
                    ("rejected", "Rejected"),
                    ("ceo_approved", "CEO Approved"),
                    ("ceo_rejected", "CEO Rejected"),
                    ("returned_to_head", "Returned to Head"),
                ],
                default="pending_team",
                max_length=30,
            ),
        ),
    ]
