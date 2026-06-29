from django.db import migrations


def seed(apps, schema_editor):
    Currency = apps.get_model("core", "Currency")
    ExpensePaymentAccount = apps.get_model("core", "ExpensePaymentAccount")
    ExpenseTaxRate = apps.get_model("core", "ExpenseTaxRate")
    ExpensePaymentMethod = apps.get_model("core", "ExpensePaymentMethod")

    egp = Currency.objects.filter(code__iexact="EGP").first()
    if egp and not ExpensePaymentAccount.objects.filter(code="11107").exists():
        ExpensePaymentAccount.objects.create(code="11107", name="Units Rental Revenue", currency=egp, is_active=True)
    for name, rate in [("Out of scope", 0), ("VAT 14%", 14)]:
        ExpenseTaxRate.objects.get_or_create(name=name, defaults={"rate_percent": rate, "is_active": True})
    for name in ["Cash", "Card", "Bank transfer"]:
        ExpensePaymentMethod.objects.get_or_create(name=name, defaults={"is_active": True})


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0014_expenses_module"),
    ]

    operations = [
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
