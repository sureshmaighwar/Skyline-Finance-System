"""Compare workbook Customer-column row counts vs merged project transaction API counts."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from core.project_diagnostic_services import diagnose_project_transactions
from core.project_services import list_project_transactions
from core.project_workbook_backfill_services import count_workbook_project_rows


class Command(BaseCommand):
    help = "Validate project transaction parity: RawLedgerRow Customer rows vs list_project_transactions()."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--run-id",
            type=int,
            default=1,
            help="ImportRun id for workbook row scan (default 1).",
        )
        parser.add_argument(
            "--project-ref",
            type=str,
            required=True,
            help="Project ref to validate (e.g. 108).",
        )
        parser.add_argument(
            "--tolerance-pct",
            type=float,
            default=5.0,
            help="Allowed percent gap between workbook rows and merged API count.",
        )

    def handle(self, *args, **options) -> None:
        run_id = int(options["run_id"])
        project_ref = (options.get("project_ref") or "").strip()
        tolerance_pct = float(options.get("tolerance_pct") or 5.0)

        if not project_ref:
            raise CommandError("Provide --project-ref.")

        workbook = count_workbook_project_rows(run_id, project_ref)
        if not workbook.get("project_id"):
            raise CommandError(f"No active project found for ref '{project_ref}'")

        diag = diagnose_project_transactions(project_ref)
        if diag.get("error"):
            raise CommandError(diag["error"])

        merged = list_project_transactions(workbook["project_id"], limit=100000)
        gl_cache_rows = int(diag.get("gl_cache_file_rows") or 0)
        document_lines = int(diag.get("document_lines") or 0)
        if gl_cache_rows > 0:
            baseline = gl_cache_rows + document_lines
            baseline_label = f"GL cache ({gl_cache_rows}) + document lines ({document_lines})"
        else:
            baseline = int(workbook["workbook_customer_rows"])
            baseline_label = f"Workbook Customer rows ({baseline})"
        api_count = int(merged["count"])
        gap = abs(baseline - api_count)
        tolerance = max(1, int(baseline * tolerance_pct / 100)) if baseline else 1
        ok = gap <= tolerance

        self.stdout.write(f"Project {workbook['project_id']} {workbook['project_name']} (ref {project_ref})")
        self.stdout.write(f"  Validation baseline:                 {baseline_label}")
        if gl_cache_rows <= 0:
            self.stdout.write(f"  Workbook Customer rows (run {run_id}): {workbook['workbook_customer_rows']}")
        self.stdout.write(f"  Document lines:                      {document_lines}")
        self.stdout.write(f"  Invoice rows:                        {diag.get('invoice_rows', 0)}")
        self.stdout.write(f"  Invoice payment rows:                {diag.get('invoice_payment_rows', 0)}")
        self.stdout.write(f"  Register tagged:                     {diag['register_tagged']}")
        self.stdout.write(f"  GL cache file rows:                  {gl_cache_rows}")
        self.stdout.write(f"  Merged API count:                    {api_count}")
        self.stdout.write(f"  Gap: {gap} (tolerance {tolerance} at {tolerance_pct}%)")

        if ok:
            self.stdout.write(self.style.SUCCESS("PASS"))
        else:
            self.stdout.write(self.style.ERROR("FAIL - run backfill_project_links / backfill_project_links_from_workbook"))
            raise CommandError("Project transaction parity check failed.")
