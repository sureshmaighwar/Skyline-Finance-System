"""Freeze historical register rows so COA bank balance matches QuickBooks snapshot."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.coa_reconcile_services import preview_reconcile_coa_bank_balances, reconcile_coa_bank_balances
from core.management.commands.sync_reference_balances import sync_coa_starting_balances


class Command(BaseCommand):
    help = (
        "Align COA bank balance with QuickBooks snapshot by freezing existing register rows "
        "(affects_balance=False). New transactions still update bank balance. Does not touch supplier AP."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--coa-csv",
            type=str,
            default="",
            help="Optional Account List.csv path - sync starting_balance before freeze.",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply freeze (default is dry-run preview).",
        )

    def handle(self, *args, **options) -> None:
        coa_path = (options.get("coa_csv") or "").strip()
        dry_run = not options.get("confirm")
        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN - pass --confirm to freeze historical register rows."))

        with transaction.atomic():
            if coa_path:
                path = Path(coa_path)
                if not path.is_file():
                    raise CommandError(f"COA CSV not found: {path}")
                coa_result = sync_coa_starting_balances(path, dry_run=dry_run)
                self.stdout.write(
                    f"COA sync: updated={coa_result['updated']} skipped={coa_result['skipped']} "
                    f"missing={coa_result['missing_accounts']}"
                )
                for change in coa_result["changes"]:
                    self.stdout.write(f"  {change['code']} {change['name']}: {change['old']} -> {change['new']}")

            preview = preview_reconcile_coa_bank_balances()
            self.stdout.write(
                f"Accounts with drift: {preview['accounts_with_drift']} "
                f"(live register rows: {preview['live_register_rows_total']})"
            )
            for row in preview["rows"]:
                self.stdout.write(
                    f"  {row['code']} {row['name']}: QB={row['starting_balance']} "
                    f"bank={row['bank_balance']} delta={row['register_delta']} "
                    f"live_rows={row['live_register_rows']}"
                )

            result = reconcile_coa_bank_balances(dry_run=dry_run)
            if dry_run:
                self.stdout.write(
                    self.style.WARNING(
                        f"Would freeze {result['live_rows_to_freeze']} register rows "
                        f"so bank_balance = quickbooks_balance (starting_balance)."
                    )
                )
                transaction.set_rollback(True)
            else:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Frozen {result['rows_frozen']} register rows. "
                        "Bank balance now matches QuickBooks snapshot; new entries still move bank balance."
                    )
                )
