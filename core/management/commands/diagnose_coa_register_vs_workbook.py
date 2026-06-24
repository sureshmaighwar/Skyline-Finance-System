"""Row-level drift audit: GL register vs workbook vs RawLedgerRow for one account."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_register_drift_services import diagnose_coa_register_vs_workbook
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "Find register vs GL workbook row drift for a single COA account."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--code", required=True, help="Account code e.g. 61001")
        parser.add_argument("--run-id", type=int, default=1)
        parser.add_argument("--gl-workbook", required=True)
        parser.add_argument(
            "--report",
            default="DOCS/exports/coa_register_workbook_drift.csv",
        )

    def handle(self, *args, **options) -> None:
        gl_path = Path(options["gl_workbook"]).expanduser().resolve()
        result = diagnose_coa_register_vs_workbook(
            account_code=str(options["code"]).strip(),
            import_run_id=int(options["run_id"]),
            gl_workbook=gl_path,
            strict_sheet_code=True,
        )
        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))

        report_path = Path(options["report"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with report_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(["section", "field", "value"])
            for key, value in result.items():
                if key in {"extra_in_register", "issue_summary"}:
                    continue
                writer.writerow(["summary", key, value])
            for row in result.get("extra_in_register") or []:
                writer.writerow(["extra_in_register", row.get("register_id", ""), json.dumps(row)])
        safe_write(self.stdout, f"Wrote report: {report_path}")
