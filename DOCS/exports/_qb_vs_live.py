import os, sys, django
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.accounting_docs_services import calc_supplier_open_balance
from core.import_services.base import parse_decimal
from core.import_services.reference_file_io import read_xls_rows
from core.import_services.suppliers import preview_rows as supplier_preview_rows, suggested_mapping as supplier_mapping
from core.models import Supplier
from core.reference_balance_services import resolve_supplier_for_qb_name

path = Path(r"X:\QB-Data\Suppliers.xls")
headers, rows = read_xls_rows(path)
mapping = supplier_mapping(headers)
preview = supplier_preview_rows(rows, headers, mapping, {"import_balances": True, "update_existing": True})

mismatches = []
ok = 0
missing_db = 0
for row in preview.get("parsed_rows") or []:
    if row.get("errors") or row.get("action") == "skip":
        continue
    name = row.get("display_name") or ""
    ref = parse_decimal(str(row.get("reference_balance") or ""))
    if ref is None:
        continue
    qb = Decimal(str(ref)).quantize(Decimal("0.01"))
    supplier = resolve_supplier_for_qb_name(name, str(row.get("account_no") or ""))
    if not supplier:
        missing_db += 1
        continue
    live = calc_supplier_open_balance(supplier.id)
    if live != qb:
        mismatches.append((supplier.id, name, str(live), str(qb), str(qb - live)))
    else:
        ok += 1

mismatches.sort(key=lambda x: abs(Decimal(x[4])), reverse=True)
print(f"OK={ok} mismatches={len(mismatches)} missing_db={missing_db}")
print("\nTOP MISMATCHES (id, name, live, qb, delta):")
for m in mismatches[:40]:
    print(f"  {m[0]:4} {m[1][:32]:32} live={m[2]:>12} qb={m[3]:>12} delta={m[4]:>12}")
