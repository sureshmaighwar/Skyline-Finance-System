import os, sys, django
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r"e:\Project's\Sky-Line-Tours\Finance-System\Finance")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "finance_backend.settings")
django.setup()

from core.import_services.gl_workbook_parser import iter_workbook_rows
from core.supplier_foreign_document_services import _row_supplier_name, normalize_supplier_key

for row in iter_workbook_rows(r"X:\QB-Data\SkyLine_Tours_General_Ledger_All_Accounts.xlsx"):
    if not (row.sheet_name or "").startswith("21101"):
        continue
    name = _row_supplier_name(row.raw_payload)
    if "upscale" not in normalize_supplier_key(name) and "up scale" not in (name or "").lower():
        continue
    print(row.raw_payload.get("Date"), row.raw_payload.get("Transaction Type"), row.raw_payload.get("Amount"), name)
