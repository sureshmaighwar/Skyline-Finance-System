"""Recompute bill due dates from supplier payment terms or Net 30 fallback."""

from __future__ import annotations

from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F, Q

from core.accounting_docs_services import resolve_bill_due_date
from core.models import Bill, Supplier


class Command(BaseCommand):
    help = "Repair bill due_date values (import used bill_date). Dry-run unless --confirm."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply due date updates.",
        )
        parser.add_argument(
            "--qb-only",
            action="store_true",
            default=False,
            help="Only bills with bill_no starting QB- or QuickBooks memo (legacy).",
        )
        parser.add_argument(
            "--include-gl",
            action="store_true",
            default=True,
            help="Include GL-imported bills with [QB:GL: memo (default on).",
        )

    def handle(self, *args, **options) -> None:
        confirm = options["confirm"]
        qb_only = options["qb_only"]
        include_gl = options.get("include_gl", True) is not False
        today = date.today()

        qs = Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        ).select_related("supplier")
        if qb_only and not include_gl:
            qs = qs.filter(Q(bill_no__startswith="QB-") | Q(memo__icontains="QuickBooks"))
        elif qb_only and include_gl:
            qs = qs.filter(
                Q(bill_no__startswith="QB-")
                | Q(memo__icontains="QuickBooks")
                | Q(memo__icontains="[QB:GL:")
            )
        elif include_gl and not qb_only:
            qs = qs.filter(
                Q(bill_no__startswith="QB-")
                | Q(memo__icontains="QuickBooks")
                | Q(memo__icontains="[QB:GL:")
                | Q(memo__icontains="GL Bill")
            )
        same_day = qs.filter(due_date=F("bill_date"))
        candidates = list(same_day)

        overdue_before = open_before = 0
        for bill in qs:
            balance = bill.balance_due or 0
            if balance <= 0:
                continue
            if bill.due_date and bill.due_date < today:
                overdue_before += 1
            else:
                open_before += 1

        self.stdout.write(f"Bills with due_date == bill_date: {len(candidates)}")
        self.stdout.write(f"Before - overdue positive bills: {overdue_before}, open (not overdue): {open_before}")

        if not confirm:
            self.stdout.write(self.style.WARNING("Pass --confirm to apply updates."))
            return

        updated = 0
        with transaction.atomic():
            for bill in candidates:
                supplier = bill.supplier
                if not supplier:
                    supplier = Supplier.objects.filter(pk=bill.supplier_id).first()
                if not supplier:
                    continue
                new_due = resolve_bill_due_date(bill.bill_date, supplier)
                if new_due != bill.due_date:
                    bill.due_date = new_due
                    bill.save(update_fields=["due_date", "updated_at"])
                    updated += 1

        overdue_after = open_after = 0
        for bill in qs:
            balance = bill.balance_due or 0
            if balance <= 0:
                continue
            if bill.due_date and bill.due_date < today:
                overdue_after += 1
            else:
                open_after += 1

        self.stdout.write(self.style.SUCCESS(f"Updated {updated} bill due dates."))
        self.stdout.write(f"After - overdue positive bills: {overdue_after}, open (not overdue): {open_after}")
