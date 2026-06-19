"""Remove QuickBooks import surplus vendor credits (-CR bills with no open AP)."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from core.models import Bill, BillPaymentLine


class Command(BaseCommand):
    help = "Delete open import surplus vendor credits (bill_no ending -CR) when supplier has no positive open bills."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Required to delete matching vendor credit bills.",
        )

    def handle(self, *args, **options) -> None:
        confirm = options["confirm"]
        candidates = Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__lt=0,
        ).filter(
            Q(bill_no__endswith="-CR") | Q(memo__icontains="(vendor credit)"),
        ).select_related("supplier")

        to_delete: list[Bill] = []
        for bill in candidates:
            if BillPaymentLine.objects.filter(bill_id=bill.id).exists():
                continue
            supplier_id = bill.supplier_id
            if not supplier_id:
                continue
            has_positive = Bill.objects.filter(
                supplier_id=supplier_id,
                status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                balance_due__gt=0,
            ).exists()
            if has_positive:
                continue
            to_delete.append(bill)

        self.stdout.write(f"Found {candidates.count()} surplus-style vendor credits.")
        self.stdout.write(f"Eligible for removal (no payments, no positive open bills): {len(to_delete)}")

        self.stdout.write(
            self.style.WARNING(
                "\nIMPORTANT: After --confirm, immediately re-import QuickBooks "
                "Transaction List by Supplier (Suppliers -> Import transactions) with "
                "Create linked documents ON. Deleting surplus credits alone removes "
                "vendor history and breaks supplier registers."
            )
        )

        if not to_delete:
            return

        for bill in to_delete[:10]:
            self.stdout.write(f"  Would delete: {bill.bill_no} | {bill.supplier.display_name} | {bill.balance_due}")
        if len(to_delete) > 10:
            self.stdout.write(f"  ... and {len(to_delete) - 10} more")

        if not confirm:
            self.stdout.write(self.style.WARNING("Dry run only. Pass --confirm to delete eligible bills."))
            return

        with transaction.atomic():
            ids = [bill.id for bill in to_delete]
            deleted, _ = Bill.objects.filter(pk__in=ids).delete()

        self.stdout.write(self.style.SUCCESS(f"Deleted {deleted} surplus vendor credit bill(s)."))
