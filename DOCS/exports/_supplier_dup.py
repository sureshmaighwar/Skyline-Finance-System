import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import Supplier, Bill

for s in Supplier.objects.filter(account_no__icontains="1301"):
    print(s.id, s.display_name, s.account_no, s.currency.code, Bill.objects.filter(supplier_id=s.id).count())

for term in ["HAYAH", "inter continental", "InterContinental", "ndc"]:
    print(f"\n-- {term} --")
    for s in Supplier.objects.filter(display_name__icontains=term):
        n = Bill.objects.filter(supplier_id=s.id).count()
        print(s.id, s.display_name, s.account_no, s.currency.code, "bills", n)
