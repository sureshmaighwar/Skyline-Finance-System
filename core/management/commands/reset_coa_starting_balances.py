"""Reset COA starting_balance to zero (undo CSV rebaseline)."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from core.coa_register_rebuild_services import preview_reset_coa_starting_balances, reset_coa_starting_balances
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "Set starting_balance=0 for all accounts so Bank Balance equals register delta (GL Summary target)."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--confirm", action="store_true")
        parser.add_argument(
            "--all-accounts",
            action="store_true",
            help="Reset even accounts already at starting_balance 0.",
        )

    def handle(self, *args, **options) -> None:
        only_nonzero = not options.get("all_accounts")
        dry_run = options.get("dry_run") or not options.get("confirm")

        if dry_run:
            result = preview_reset_coa_starting_balances(only_nonzero=only_nonzero)
        else:
            result = reset_coa_starting_balances(only_nonzero=only_nonzero)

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
                self.style.SUCCESS(f"Reset starting_balance on {result.get('accounts_updated', 0)} account(s)."),
            )
