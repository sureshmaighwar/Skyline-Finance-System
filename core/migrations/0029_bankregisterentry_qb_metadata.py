# Generated manually for QuickBooks register metadata capture

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0028_journal_entry_void_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="bankregisterentry",
            name="qb_extra",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="bankregisterentry",
            name="ref_number",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
    ]
