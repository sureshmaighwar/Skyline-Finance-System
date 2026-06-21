"""Re-post account register entries for existing accounting documents."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from core.accounting_docs_services import post_bill_payment_to_register, post_bill_to_register
from core.expense_services import post_expense_to_register
from core.invoice_services import post_invoice_payment_to_register, post_invoice_to_register
from core.models import Bill, BillPayment, Expense, Invoice, InvoicePayment, User, UsersProfile


class Command(BaseCommand):
    help = (
        "Rebuild bank register rows from saved documents (expenses, bills, bill payments, "
        "invoices, invoice payments). Idempotent — safe to run multiple times."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--expenses", action="store_true", help="Repair expense register postings.")
        parser.add_argument("--bills", action="store_true", help="Repair bill register postings.")
        parser.add_argument(
            "--bill-payments",
            action="store_true",
            help="Repair bill payment register postings.",
        )
        parser.add_argument("--invoices", action="store_true", help="Repair invoice register postings.")
        parser.add_argument(
            "--invoice-payments",
            action="store_true",
            help="Repair receive-payment register postings.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Repair all supported document types (default when no flags given).",
        )
        parser.add_argument(
            "--user-id",
            type=int,
            default=None,
            help="User id for created_by on new register rows (defaults to admin/accounting_head).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Count documents that would be repaired without writing.",
        )

    def handle(self, *args, **options) -> None:
        run_all = options["all"] or not any(
            (
                options["expenses"],
                options["bills"],
                options["bill_payments"],
                options["invoices"],
                options["invoice_payments"],
            )
        )
        user = self._resolve_user(options["user_id"])
        dry_run = options["dry_run"]
        totals = {
            "expenses": 0,
            "bills": 0,
            "bill_payments": 0,
            "invoices": 0,
            "invoice_payments": 0,
            "errors": 0,
        }

        if run_all or options["expenses"]:
            totals["expenses"] = self._repair_expenses(user, dry_run=dry_run)

        if run_all or options["bills"]:
            totals["bills"] = self._repair_bills(user, dry_run=dry_run)

        if run_all or options["bill_payments"]:
            totals["bill_payments"] = self._repair_bill_payments(user, dry_run=dry_run)

        if run_all or options["invoices"]:
            totals["invoices"] = self._repair_invoices(user, dry_run=dry_run)

        if run_all or options["invoice_payments"]:
            totals["invoice_payments"] = self._repair_invoice_payments(user, dry_run=dry_run)

        prefix = "[dry-run] " if dry_run else ""
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}Repaired register postings: "
                f"expenses={totals['expenses']} bills={totals['bills']} "
                f"bill_payments={totals['bill_payments']} invoices={totals['invoices']} "
                f"invoice_payments={totals['invoice_payments']} errors={totals['errors']}"
            )
        )

    def _resolve_user(self, user_id: int | None):
        if user_id is not None:
            user = User.objects.filter(pk=user_id).first()
            if user is None:
                raise ValueError(f"User {user_id} not found.")
            return user
        profile = (
            UsersProfile.objects.filter(role__in=["admin", "accounting_head"])
            .select_related("user")
            .order_by("user_id")
            .first()
        )
        if profile:
            return profile.user
        user = User.objects.filter(is_active=True).order_by("id").first()
        if user is None:
            raise ValueError("No user found for register repair (pass --user-id).")
        return user

    def _repair_expenses(self, user, *, dry_run: bool) -> int:
        count = 0
        for expense in Expense.objects.select_related("payment_account", "currency").order_by("id"):
            if dry_run:
                count += 1
                continue
            try:
                with transaction.atomic():
                    post_expense_to_register(expense, user)
                count += 1
            except Exception as exc:
                self.stderr.write(f"Expense {expense.id} (ref {expense.ref_no}): {exc}")
        return count

    def _repair_bills(self, user, *, dry_run: bool) -> int:
        count = 0
        for bill in Bill.objects.order_by("id"):
            if dry_run:
                count += 1
                continue
            try:
                with transaction.atomic():
                    post_bill_to_register(bill, user)
                count += 1
            except Exception as exc:
                self.stderr.write(f"Bill {bill.id}: {exc}")
        return count

    def _repair_bill_payments(self, user, *, dry_run: bool) -> int:
        count = 0
        for payment in BillPayment.objects.select_related("payment_account", "currency").order_by("id"):
            if dry_run:
                count += 1
                continue
            try:
                with transaction.atomic():
                    post_bill_payment_to_register(payment, user)
                count += 1
            except Exception as exc:
                self.stderr.write(f"BillPayment {payment.id}: {exc}")
        return count

    def _repair_invoices(self, user, *, dry_run: bool) -> int:
        count = 0
        for invoice in Invoice.objects.select_related("currency").order_by("id"):
            if dry_run:
                count += 1
                continue
            try:
                with transaction.atomic():
                    post_invoice_to_register(invoice, user)
                count += 1
            except Exception as exc:
                self.stderr.write(f"Invoice {invoice.id}: {exc}")
        return count

    def _repair_invoice_payments(self, user, *, dry_run: bool) -> int:
        count = 0
        for payment in InvoicePayment.objects.select_related("deposit_account", "currency").order_by("id"):
            if dry_run:
                count += 1
                continue
            try:
                with transaction.atomic():
                    post_invoice_payment_to_register(payment, user)
                count += 1
            except Exception as exc:
                self.stderr.write(f"InvoicePayment {payment.id}: {exc}")
        return count
