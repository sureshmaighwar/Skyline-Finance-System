"""Remove QuickBooks-imported supplier AP data before a clean re-import."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from core.import_services.qb_ap_purge import purge_qb_supplier_ap


class Command(BaseCommand):
    help = "Delete QuickBooks-imported bills, bill payments, and supplier-tagged expenses."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Required flag to execute deletion.",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        if not options["confirm"]:
            self.stdout.write(self.style.WARNING("Dry run only. Pass --confirm to delete QB import data."))
            return

        stats = purge_qb_supplier_ap()

        self.stdout.write(
            self.style.SUCCESS(
                f"Removed {stats['register_rows']} register rows, {stats['bills']} bills, "
                f"{stats['bill_payments']} bill payments ({stats['bill_payment_lines']} lines), "
                f"{stats['expenses']} expenses."
            )
        )
