"""Undo GL backfill bill payments that paid bills before their bill date."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from core.gl_backfill_repair_services import apply_anachronistic_gl_payment_repair, plan_anachronistic_gl_payment_repair


class Command(BaseCommand):
    help = "Remove anachronistic GL backfill payment lines (payment_date < bill_date) and reopen bills."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply repair (default dry-run).",
        )
        parser.add_argument(
            "--egp-only",
            action="store_true",
            default=False,
            help="Only repair EGP bill payment lines.",
        )

    def handle(self, *args, **options) -> None:
        confirm = bool(options.get("confirm"))
        egp_only = bool(options.get("egp_only"))

        if confirm:
            result = apply_anachronistic_gl_payment_repair(egp_only=egp_only)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Removed {result['lines_removed']} line(s), "
                    f"reopened {result['bills_reopened']} bill(s), "
                    f"deleted {result['payments_deleted']} empty payment(s)."
                )
            )
        else:
            result = plan_anachronistic_gl_payment_repair(egp_only=egp_only)
            self.stdout.write(
                f"Dry run: would remove {result['lines_to_remove']} line(s) "
                f"({result['amount_reversed']} EGP), "
                f"affecting {result['bills_affected']} bill(s)."
            )

        for sample in result.get("samples") or []:
            self.stdout.write(
                f"  pay {sample['payment_date']} -> bill {sample['bill_date']} "
                f"amt {sample['amount']} (bill #{sample['bill_id']})"
            )

        if not confirm and result.get("lines_to_remove", 0) > 0:
            self.stdout.write(self.style.WARNING("Re-run with --confirm to apply."))
