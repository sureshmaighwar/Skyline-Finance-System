"""Remove QuickBooks General Ledger linked import data before a clean re-import."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from core.import_services.gl_transaction_router import _QB_GL_MEMO_TAG
from core.models import (
    BankRegisterEntry,
    BankTransfer,
    BillPayment,
    Expense,
    InvoicePayment,
    JournalEntry,
)


class Command(BaseCommand):
    help = "Delete QuickBooks GL-imported register rows and linked documents."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Required flag to execute deletion.",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        if not options["confirm"]:
            self.stdout.write(self.style.WARNING("Dry run only. Pass --confirm to delete GL import data."))
            return

        gl_filter = Q(memo__icontains=_QB_GL_MEMO_TAG)

        je_ids = list(JournalEntry.objects.filter(gl_filter).values_list("id", flat=True))
        expense_ids = list(Expense.objects.filter(gl_filter).values_list("id", flat=True))
        payment_ids = list(BillPayment.objects.filter(gl_filter).values_list("id", flat=True))
        invoice_payment_ids = list(InvoicePayment.objects.filter(gl_filter).values_list("id", flat=True))
        transfer_ids = list(BankTransfer.objects.filter(gl_filter).values_list("id", flat=True))

        register_filter = Q(memo__icontains=_QB_GL_MEMO_TAG)
        register_filter |= Q(source_type=BankRegisterEntry.SOURCE_EXPENSE, source_id__in=expense_ids)
        register_filter |= Q(source_type=BankRegisterEntry.SOURCE_JOURNAL, source_id__in=je_ids)
        register_filter |= Q(source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT, source_id__in=payment_ids)
        register_filter |= Q(source_type=BankRegisterEntry.SOURCE_INVOICE_PAYMENT, source_id__in=invoice_payment_ids)
        register_filter |= Q(source_type=BankRegisterEntry.SOURCE_TRANSFER, source_id__in=transfer_ids)

        register_count, _ = BankRegisterEntry.objects.filter(register_filter).delete()
        je_count, _ = JournalEntry.objects.filter(id__in=je_ids).delete()
        expense_count, _ = Expense.objects.filter(id__in=expense_ids).delete()
        payment_count, _ = BillPayment.objects.filter(id__in=payment_ids).delete()
        invoice_payment_count, _ = InvoicePayment.objects.filter(id__in=invoice_payment_ids).delete()
        transfer_count, _ = BankTransfer.objects.filter(id__in=transfer_ids).delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"Removed {register_count} register rows, {expense_count} expenses, "
                f"{je_count} journal entries, {payment_count} bill payments, "
                f"{invoice_payment_count} invoice payments, {transfer_count} transfers."
            )
        )
