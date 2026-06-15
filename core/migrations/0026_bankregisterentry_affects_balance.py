from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0025_alter_bankregisterentry_source_type_add_expense"),
    ]

    operations = [
        migrations.AddField(
            model_name="bankregisterentry",
            name="affects_balance",
            field=models.BooleanField(default=True),
        ),
    ]
