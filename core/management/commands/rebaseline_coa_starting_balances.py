"""Rebaseline COA starting_balance from Account List reference minus register delta."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_register_rebuild_services import (
    preview_rebaseline_coa_starting_balances,
    rebaseline_coa_starting_balances,
)
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "Set starting_balance = reference_balance - register_delta so Bank Balance matches CSV."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--coa-csv", required=True)
        parser.add_argument("--run-id", type=int, default=1)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--confirm", action="store_true")

    def handle(self, *args, **options) -> None:
        coa = Path(options["coa_csv"]).expanduser().resolve()
        dry_run = options.get("dry_run") or not options.get("confirm")

        if dry_run:
            result = preview_rebaseline_coa_starting_balances(
                coa_csv=coa,
                import_run_id=int(options["run_id"]),
            )
        else:
            result = rebaseline_coa_starting_balances(coa_csv=coa)

        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))
        if dry_run:
            safe_write(
                self.stdout,
                self.style.WARNING(f"Dry run — {result.get('accounts_to_update', 0)} account(s) would update. Pass --confirm."),
            )
        else:
            safe_write(
                self.stdout,
                self.style.SUCCESS(f"Rebaselined {result.get('accounts_updated', 0)} account(s)."),
            )
