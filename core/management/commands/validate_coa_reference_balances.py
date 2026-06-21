"""Validate COA starting_balance vs Account List.csv reference."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.reference_balance_services import validate_coa_reference_balances


class Command(BaseCommand):
    help = "Diff Account List.csv balances against BankAccount.starting_balance."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--coa-csv",
            type=str,
            required=True,
            help="Path to QuickBooks Account List.csv.",
        )

    def handle(self, *args, **options) -> None:
        path = Path(options["coa_csv"]).expanduser()
        if not path.is_file():
            raise CommandError(f"File not found: {path}")

        result = validate_coa_reference_balances(path)
        if result.get("error"):
            raise CommandError(result["error"])

        self.stdout.write(
            f"Matched OK: {result['matched_ok']} | mismatches: {result['mismatch_count']} | "
            f"missing DB: {result['missing_db_count']}"
        )
        for row in result.get("mismatches") or []:
            self.stdout.write(
                f"  MISMATCH {row['code']} {row['name']}: csv={row['csv_balance']} "
                f"starting={row['starting_balance']} delta={row['delta']}"
            )
        for code in result.get("missing_db") or []:
            self.stdout.write(f"  MISSING DB account code: {code}")

        if result["mismatch_count"] or result["missing_db_count"]:
            safe_write(self.stdout, "FAIL — run sync_reference_balances --coa-csv ... --confirm", self.style.WARNING)
        else:
            safe_write(
                self.stdout,
                "PASS — COA starting balances match Account List.csv.",
                self.style.SUCCESS,
            )
