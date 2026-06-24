import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import Bill, Supplier

for sid in [1205, 1203, 1207, 1215, 1224, 1238]:
    s = Supplier.objects.get(pk=sid)
    print(f"\n=== {sid} {s.display_name} ===")
    for b in Bill.objects.filter(supplier_id=sid).order_by("bill_date"):
        if b.status in ("open", "partial") and b.balance_due != 0:
            print(f"  OPEN bill {b.id} {b.bill_date} total={b.total} bal={b.balance_due} {b.currency.code} {b.status}")
