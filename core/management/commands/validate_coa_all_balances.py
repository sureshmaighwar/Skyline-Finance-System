"""Validate live COA balances vs GL Summary (EGP) and FX Summary (foreign)."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_balance_validation_services import validate_coa_all_balances
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "Diff live COA cumulative balances against GL Summary (EGP) and FX workbook Summary (foreign)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--gl-workbook",
            default="",
            help="Path to GL all-accounts workbook (.xlsx) for EGP Summary validation.",
        )
        parser.add_argument(
            "--coa-csv",
            default="",
            help="Legacy fallback if gl-workbook omitted (prefer GL Summary).",
        )
        parser.add_argument(
            "--file",
            dest="fx_workbook",
            default="",
            help="Path to Foreign Currency GL workbook (.xlsx) for Summary validation.",
        )
        parser.add_argument("--organization-id", type=int, default=1)
        parser.add_argument(
            "--original-run-id",
            type=int,
            default=None,
            help="GL import run id (for non-GL row diagnostics).",
        )
        parser.add_argument("--tolerance", default="0.01")
        parser.add_argument(
            "--report",
            default="DOCS/exports/coa_balance_validation_mismatches.csv",
        )

    def handle(self, *args, **options) -> None:
        gl_raw = (options.get("gl_workbook") or "").strip()
        gl_path = Path(gl_raw).expanduser().resolve() if gl_raw else None
        coa_raw = (options.get("coa_csv") or "").strip()
        coa_path = Path(coa_raw).expanduser().resolve() if coa_raw else None
        fx_raw = (options.get("fx_workbook") or "").strip()
        fx_path = Path(fx_raw).expanduser().resolve() if fx_raw else None
        if gl_path and not gl_path.is_file():
            raise CommandError(f"GL workbook not found: {gl_path}")
        if fx_path and not fx_path.is_file():
            raise CommandError(f"FX workbook not found: {fx_path}")

        result = validate_coa_all_balances(
            coa_csv=coa_path,
            gl_workbook=gl_path,
            fx_workbook=fx_path,
            tolerance=Decimal(str(options["tolerance"])),
            gl_run_id=options.get("original_run_id"),
        )
        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))

        report_path = Path(options["report"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "check",
            "code",
            "name",
            "currency",
            "source",
            "expected",
            "actual",
            "delta",
            "register_row_count",
            "non_gl_row_count",
        ]
        with report_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in result.get("mismatches") or []:
                writer.writerow(row)
        safe_write(self.stdout, f"Wrote mismatch report: {report_path}")

        if result.get("mismatch_count"):
            raise CommandError(f"Validation failed with {result['mismatch_count']} mismatch(es).")

        safe_write(self.stdout, self.style.SUCCESS("All COA balances match GL/FX Summary sources."))
