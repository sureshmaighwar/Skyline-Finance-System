import os
import sys
import django

sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.accounting_docs_services import calc_supplier_open_balance
from core.models import Bill, Supplier

checks = [
    (1205, "GRAND NILE USD", -601),
    (1203, "four seasoin usd 2", 1040),
    (1207, "HAYAH REJENCE USD", 2376),
    (1215, "inter continental USD", -705),
    (1224, "ndc egp", -200000),
    (1238, "SAN JORG USD", -972),
    (1226, "Nile Dolphin", 0),
]
for sid, name, qb in checks:
    s = Supplier.objects.get(pk=sid)
    live = calc_supplier_open_balance(sid)
    open_bills = Bill.objects.filter(
        supplier_id=sid, status__in=["open", "partial"]
    ).exclude(balance_due=0).count()
    print(f"{sid} {name}: live={live} qb={qb} open_bills={open_bills}")
