"""Validate supplier list reported_open_balance vs Suppliers.xls."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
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
        parser.add_argument(
            "--count-only",
            action="store_true",
            help="Match vendor names/count only; skip Open Balance reference comparison.",
        )

    def handle(self, *args, **options) -> None:
        path = Path(options["suppliers_xls"]).expanduser()
        if not path.is_file():
            raise CommandError(f"File not found: {path}")

        if options.get("count_only"):
            from core.reference_balance_services import validate_suppliers_master_count

            result = validate_suppliers_master_count(path)
            if result.get("error"):
                raise CommandError(result["error"])
            self.stdout.write(
                f"Expected from xls: {result['expected_count']} | DB active suppliers: {result['db_count']} | "
                f"matched: {result['matched_ok']} | missing DB: {result['missing_db_count']}"
            )
            for name in result.get("missing_db") or []:
                self.stdout.write(f"  MISSING DB: {name}")
            if result["missing_db_count"]:
                safe_write(self.stdout, "FAIL — re-run import_suppliers_master", self.style.WARNING)
            else:
                safe_write(self.stdout, "PASS — all Suppliers.xls vendors found in DB.", self.style.SUCCESS)
            return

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
            safe_write(
                self.stdout,
                "FAIL — run sync_reference_balances --suppliers-xls ... --confirm",
                self.style.WARNING,
            )
        else:
            safe_write(self.stdout, "PASS — all matched suppliers align with Suppliers.xls.", self.style.SUCCESS)
