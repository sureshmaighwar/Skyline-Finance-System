"""Bulk audit COA register vs GL/FX Summary with dual-column drift report."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_register_drift_services import audit_coa_balance_drift
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "Audit all EGP/foreign accounts vs GL/FX Summary; export drift rows and extra register IDs."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--gl-workbook", required=True)
        parser.add_argument("--fx-workbook", default="")
        parser.add_argument("--run-id", type=int, default=1)
        parser.add_argument("--tolerance", default="0.01")
        parser.add_argument(
            "--report",
            default="DOCS/exports/coa_balance_drift_audit.csv",
        )

    def handle(self, *args, **options) -> None:
        gl_path = Path(options["gl_workbook"]).expanduser().resolve()
        fx_raw = (options.get("fx_workbook") or "").strip()
        fx_path = Path(fx_raw).expanduser().resolve() if fx_raw else None

        result = audit_coa_balance_drift(
            gl_workbook=gl_path,
            fx_workbook=fx_path,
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
            "summary_expected",
            "register_gl_delta",
            "bank_balance",
            "quickbooks_balance",
            "delta_register_vs_summary",
            "delta_bank_vs_summary",
            "delta_qb_vs_bank",
            "extra_register_count",
            "extra_register_ids",
            "non_gl_row_count",
            "checks_failed",
        ]
        with report_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for row in result.get("rows") or []:
                out = dict(row)
                out["checks_failed"] = ",".join(row.get("checks_failed") or [])
                writer.writerow(out)
        safe_write(self.stdout, f"Wrote report: {report_path}")

        if result.get("drift_account_count"):
            raise CommandError(
                f"Drift audit found {result['drift_account_count']} account(s) with balance/register issues."
            )

        safe_write(self.stdout, self.style.SUCCESS("All audited accounts pass GL/FX Summary dual-column checks."))
