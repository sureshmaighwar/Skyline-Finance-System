"""Validate GL/FX Summary vs GL register and live bank balance per COA account."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_balance_validation_services import validate_coa_gl_register_truth
from core.console_safe import safe_write


class Command(BaseCommand):
    help = (
        "COA truth check: GL/FX Summary net vs register (import run) vs live bank balance. "
        "Account List CSV is optional reference only."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--gl-workbook", required=True, help="GL all-accounts workbook (.xlsx).")
        parser.add_argument(
            "--fx-workbook",
            default="",
            help="Foreign Currency GL workbook (.xlsx) for FX Summary validation.",
        )
        parser.add_argument(
            "--coa-csv",
            default="",
            help="Optional QuickBooks Account List.csv (reference_balance snapshot only).",
        )
        parser.add_argument("--run-id", type=int, default=1, help="GL ImportRun id to compare.")
        parser.add_argument("--tolerance", default="0.01")
        parser.add_argument(
            "--report",
            default="DOCS/exports/coa_gl_register_truth.csv",
        )

    def handle(self, *args, **options) -> None:
        gl_path = Path(options["gl_workbook"]).expanduser().resolve()
        fx_raw = (options.get("fx_workbook") or "").strip()
        fx_path = Path(fx_raw).expanduser().resolve() if fx_raw else None
        coa_raw = (options.get("coa_csv") or "").strip()
        coa_path = Path(coa_raw).expanduser().resolve() if coa_raw else None

        result = validate_coa_gl_register_truth(
            gl_workbook=gl_path,
            fx_workbook=fx_path,
            coa_csv=coa_path,
            import_run_id=int(options["run_id"]),
            tolerance=Decimal(str(options["tolerance"])),
        )
        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))

        report_path = Path(options["report"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "code",
            "name",
            "currency",
            "account_class",
            "mismatch_class",
            "summary_expected",
            "register_gl_delta",
            "register_delta_all",
            "live_bank_balance",
            "quickbooks_balance",
            "starting_balance",
            "delta_gl_vs_summary",
            "delta_live_vs_summary",
            "delta_qb_vs_bank",
            "delta_qb_vs_summary",
            "csv_reference",
            "register_row_count",
            "non_gl_row_count",
        ]
        with report_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in result.get("rows") or []:
                writer.writerow(row)
        safe_write(self.stdout, f"Wrote report: {report_path}")

        if result.get("mismatch_count"):
            raise CommandError(f"GL register truth validation failed with {result['mismatch_count']} mismatch(es).")

        safe_write(self.stdout, self.style.SUCCESS("All accounts pass GL register truth validation."))
