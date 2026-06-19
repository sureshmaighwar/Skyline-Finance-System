"""Diagnose supplier Transaction List import: bills, payments, open balances, currency mix."""

from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand

from core.accounting_docs_services import calc_supplier_open_balance, supplier_import_coverage
from core.models import Bill, BillPaymentLine, Expense, Supplier


class Command(BaseCommand):
    help = "Analyze QB supplier import health for one vendor or all (payment skips, currency mix)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--supplier-id", type=int, default=0, help="Filter to one supplier primary key.")
        parser.add_argument(
            "--supplier",
            type=str,
            default="",
            help="Filter by display name substring (e.g. Elgaafary).",
        )

    def handle(self, *args, **options) -> None:
        supplier_id = int(options.get("supplier_id") or 0)
        name_filter = (options.get("supplier") or "").strip()

        qs = Supplier.objects.filter(is_active=True).select_related("currency")
        if supplier_id:
            qs = qs.filter(pk=supplier_id)
        elif name_filter:
            qs = qs.filter(display_name__icontains=name_filter)
        if not qs.exists():
            self.stdout.write(self.style.ERROR("No matching supplier."))
            return

        for supplier in qs.order_by("display_name"):
            self._print_supplier(supplier)

    def _print_supplier(self, supplier: Supplier) -> None:
        code = supplier.currency.code if supplier.currency_id else "EGP"
        coverage = supplier_import_coverage(supplier.id)
        open_balance = calc_supplier_open_balance(supplier.id)

        qb_bills = Bill.objects.filter(supplier_id=supplier.id, bill_no__startswith="QB-")
        open_positive = qb_bills.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        )
        open_credits = qb_bills.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__lt=0,
        )

        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(f"Supplier #{supplier.id}: {supplier.display_name} ({code})"))
        self.stdout.write(f"  Open balance (list): {open_balance} {code}")
        self.stdout.write(
            f"  QB docs: {coverage['qb_bills']} bills, {coverage['qb_payments']} payments, "
            f"{coverage['qb_expenses']} expenses"
        )
        self.stdout.write(f"  Open bills (balance_due > 0): {open_positive.count()}")
        self.stdout.write(f"  Vendor credits (balance_due < 0): {open_credits.count()}")

        by_currency: dict[str, dict[str, int]] = {}
        for bill in open_positive.select_related("currency"):
            cur = bill.currency.code if bill.currency_id else "EGP"
            bucket = by_currency.setdefault(cur, {"count": 0, "total": Decimal("0")})
            bucket["count"] += 1
            bucket["total"] += Decimal(str(bill.balance_due or "0"))

        if by_currency:
            self.stdout.write("  Open bills by currency:")
            for cur, data in sorted(by_currency.items()):
                self.stdout.write(f"    {cur}: {data['count']} bill(s), total {data['total']}")

        payment_count = (
            BillPaymentLine.objects.filter(
                bill__supplier_id=supplier.id,
                bill_payment__memo__icontains="QuickBooks import",
            )
            .values("bill_payment_id")
            .distinct()
            .count()
        )
        self.stdout.write(f"  Bill payments (QB import lines): {payment_count}")

        if open_positive.count() == 0 and coverage["qb_bills"] > 0 and payment_count > coverage["qb_bills"]:
            self.stdout.write(
                self.style.WARNING(
                    "  Likely FIFO exhaustion: many payment rows vs few open bills remaining. "
                    "Re-import with chronological commit (latest code) after reset_qb_supplier_data --confirm."
                )
            )

        if open_positive.exists() and supplier.currency_id:
            for bill in open_positive.select_related("currency")[:5]:
                bill_code = bill.currency.code if bill.currency_id else "EGP"
                if bill.currency_id != supplier.currency_id:
                    self.stdout.write(
                        self.style.WARNING(
                            f"  Currency mismatch: open bill {bill.bill_no} is {bill_code} "
                            f"but supplier home currency is {code}."
                        )
                    )
                    break

        expense_count = Expense.objects.filter(supplier_id=supplier.id, memo__startswith="[QB:").count()
        if expense_count and open_positive.count() == 0 and coverage["qb_bills"] < 3:
            self.stdout.write(
                self.style.WARNING(
                    f"  {expense_count} imported expenses but only {coverage['qb_bills']} bills — "
                    "verify CSV rows are not misclassified as Expense vs Bill."
                )
            )
