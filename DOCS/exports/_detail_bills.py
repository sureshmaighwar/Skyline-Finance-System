import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.accounting_docs_services import calc_supplier_open_balance
from core.models import Bill, Supplier

for sid in [1216, 1224, 1215, 1207, 1238]:
    s = Supplier.objects.get(pk=sid)
    live = calc_supplier_open_balance(sid)
    print(f"\n=== {sid} {s.display_name} live={live} ===")
    for b in Bill.objects.filter(supplier_id=sid).order_by("bill_date"):
        print(f"  {b.id} {b.bill_date} total={b.total} bal={b.balance_due} {b.currency.code} {b.status}")
