import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import BillPayment, BillPaymentLine, Expense

for sid, name in [(1207, "HAYAH"), (1215, "inter cont"), (1238, "SAN JORG"), (1224, "ndc")]:
    pay_ids = BillPaymentLine.objects.filter(bill__supplier_id=sid).values_list("bill_payment_id", flat=True).distinct()
    payments = BillPayment.objects.filter(pk__in=list(pay_ids))
    expenses = Expense.objects.filter(supplier_id=sid)
    print(f"\n{sid} {name}: payments={payments.count()} expenses={expenses.count()}")
    for p in payments[:5]:
        print(f"  pay {p.id} {p.payment_date} {p.total_amount} {p.currency.code}")
