"""Remove duplicate GL import bills that inflate supplier open balances."""

from __future__ import annotations

import json
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.accounting_docs_services import calc_supplier_open_balance
from core.console_safe import safe_write
from core.models import Bill, BillPaymentLine, Supplier
from core.register_posting_services import delete_source_register_entries
from core.models import BankRegisterEntry


def _force_delete_bill(bill: Bill) -> None:
    """Delete a bill and its register rows, including paid/import duplicates."""
    BillPaymentLine.objects.filter(bill_id=bill.id).delete()
    delete_source_register_entries(BankRegisterEntry.SOURCE_BILL, bill.id)
    bill.delete()


def _find_import_duplicate_bills(supplier_id: int) -> list[Bill]:
    """Bills that duplicate an older same-date/amount row (typical import-missing artifact)."""
    duplicates: list[Bill] = []
    bills = list(Bill.objects.filter(supplier_id=supplier_id).order_by("bill_date", "id"))
    seen: dict[tuple[str, str, str], Bill] = {}
    for bill in bills:
        total = Decimal(str(bill.total or "0"))
        sign = "neg" if total < 0 else "pos"
        key = (bill.bill_date.isoformat(), str(abs(total)), sign)
        prior = seen.get(key)
        if prior is not None and bill.id > prior.id:
            prior_bal = Decimal(str(prior.balance_due or "0"))
            bill_bal = Decimal(str(bill.balance_due or "0"))
            prior_settled = prior.status == Bill.STATUS_PAID and prior_bal == 0
            both_paid = prior.status == Bill.STATUS_PAID and bill.status == Bill.STATUS_PAID
            if prior_settled or both_paid:
                duplicates.append(bill)
            elif prior_settled is False and bill_bal > 0 and prior_bal == 0 and prior.status == Bill.STATUS_PAID:
                duplicates.append(bill)
        else:
            seen[key] = bill
    return duplicates


class Command(BaseCommand):
    help = "Delete duplicate import bills that double-count supplier open balances."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--supplier-code", type=int, default=None)
        parser.add_argument("--bill-id", type=int, action="append", default=[])
        parser.add_argument("--dry-run", action="store_true", default=False)
        parser.add_argument("--confirm", action="store_true", default=False)

    def handle(self, *args, **options) -> None:
        dry_run = bool(options.get("dry_run")) and not options.get("confirm")
        if not dry_run and not options.get("confirm") and not options.get("dry_run"):
            raise CommandError("Pass --dry-run to preview or --confirm to apply.")

        supplier_id = options.get("supplier_code")
        bill_ids = options.get("bill_id") or []
        targets: list[Bill] = []

        if bill_ids:
            targets = list(Bill.objects.filter(pk__in=bill_ids).order_by("id"))
        elif supplier_id:
            targets = _find_import_duplicate_bills(supplier_id)
        else:
            for supplier in Supplier.objects.filter(is_active=True).exclude(currency__code__iexact="EGP"):
                targets.extend(_find_import_duplicate_bills(supplier.id))

        if not targets:
            safe_write(self.stdout, "No duplicate import bills found.")
            return

        before: dict[int, str] = {}
        supplier_ids = {bill.supplier_id for bill in targets}
        for sid in supplier_ids:
            before[sid] = str(calc_supplier_open_balance(sid))

        preview = [
            {
                "bill_id": bill.id,
                "supplier_id": bill.supplier_id,
                "bill_date": bill.bill_date.isoformat(),
                "total": str(bill.total),
                "balance_due": str(bill.balance_due),
                "status": bill.status,
            }
            for bill in targets
        ]
        safe_write(self.stdout, json.dumps({"dry_run": dry_run, "bills": preview}, indent=2))

        if dry_run:
            safe_write(self.stdout, f"Would delete {len(targets)} duplicate bill(s).")
            return

        deleted = 0
        with transaction.atomic():
            for bill in targets:
                _force_delete_bill(bill)
                deleted += 1

        after = {sid: str(calc_supplier_open_balance(sid)) for sid in supplier_ids}
        safe_write(
            self.stdout,
            json.dumps({"deleted": deleted, "balances_before": before, "balances_after": after}, indent=2),
        )
