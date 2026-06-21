"""Remove QuickBooks migration data for a clean re-import.

With ``--all --include-invoices`` (without ``--reset-coa-balances`` or
``--include-suppliers``) wipes accounting transactions while keeping COA
QuickBooks opening balances and master lists (clearing reference snapshots only).

Use ``--full-accounting-wipe`` for an empty accounting slate: all transactions,
suppliers, customers, projects, and COA account rows removed (reception untouched).
"""

from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from core.import_services.gl_transaction_router import _QB_GL_MEMO_TAG
from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransfer,
    Bill,
    BillAttachment,
    BillCategoryLine,
    BillItemLine,
    BillPayment,
    BillPaymentLine,
    Customer,
    CustomerProject,
    Expense,
    ExpenseAttachment,
    ExpenseLine,
    Invoice,
    InvoiceAttachment,
    InvoiceLine,
    InvoicePayment,
    InvoicePaymentAttachment,
    InvoicePaymentLine,
    JournalEntry,
    JournalEntryLine,
    Supplier,
    SupplierAttachment,
)


class Command(BaseCommand):
    help = (
        "Delete QuickBooks migration documents and register rows. "
        "Use --full-accounting-wipe for complete local accounting reset."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Required flag to execute deletion.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Delete all accounting documents (not only QB-tagged rows).",
        )
        parser.add_argument(
            "--include-invoices",
            action="store_true",
            help="Also delete invoices and customer payments.",
        )
        parser.add_argument(
            "--include-suppliers",
            action="store_true",
            help="Also delete supplier master records (after AP data).",
        )
        parser.add_argument(
            "--include-customers",
            action="store_true",
            help="Delete customer projects and customer master records.",
        )
        parser.add_argument(
            "--delete-coa-accounts",
            action="store_true",
            help="Delete all Chart of Accounts rows (BankAccount) after dependents are removed.",
        )
        parser.add_argument(
            "--full-accounting-wipe",
            action="store_true",
            help=(
                "Shorthand for --all --include-invoices --include-suppliers "
                "--include-customers --delete-coa-accounts (reception not touched)."
            ),
        )
        parser.add_argument(
            "--reset-coa-balances",
            action="store_true",
            help="Set every BankAccount starting_balance=0 and balance_as_of_date=NULL.",
        )

    def handle(self, *args, **options) -> None:
        options = self._normalize_options(options)
        confirm = options["confirm"]
        delete_all = options["all"]
        counts = self._count_targets(delete_all, options)

        self.stdout.write("QuickBooks migration reset - dry run counts:")
        for label, count in counts.items():
            self.stdout.write(f"  {label}: {count}")

        if not confirm:
            self.stdout.write(self.style.WARNING("Pass --confirm to execute deletion."))
            return

        with transaction.atomic():
            deleted = self._execute_delete(delete_all, options)
        self.stdout.write(self.style.SUCCESS("Reset complete."))
        for label, count in deleted.items():
            self.stdout.write(f"  {label}: {count}")

    def _normalize_options(self, options: dict) -> dict:
        if options.get("full_accounting_wipe"):
            options = {
                **options,
                "all": True,
                "include_invoices": True,
                "include_suppliers": True,
                "include_customers": True,
                "delete_coa_accounts": True,
            }
        if options.get("delete_coa_accounts") and options.get("reset_coa_balances"):
            raise CommandError("Use --delete-coa-accounts OR --reset-coa-balances, not both.")
        return options

    def _count_targets(self, delete_all: bool, options: dict) -> dict[str, int]:
        return {
            "register_entries": BankRegisterEntry.objects.count(),
            **self._document_counts(delete_all, options),
        }

    def _document_counts(self, delete_all: bool, options: dict) -> dict[str, int]:
        bill_qs = Bill.objects.all() if delete_all else Bill.objects.filter(
            Q(bill_no__startswith="QB-") | Q(memo__icontains="QuickBooks")
        )
        payment_qs = BillPayment.objects.all() if delete_all else BillPayment.objects.filter(
            Q(memo__icontains="QuickBooks import") | Q(memo__icontains=_QB_GL_MEMO_TAG)
        )
        expense_qs = Expense.objects.all() if delete_all else Expense.objects.filter(
            Q(memo__icontains=_QB_GL_MEMO_TAG) | Q(memo__startswith="[QB:")
        )
        journal_qs = JournalEntry.objects.all() if delete_all else JournalEntry.objects.filter(
            memo__icontains=_QB_GL_MEMO_TAG
        )
        transfer_qs = BankTransfer.objects.all() if delete_all else BankTransfer.objects.filter(
            memo__icontains=_QB_GL_MEMO_TAG
        )
        invoice_qs = Invoice.objects.all() if delete_all and options["include_invoices"] else Invoice.objects.none()
        inv_pay_qs = (
            InvoicePayment.objects.all()
            if delete_all and options["include_invoices"]
            else InvoicePayment.objects.filter(memo__icontains=_QB_GL_MEMO_TAG)
        )
        supplier_qs = Supplier.objects.all() if delete_all and options["include_suppliers"] else Supplier.objects.none()
        coa_reset_qs = (
            BankAccount.objects.all()
            if options["reset_coa_balances"] and not options["delete_coa_accounts"]
            else BankAccount.objects.none()
        )
        coa_delete_qs = BankAccount.objects.all() if options["delete_coa_accounts"] else BankAccount.objects.none()
        reported_balance_qs = (
            Supplier.objects.exclude(reported_open_balance__isnull=True)
            if delete_all and not options["include_suppliers"]
            else Supplier.objects.none()
        )
        project_reported_qs = (
            CustomerProject.objects.filter(
                Q(reported_income__isnull=False)
                | Q(reported_costs__isnull=False)
                | Q(reported_profit__isnull=False)
            )
            if delete_all and not options["include_customers"]
            else CustomerProject.objects.none()
        )
        customer_opening_qs = (
            Customer.objects.exclude(opening_balance__isnull=True)
            if delete_all and options["include_invoices"] and not options["include_customers"]
            else Customer.objects.none()
        )
        customer_project_qs = (
            CustomerProject.objects.all()
            if delete_all and options["include_customers"]
            else CustomerProject.objects.none()
        )
        customer_qs = Customer.objects.all() if delete_all and options["include_customers"] else Customer.objects.none()

        return {
            "bills": bill_qs.count(),
            "bill_payments": payment_qs.count(),
            "expenses": expense_qs.count(),
            "journal_entries": journal_qs.count(),
            "transfers": transfer_qs.count(),
            "invoices": invoice_qs.count(),
            "invoice_payments": inv_pay_qs.count(),
            "suppliers": supplier_qs.count(),
            "customer_projects_to_delete": customer_project_qs.count(),
            "customers_to_delete": customer_qs.count(),
            "reported_balances_to_clear": reported_balance_qs.count(),
            "project_reported_balances_to_clear": project_reported_qs.count(),
            "customer_opening_balances_to_clear": customer_opening_qs.count(),
            "coa_accounts_to_reset": coa_reset_qs.count(),
            "coa_accounts_to_delete": coa_delete_qs.count(),
        }

    def _execute_delete(self, delete_all: bool, options: dict) -> dict[str, int]:
        deleted: dict[str, int] = {}

        reg_count, _ = BankRegisterEntry.objects.all().delete()
        deleted["register_entries"] = reg_count

        if options["include_invoices"]:
            inv_pay_filter = Q() if delete_all else Q(memo__icontains=_QB_GL_MEMO_TAG)
            inv_pay_ids = list(InvoicePayment.objects.filter(inv_pay_filter).values_list("id", flat=True))
            if inv_pay_ids:
                deleted["invoice_payment_lines"], _ = InvoicePaymentLine.objects.filter(
                    invoice_payment_id__in=inv_pay_ids
                ).delete()
                deleted["invoice_payment_attachments"], _ = InvoicePaymentAttachment.objects.filter(
                    invoice_payment_id__in=inv_pay_ids
                ).delete()
            deleted["invoice_payments"], _ = InvoicePayment.objects.filter(inv_pay_filter).delete()

            inv_filter = Q() if delete_all else Q(memo__icontains="QuickBooks")
            inv_ids = list(Invoice.objects.filter(inv_filter).values_list("id", flat=True))
            if inv_ids:
                deleted["invoice_lines"], _ = InvoiceLine.objects.filter(invoice_id__in=inv_ids).delete()
                deleted["invoice_attachments"], _ = InvoiceAttachment.objects.filter(invoice_id__in=inv_ids).delete()
            deleted["invoices"], _ = Invoice.objects.filter(inv_filter).delete()

        bill_qs = Bill.objects.all() if delete_all else Bill.objects.filter(
            Q(bill_no__startswith="QB-") | Q(memo__icontains="QuickBooks")
        )
        payment_qs = BillPayment.objects.all() if delete_all else BillPayment.objects.filter(
            Q(memo__icontains="QuickBooks import") | Q(memo__icontains=_QB_GL_MEMO_TAG)
        )
        payment_ids = list(payment_qs.values_list("id", flat=True))
        bill_ids = list(bill_qs.values_list("id", flat=True))

        if payment_ids or bill_ids:
            line_filter = Q()
            if payment_ids:
                line_filter |= Q(bill_payment_id__in=payment_ids)
            if bill_ids:
                line_filter |= Q(bill_id__in=bill_ids)
            deleted["bill_payment_lines"], _ = BillPaymentLine.objects.filter(line_filter).delete()

        deleted["bill_payments"], _ = payment_qs.delete()

        if bill_ids:
            deleted["bill_category_lines"], _ = BillCategoryLine.objects.filter(bill_id__in=bill_ids).delete()
            deleted["bill_item_lines"], _ = BillItemLine.objects.filter(bill_id__in=bill_ids).delete()
            deleted["bill_attachments"], _ = BillAttachment.objects.filter(bill_id__in=bill_ids).delete()
        deleted["bills"], _ = bill_qs.delete()

        expense_qs = Expense.objects.all() if delete_all else Expense.objects.filter(
            Q(memo__icontains=_QB_GL_MEMO_TAG) | Q(memo__startswith="[QB:")
        )
        expense_ids = list(expense_qs.values_list("id", flat=True))
        if expense_ids:
            deleted["expense_lines"], _ = ExpenseLine.objects.filter(expense_id__in=expense_ids).delete()
            deleted["expense_attachments"], _ = ExpenseAttachment.objects.filter(expense_id__in=expense_ids).delete()
        deleted["expenses"], _ = expense_qs.delete()

        journal_qs = JournalEntry.objects.all() if delete_all else JournalEntry.objects.filter(
            memo__icontains=_QB_GL_MEMO_TAG
        )
        journal_ids = list(journal_qs.values_list("id", flat=True))
        if journal_ids:
            deleted["journal_lines"], _ = JournalEntryLine.objects.filter(journal_entry_id__in=journal_ids).delete()
        deleted["journal_entries"], _ = journal_qs.delete()

        transfer_qs = BankTransfer.objects.all() if delete_all else BankTransfer.objects.filter(
            memo__icontains=_QB_GL_MEMO_TAG
        )
        deleted["transfers"], _ = transfer_qs.delete()

        if options["include_customers"] and delete_all:
            deleted["customer_projects"], _ = CustomerProject.objects.all().delete()
            deleted["customers"], _ = Customer.objects.all().delete()
        elif delete_all:
            cleared = Supplier.objects.exclude(reported_open_balance__isnull=True).update(
                reported_open_balance=None
            )
            deleted["reported_balances_cleared"] = cleared

            project_cleared = CustomerProject.objects.filter(
                Q(reported_income__isnull=False)
                | Q(reported_costs__isnull=False)
                | Q(reported_profit__isnull=False)
            ).update(
                reported_income=None,
                reported_costs=None,
                reported_profit=None,
            )
            deleted["project_reported_balances_cleared"] = project_cleared

        if options["include_invoices"] and delete_all and not options["include_customers"]:
            customer_cleared = Customer.objects.exclude(opening_balance__isnull=True).update(
                opening_balance=None,
                opening_balance_as_of=None,
            )
            deleted["customer_opening_balances_cleared"] = customer_cleared

        if options["include_suppliers"] and delete_all:
            supplier_ids = list(Supplier.objects.values_list("id", flat=True))
            if supplier_ids:
                deleted["supplier_attachments"], _ = SupplierAttachment.objects.filter(
                    supplier_id__in=supplier_ids
                ).delete()
            deleted["suppliers"], _ = Supplier.objects.all().delete()

        if options["reset_coa_balances"] and not options["delete_coa_accounts"]:
            updated = BankAccount.objects.update(
                starting_balance=Decimal("0"),
                reference_balance=Decimal("0"),
                balance_as_of_date=None,
            )
            deleted["coa_balances_reset"] = updated

        if options["delete_coa_accounts"]:
            deleted["coa_accounts_deleted"], _ = BankAccount.objects.all().delete()

        return deleted
