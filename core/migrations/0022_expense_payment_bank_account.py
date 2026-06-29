from django.db import migrations, models
import django.db.models.deletion


def _default_bank_id(BankAccount):
    row = BankAccount.objects.filter(code="11107").first()
    if row:
        return row.id
    row = BankAccount.objects.order_by("code").first()
    if row:
        return row.id
    raise RuntimeError(
        "Cannot migrate expense payment accounts: no BankAccount rows exist. "
        "Apply bank seed migrations first."
    )


def map_expense_payment_accounts(apps, schema_editor):
    Expense = apps.get_model("core", "Expense")
    ExpensePaymentAccount = apps.get_model("core", "ExpensePaymentAccount")
    BankAccount = apps.get_model("core", "BankAccount")

    code_to_bank = {ba.code: ba.id for ba in BankAccount.objects.all()}
    epa_to_bank: dict[int, int] = {}
    for epa in ExpensePaymentAccount.objects.all():
        bank_id = code_to_bank.get(epa.code)
        if bank_id:
            epa_to_bank[epa.id] = bank_id

    if not Expense.objects.exists():
        return

    fallback_bank_id = _default_bank_id(BankAccount)
    pending: list = []
    for expense in Expense.objects.all().iterator():
        old_id = expense.payment_account_id
        new_id = epa_to_bank.get(old_id) if old_id else None
        if new_id is None:
            new_id = fallback_bank_id
        if expense.payment_bank_account_id != new_id:
            expense.payment_bank_account_id = new_id
            pending.append(expense)
        if len(pending) >= 500:
            Expense.objects.bulk_update(pending, ["payment_bank_account_id"], batch_size=500)
            pending.clear()
    if pending:
        Expense.objects.bulk_update(pending, ["payment_bank_account_id"], batch_size=500)

    Expense.objects.filter(payment_bank_account_id__isnull=True).update(
        payment_bank_account_id=fallback_bank_id
    )


def ensure_no_null_payment_account(apps, schema_editor):
    Expense = apps.get_model("core", "Expense")
    BankAccount = apps.get_model("core", "BankAccount")
    if not Expense.objects.filter(payment_account_id__isnull=True).exists():
        return
    fallback_bank_id = _default_bank_id(BankAccount)
    Expense.objects.filter(payment_account_id__isnull=True).update(
        payment_account_id=fallback_bank_id
    )


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0021_payment_terms_bill_memo_detail_map"),
    ]

    operations = [
        migrations.AddField(
            model_name="expense",
            name="payment_bank_account",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="expenses_as_payment",
                to="core.bankaccount",
            ),
        ),
        migrations.RunPython(map_expense_payment_accounts, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="expense",
            name="payment_account",
        ),
        migrations.RenameField(
            model_name="expense",
            old_name="payment_bank_account",
            new_name="payment_account",
        ),
        migrations.RunPython(ensure_no_null_payment_account, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="expense",
            name="payment_account",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="expenses",
                to="core.bankaccount",
            ),
        ),
    ]
