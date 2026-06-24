import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import Bill

for bid in [3744, 3747, 3748, 3749, 3750, 3751]:
    b = Bill.objects.filter(pk=bid).first()
    if b:
        print(bid, b.created_at, b.bill_date, b.total, b.balance_due, b.status, (b.memo or "")[:50], b.idempotency_key[:40] if b.idempotency_key else "")
