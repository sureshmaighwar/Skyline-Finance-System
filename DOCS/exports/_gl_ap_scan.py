import os, sys, django
from decimal import Decimal

sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.import_services.gl_workbook_parser import iter_workbook_rows
from core.supplier_foreign_document_services import _row_supplier_name, normalize_supplier_key

GL = r"X:\QB-Data\SkyLine_Tours_General_Ledger_All_Accounts.xlsx"
terms = ["ndc", "HAYAH", "SAN JORG", "inter continental", "four seasoin", "Sovotel", "sonista elnoba", "usd sonista", "Zanzdo", "up scale"]

for row in iter_workbook_rows(GL):
    if not row.sheet_name or not row.sheet_name.startswith("21101"):
        continue
    name = _row_supplier_name(row.raw_payload)
    norm = normalize_supplier_key(name)
    if not any(normalize_supplier_key(t) in norm or norm in normalize_supplier_key(t) for t in terms):
        continue
    tx = row.raw_payload.get("Transaction Type") or ""
    amt = row.raw_payload.get("Amount") or ""
    date = row.raw_payload.get("Date") or ""
    memo = (row.raw_payload.get("Memo/Description") or "")[:50]
    print(f"{date} {tx:25} {amt:>15} {name[:25]:25} {memo}")
