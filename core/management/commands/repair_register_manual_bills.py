"""Recalculate balance_due/status for register-origin RM bills."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from core.gl_backfill_repair_services import (
    apply_register_manual_bill_balance_repair,
    plan_register_manual_bill_balance_repair,
)


class Command(BaseCommand):
    help = "Recalculate Register Manual / RM-* bill balances from payment lines."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply repair (default dry-run).",
        )
        parser.add_argument(
            "--fix-partial",
            action="store_true",
            default=False,
            help="Log partial RM bills with under-applied single payments for manual review.",
        )

    def handle(self, *args, **options) -> None:
        confirm = bool(options.get("confirm"))
        fix_partial = bool(options.get("fix_partial"))

        if confirm:
            result = apply_register_manual_bill_balance_repair(fix_partial=fix_partial)
            self.stdout.write(
                self.style.SUCCESS(f"Recalculated {result['bills_recalculated']} register manual bill(s).")
            )
            for row in result.get("partial_review") or []:
                self.stdout.write(
                    f"  REVIEW bill #{row['bill_id']} {row['bill_no']}: "
                    f"total {row['total']} applied {row['applied']} balance {row['balance_due']}"
                )
        else:
            result = plan_register_manual_bill_balance_repair()
            self.stdout.write(f"Dry run: would recalc {result['bills_to_recalc']} bill(s).")
            for sample in result.get("samples") or []:
                self.stdout.write(
                    f"  bill #{sample['bill_id']} {sample['bill_no']}: "
                    f"{sample['old_balance']} -> {sample['new_balance']} ({sample['old_status']})"
                )
