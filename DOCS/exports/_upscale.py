import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import Bill
s = __import__("core.models", fromlist=["Supplier"]).Supplier.objects.get(pk=1250)
print(s.display_name, s.currency.code)
for b in Bill.objects.filter(supplier_id=1250):
    print(b.id, b.bill_date, b.total, b.balance_due, b.status)
