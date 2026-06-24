import os, sys, django
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import Bill

print("GRAND NILE all bills:")
for b in Bill.objects.filter(supplier_id=1205).order_by("id"):
    print(b.id, b.created_at.date(), b.bill_date, b.total, b.balance_due, b.status, (b.memo or "")[:60])
