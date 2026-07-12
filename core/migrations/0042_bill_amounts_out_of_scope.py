from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0041_fx_enrichment_fields"),
    ]

    operations = [
        migrations.AlterField(
            model_name="bill",
            name="amounts_are",
            field=models.CharField(
                choices=[
                    ("exclusive", "Exclusive"),
                    ("inclusive", "Inclusive"),
                    ("out_of_scope", "Out of Scope"),
                ],
                default="exclusive",
                max_length=20,
            ),
        ),
    ]
