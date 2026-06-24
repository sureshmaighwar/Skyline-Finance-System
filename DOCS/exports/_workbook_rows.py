import os, sys, django
from decimal import Decimal

sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.models import Supplier
from core.supplier_foreign_document_services import (
    build_supplier_foreign_index,
    default_fx_workbook_path,
    default_gl_workbook_path,
    list_supplier_workbook_rows,
    normalize_supplier_key,
)

index = build_supplier_foreign_index(default_fx_workbook_path(), default_gl_workbook_path())

for sid in [1207, 1215, 1238, 1203, 1205]:
    s = Supplier.objects.get(pk=sid)
    rows = list_supplier_workbook_rows(s, index)
    print(f"\n=== {sid} {s.display_name} key={normalize_supplier_key(s.display_name)} rows={len(rows)} ===")
    for r in rows:
        print(f"  {r.entry_date} {r.tx_type} ledger={r.ledger_amount} foreign={r.foreign_amount} row={r.source_row_number}")
