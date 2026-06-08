from django.db import migrations


def seed(apps, schema_editor):
    from core import expense_services

    expense_services.seed_expense_defaults()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0014_expenses_module"),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
