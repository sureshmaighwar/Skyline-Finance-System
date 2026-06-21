"""Sync BankAccount.reference_balance from live register activity after GL import."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from core.bank_services import preview_sync_coa_reference_from_register, sync_coa_reference_from_register
from core.models import ImportRun


class Command(BaseCommand):
    help = "Update COA reference_balance from starting_balance + live register delta."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--run-id",
            type=int,
            default=None,
            help="Limit sync to bank accounts touched by this ImportRun (optional).",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply updates (default dry-run).",
        )

    def handle(self, *args, **options) -> None:
        run_id = options.get("run_id")
        if run_id is not None and not ImportRun.objects.filter(pk=int(run_id)).exists():
            raise CommandError(f"ImportRun {run_id} not found.")

        import_run_id = int(run_id) if run_id is not None else None
        if not options.get("confirm"):
            preview = preview_sync_coa_reference_from_register(import_run_id=import_run_id)
            self.stdout.write("COA reference sync dry run:")
            self.stdout.write(f"  import_run_id={preview.get('import_run_id')}")
            self.stdout.write(f"  accounts_to_update={preview['accounts_to_update']}")
            for row in preview.get("rows") or []:
                self.stdout.write(
                    f"    {row['code']} {row['name']}: "
                    f"{row['reference_balance_before']} -> {row['reference_balance_after']} "
                    f"(delta {row['delta']})"
                )
            self.stdout.write("Pass --confirm to apply reference_balance updates.")
            return

        result = sync_coa_reference_from_register(import_run_id=import_run_id, dry_run=False)
        self.stdout.write(self.style.SUCCESS("COA reference sync complete."))
        self.stdout.write(f"  accounts_updated={result['accounts_updated']}")
