import os, sys, django
from decimal import Decimal

sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.accounting_docs_services import calc_supplier_open_balance
from core.models import Bill

b = Bill.objects.get(pk=3749)
b.total = Decimal("-601.00")
b.subtotal = Decimal("-601.00")
b.balance_due = Decimal("-601.00")
b.status = Bill.STATUS_OPEN
b.save(update_fields=["total", "subtotal", "balance_due", "status", "updated_at"])
print("3749 fixed", b.total, b.balance_due)
print("1205 live", calc_supplier_open_balance(1205))
