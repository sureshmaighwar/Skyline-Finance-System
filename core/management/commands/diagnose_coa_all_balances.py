"""Diagnose all EGP COA accounts vs Account List CSV reference balances."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_account_diagnose_services import diagnose_coa_all_balances
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "List top COA accounts where live bank balance drifts from Account List.csv."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--coa-csv", required=True)
        parser.add_argument("--gl-workbook", default="", help="GL all-accounts workbook for net comparison.")
        parser.add_argument("--run-id", type=int, default=1)
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument(
            "--report",
            default="DOCS/exports/coa_all_balance_diagnosis.csv",
        )

    def handle(self, *args, **options) -> None:
        coa = Path(options["coa_csv"]).expanduser().resolve()
        gl_raw = (options.get("gl_workbook") or "").strip()
        gl_path = Path(gl_raw).expanduser().resolve() if gl_raw else None
        result = diagnose_coa_all_balances(
            coa_csv=coa,
            import_run_id=int(options["run_id"]),
            gl_workbook=gl_path,
            limit=int(options["limit"]),
        )
        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))

        report_path = Path(options["report"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [
            "code",
            "name",
            "mismatch_class",
            "csv_reference_balance",
            "db_reference_balance",
            "register_delta",
            "register_delta_gl",
            "gl_workbook_net",
            "delta_gl_vs_workbook",
            "live_bank_balance",
            "delta_vs_csv",
            "register_row_count",
            "non_gl_row_count",
        ]
        with report_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in result.get("rows") or []:
                writer.writerow(row)
        safe_write(self.stdout, f"Wrote report: {report_path}")
