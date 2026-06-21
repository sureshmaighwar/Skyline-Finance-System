"""Report project transaction source breakdown for parity debugging."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError

from core.project_diagnostic_services import diagnose_project_transactions


class Command(BaseCommand):
    help = "Break down project transactions by source (document lines, register, GL cache, merged API count)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--project-ref",
            type=str,
            required=True,
            help="Project ref or name filter (e.g. 108 or Unit 108).",
        )

    def handle(self, *args, **options) -> None:
        ref = (options.get("project_ref") or "").strip()
        if not ref:
            raise CommandError("Provide --project-ref.")

        result = diagnose_project_transactions(ref)
        if result.get("error"):
            raise CommandError(result["error"])

        self.stdout.write(f"Project {result['project_id']} {result['project_name']} (ref {result['project_ref']})")
        self.stdout.write(f"  Document lines (project_id):     {result['document_lines']}")
        self.stdout.write(f"  Invoice rows (unit label):       {result.get('invoice_rows', 0)}")
        self.stdout.write(f"  Invoice payment rows:            {result.get('invoice_payment_rows', 0)}")
        self.stdout.write(f"  Register tagged rows:            {result['register_tagged']}")
        self.stdout.write(f"  GL index (API load):             {result['gl_index_loaded']}")
        self.stdout.write(f"  GL cache file rows:              {result['gl_cache_file_rows']}")
        self.stdout.write(f"  Merged API count (deduped):      {result['merged_api_count']}")
        self.stdout.write(f"  GL-only after dedup (estimate):  {result['gl_only_after_dedup_estimate']}")
        if result.get("sample_conflicts"):
            self.stdout.write("  Sample linked lines (first 25):")
            for row in result["sample_conflicts"][:10]:
                self.stdout.write(f"    {row['kind']} line {row['line_id']}")
