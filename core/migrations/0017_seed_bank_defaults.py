from django.db import migrations


def seed(apps, schema_editor):
    from core import bank_services

    bank_services.seed_bank_defaults()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0016_bank_accounts"),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
