"""Validate FX workbook structure and optional zero-skip coverage gate."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.import_services.gl_foreign_enrichment import run_foreign_enrichment, write_coverage_report
from core.import_services.gl_foreign_workbook_parser import validate_foreign_workbook_structure
from core.models import BankRegisterEntry, ImportRun


class Command(BaseCommand):
    help = "Validate FX workbook headers/rows and optional dry-run coverage gate."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", required=True, help="Path to FX enrichment workbook (.xlsx).")
        parser.add_argument("--organization-id", type=int, default=1)
        parser.add_argument("--original-run-id", type=int, default=0, help="GL import run id for coverage gate.")
        parser.add_argument(
            "--coverage-check",
            action="store_true",
            help="Dry-run enrichment and assert zero-skip coverage metrics.",
        )
        parser.add_argument(
            "--report",
            default="DOCS/exports/fx_enrichment_coverage_report.csv",
            help="CSV path for per-row coverage report.",
        )

    def handle(self, *args, **options) -> None:
        workbook = Path(options["file"]).expanduser().resolve()
        if not workbook.is_file():
            raise CommandError(f"Workbook not found: {workbook}")

        structure = validate_foreign_workbook_structure(workbook)
        safe_write(self.stdout, "Workbook structure:")
        safe_write(self.stdout, json.dumps(structure, indent=2, default=str))

        if structure.get("missing_fx_headers"):
            raise CommandError(f"Missing FX headers: {structure['missing_fx_headers']}")

        if not options.get("coverage_check"):
            return

        run_id = int(options["original_run_id"] or 0)
        if not run_id:
            raise CommandError("--original-run-id is required with --coverage-check.")

        run = ImportRun.objects.filter(pk=run_id, organization_id=options["organization_id"]).first()
        if not run:
            raise CommandError(f"ImportRun {run_id} not found for organization {options['organization_id']}.")

        register_total = BankRegisterEntry.objects.filter(import_run_id=run_id).count()
        user = run.created_by
        stats = run_foreign_enrichment(
            workbook_path=workbook,
            organization_id=options["organization_id"],
            original_run_id=run_id,
            user=user,
            dry_run=True,
            workbook_only=False,
        )
        safe_write(self.stdout, "Coverage dry-run:")
        safe_write(self.stdout, json.dumps(stats, indent=2, default=str))

        report_path = Path(options["report"])
        write_coverage_report(report_path, stats.get("coverage_rows") or [])
        safe_write(self.stdout, f"Wrote coverage report: {report_path}")

        workbook_accounted = int(stats.get("workbook_updated", 0)) + int(stats.get("workbook_created", 0))
        workbook_total = int(stats.get("workbook_rows_total", 0))
        missing_fx = int(stats.get("missing_fx_after", 0))
        backfilled = int(stats.get("backfilled", 0))
        ambiguous = int(stats.get("workbook_ambiguous", 0))
        unmatched = int(stats.get("workbook_unmatched", 0))

        failures: list[str] = []
        if unmatched:
            failures.append(f"workbook_unmatched={unmatched}")
        if ambiguous:
            failures.append(f"workbook_ambiguous={ambiguous}")
        if workbook_accounted < workbook_total:
            failures.append(f"workbook_accounted={workbook_accounted} < workbook_rows_total={workbook_total}")
        if missing_fx:
            failures.append(
                f"run_rows_missing_fx_after_pass_b={missing_fx} (backfilled_simulated={backfilled})"
            )
        if register_total < 39097 and int(stats.get("register_rows_total", 0)) < register_total:
            failures.append("register_rows_total decreased unexpectedly")

        if failures:
            raise CommandError("Coverage gate failed: " + "; ".join(failures))

        safe_write(self.stdout, self.style.SUCCESS("Coverage gate passed (dry-run)."))
