"""Validate supplier list reported_open_balance vs Suppliers.xls."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.reference_balance_services import validate_supplier_list_balances


class Command(BaseCommand):
    help = "Diff Suppliers.xls open balances against Supplier.reported_open_balance in DB."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--suppliers-xls",
            type=str,
            required=True,
            help="Path to QuickBooks Suppliers.xls.",
        )

    def handle(self, *args, **options) -> None:
        path = Path(options["suppliers_xls"]).expanduser()
        if not path.is_file():
            raise CommandError(f"File not found: {path}")

        result = validate_supplier_list_balances(path)
        if result.get("error"):
            raise CommandError(result["error"])

        self.stdout.write(
            f"Matched OK: {result['matched_ok']} | mismatches: {result['mismatch_count']} | "
            f"missing DB: {result['missing_db_count']} | null reported: {result['null_reported_count']}"
        )
        for row in result.get("mismatches") or []:
            self.stdout.write(
                f"  MISMATCH {row['display_name']}: xls={row['xls_balance']} "
                f"reported={row['reported_open_balance']} live={row['live_open_balance']} delta={row['delta']}"
            )
        for name in result.get("missing_db") or []:
            self.stdout.write(f"  MISSING DB: {name}")
        for name in result.get("null_reported") or []:
            self.stdout.write(f"  NULL reported (using live fallback in list if not synced): {name}")

        if result["mismatch_count"] or result["missing_db_count"]:
            self.stdout.write(self.style.WARNING("FAIL — run sync_reference_balances --suppliers-xls ... --confirm"))
        else:
            self.stdout.write(self.style.SUCCESS("PASS — all matched suppliers align with Suppliers.xls."))
