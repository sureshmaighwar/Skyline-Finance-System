"""Diagnose one COA account balance vs CSV and GL workbooks."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_account_diagnose_services import diagnose_coa_account_balance
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "Diagnose register rollup vs Account List CSV and GL workbook signed Amount sums."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--code", required=True, help="BankAccount.code")
        parser.add_argument("--coa-csv", default="", help="Account List.csv path")
        parser.add_argument("--gl-workbook", default="", help="GL All Accounts workbook")
        parser.add_argument("--supplemental-workbook", default="", help="Account-specific rawdata workbook")
        parser.add_argument("--run-id", type=int, default=1, help="GL import run id")
        parser.add_argument(
            "--report",
            default="DOCS/exports/coa_account_balance_diagnosis.json",
        )

    def handle(self, *args, **options) -> None:
        coa = Path(options["coa_csv"]).expanduser() if options.get("coa_csv") else None
        gl = Path(options["gl_workbook"]).expanduser() if options.get("gl_workbook") else None
        supp = Path(options["supplemental_workbook"]).expanduser() if options.get("supplemental_workbook") else None

        result = diagnose_coa_account_balance(
            account_code=str(options["code"]).strip(),
            coa_csv=coa,
            gl_workbook=gl,
            supplemental_workbook=supp,
            import_run_id=int(options["run_id"]),
        )
        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))
        report_path = Path(options["report"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        safe_write(self.stdout, f"Wrote report: {report_path}")
