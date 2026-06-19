"""Add void audit fields on journal entries."""

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0027_expense_supplier_fk"),
    ]

    operations = [
        migrations.AddField(
            model_name="journalentry",
            name="voided_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="journalentry",
            name="voided_by",
            field=models.ForeignKey(
                blank=True,
                db_constraint=False,
                null=True,
                on_delete=django.db.models.deletion.DO_NOTHING,
                related_name="journal_entries_voided",
                to="core.user",
            ),
        ),
    ]
