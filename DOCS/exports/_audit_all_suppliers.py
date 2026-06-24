import os, sys, django
from decimal import Decimal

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
    repair_supplier_foreign_documents,
)

index = build_supplier_foreign_index(default_fx_workbook_path(), default_gl_workbook_path())

foreign = list(
    Supplier.objects.filter(is_active=True).exclude(currency__code__iexact="EGP").select_related("currency").order_by("display_name")
)
egp_with_bills = list(
    Supplier.objects.filter(is_active=True, currency__code__iexact="EGP")
    .filter(bills__isnull=False)
    .distinct()
    .select_related("currency")
    .order_by("display_name")
)

print("=== FOREIGN SUPPLIERS WITH NON-ZERO LIVE BALANCE ===")
for s in foreign:
    live = calc_supplier_open_balance(s.id)
    if live != 0:
        bills = Bill.objects.filter(supplier_id=s.id, status__in=["open", "partial"]).exclude(balance_due=0).count()
        wb = len(list_supplier_workbook_rows(s, index))
        db_bills = Bill.objects.filter(supplier_id=s.id).count()
        print(f"{s.id:4} {s.display_name[:35]:35} live={live:>12} bills_open={bills} db_bills={db_bills} wb_rows={wb}")

print("\n=== FOREIGN SUPPLIERS ZERO BALANCE BUT HAVE WORKBOOK ROWS, NO DB BILLS ===")
for s in foreign:
    live = calc_supplier_open_balance(s.id)
    if live != 0:
        continue
    wb = list_supplier_workbook_rows(s, index)
    db_bills = Bill.objects.filter(supplier_id=s.id).count()
    if wb and db_bills == 0:
        print(f"{s.id:4} {s.display_name[:35]:35} wb_rows={len(wb)} db_bills=0")

print("\n=== EGP SUPPLIERS NON-ZERO ===")
for s in egp_with_bills:
    live = calc_supplier_open_balance(s.id)
    if live != 0:
        print(f"{s.id:4} {s.display_name[:35]:35} live={live}")

print("\n=== PARITY: foreign suppliers missing workbook match ===")
issues = 0
for s in foreign:
    r = repair_supplier_foreign_documents(s, index, dry_run=True)
    missing = len(r.get("missing_workbook_rows") or [])
    mism = r.get("currency_mismatch_count_before") or 0
    if missing or mism:
        issues += 1
        print(f"{s.id:4} {s.display_name[:30]:30} missing={missing} mismatch={mism}")
print(f"Total suppliers with issues: {issues}/{len(foreign)}")
