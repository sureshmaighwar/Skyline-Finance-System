"""Remove QuickBooks-imported supplier AP data before a clean re-import."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from core.models import BankRegisterEntry, Bill, BillPayment, BillPaymentLine, Expense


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

        qb_bills = Bill.objects.filter(
            Q(bill_no__startswith="QB-") | Q(memo__icontains="QuickBooks vendor open balance")
        )
        bill_ids = list(qb_bills.values_list("id", flat=True))
        payment_ids = list(BillPayment.objects.filter(memo__icontains="QuickBooks import").values_list("id", flat=True))

        register_filter = Q(memo__icontains="QuickBooks import")
        if payment_ids:
            register_filter |= Q(source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT, source_id__in=payment_ids)
        register_count, _ = BankRegisterEntry.objects.filter(register_filter).delete()

        line_filter = Q(bill_payment_id__in=payment_ids)
        if bill_ids:
            line_filter |= Q(bill_id__in=bill_ids)
        payment_line_count, _ = BillPaymentLine.objects.filter(line_filter).delete()
        payment_count, _ = BillPayment.objects.filter(id__in=payment_ids).delete()
        bill_count, _ = qb_bills.delete()
        expense_count, _ = Expense.objects.filter(memo__startswith="[QB:").delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Removed {register_count} register rows, {bill_count} bills, {payment_count} bill payments "
                f"({payment_line_count} lines), {expense_count} expenses."
            )
        )
