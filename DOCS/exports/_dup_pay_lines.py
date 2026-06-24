import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import Bill, BillPaymentLine

for bid in [3746, 3747, 3748, 3749, 3750, 3751, 3730]:
    b = Bill.objects.filter(pk=bid).first()
    if b:
        lines = BillPaymentLine.objects.filter(bill_id=bid).count()
        print(bid, b.status, b.total, b.balance_due, "pay_lines", lines)
