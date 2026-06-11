from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0018_accounting_docs"),
    ]

    operations = [
        migrations.AddField(
            model_name="expensetaxrate",
            name="kind",
            field=models.CharField(default="both", max_length=20),
        ),
        migrations.AddIndex(
            model_name="bankregisterentry",
            index=models.Index(fields=["bank_account", "entry_date"], name="bank_reg_acct_date_idx"),
        ),
    ]
