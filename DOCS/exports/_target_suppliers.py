import os, sys, django
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.accounting_docs_services import calc_supplier_open_balance
from core.models import Bill, Supplier
from core.supplier_foreign_document_services import (
    build_supplier_foreign_index,
    default_fx_workbook_path,
    default_gl_workbook_path,
    list_supplier_workbook_rows,
)

index = build_supplier_foreign_index(default_fx_workbook_path(), default_gl_workbook_path())

targets = [1203, 1207, 1215, 1224, 1238, 1228, 1241, 1244]
for sid in targets:
    s = Supplier.objects.get(pk=sid)
    live = calc_supplier_open_balance(sid)
    print(f"\n=== {sid} {s.display_name} live={live} ===")
    for r in list_supplier_workbook_rows(s, index):
        print(f"  {r.entry_date} {r.tx_type} ledger={r.ledger_amount} foreign={r.foreign_amount}")
    for b in Bill.objects.filter(supplier_id=sid).order_by("bill_date"):
        print(f"  BILL {b.id} {b.bill_date} {b.total} bal={b.balance_due} {b.status}")
