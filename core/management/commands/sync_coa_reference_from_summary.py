"""Sync QuickBooks reference_balance from GL/FX Summary when register already matches."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_balance_validation_services import preview_sync_coa_reference_from_summary, sync_coa_reference_from_summary
from core.console_safe import safe_write


class Command(BaseCommand):
    help = (
        "Set reference_balance to GL/FX Summary for accounts whose register already matches summary. "
        "Does not change starting_balance."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--gl-workbook", required=True)
        parser.add_argument("--fx-workbook", default="")
        parser.add_argument("--run-id", type=int, default=1)
        parser.add_argument("--tolerance", default="0.01")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--confirm", action="store_true")

    def handle(self, *args, **options) -> None:
        gl_path = Path(options["gl_workbook"]).expanduser().resolve()
        fx_raw = (options.get("fx_workbook") or "").strip()
        fx_path = Path(fx_raw).expanduser().resolve() if fx_raw else None
        dry_run = options.get("dry_run") or not options.get("confirm")

        if dry_run:
            result = preview_sync_coa_reference_from_summary(
                gl_workbook=gl_path,
                fx_workbook=fx_path,
                import_run_id=int(options["run_id"]),
                tolerance=Decimal(str(options["tolerance"])),
            )
        else:
            result = sync_coa_reference_from_summary(
                gl_workbook=gl_path,
                fx_workbook=fx_path,
                import_run_id=int(options["run_id"]),
                tolerance=Decimal(str(options["tolerance"])),
            )

        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))
        if dry_run:
            safe_write(
                self.stdout,
                self.style.WARNING(
                    f"Dry run — {result.get('accounts_to_update', 0)} account(s) would update. Pass --confirm."
                ),
            )
        else:
            safe_write(
                self.stdout,
                self.style.SUCCESS(f"Updated reference_balance on {result.get('accounts_updated', 0)} account(s)."),
            )
