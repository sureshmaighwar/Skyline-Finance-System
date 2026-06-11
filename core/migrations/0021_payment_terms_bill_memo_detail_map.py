from django.db import migrations, models

PAYMENT_TERMS = [
    ("Due on receipt", 0),
    ("Net 15", 15),
    ("Net 30", 30),
    ("Net 60", 60),
]

LEGACY_DETAIL_MAP = {
    "furniture": "furniture_and_fixtures",
    "equipment": "machinery_and_equipment",
    "service_income": "service_fee_income",
    "operating_expense": "office_general_administrative",
    "cogs": "cost_of_labor_cos",
}


def seed_payment_terms(apps, schema_editor):
    BillPaymentTerm = apps.get_model("core", "BillPaymentTerm")
    for name, days in PAYMENT_TERMS:
        BillPaymentTerm.objects.get_or_create(name=name, defaults={"days": days, "is_active": True})


def map_legacy_detail_types(apps, schema_editor):
    BankAccount = apps.get_model("core", "BankAccount")
    for row in BankAccount.objects.all():
        mapped = LEGACY_DETAIL_MAP.get(row.detail_type or "")
        if mapped:
            row.detail_type = mapped
            row.save(update_fields=["detail_type"])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0020_alter_billattachment_file_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="billcategoryline",
            name="line_memo",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.AddField(
            model_name="billitemline",
            name="line_memo",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.RunPython(seed_payment_terms, migrations.RunPython.noop),
        migrations.RunPython(map_legacy_detail_types, migrations.RunPython.noop),
    ]
