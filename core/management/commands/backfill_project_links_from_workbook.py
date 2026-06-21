"""Backfill project_id on GL-linked documents from staged RawLedgerRow (workbook import)."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.project_workbook_backfill_services import backfill_project_links_from_workbook


class Command(BaseCommand):
    help = (
        "Scan RawLedgerRow from a GL all-accounts import run and set project_id on "
        "expense/bill/journal lines using Customer/Name/Memo columns."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--run-id",
            type=int,
            default=1,
            help="ImportRun id (default 1).",
        )
        parser.add_argument(
            "--project-ref",
            type=str,
            default="",
            help="Optional filter - only backfill one project (e.g. 108 or Unit 108).",
        )
        parser.add_argument(
            "--csv-dir",
            type=str,
            default="",
            help="Optional GL CSV dir for secondary cache rebuild (defaults to PROJECT_GL_CSV_DIR).",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply updates (default is dry-run preview).",
        )
        parser.add_argument(
            "--skip-gl-index",
            action="store_true",
            help="Skip GL JSON cache rebuild after document line tagging.",
        )

    def handle(self, *args, **options) -> None:
        run_id = int(options["run_id"])
        dry_run = not options.get("confirm")
        project_ref = (options.get("project_ref") or "").strip()
        skip_gl_index = bool(options.get("skip_gl_index"))
        csv_dir_raw = (options.get("csv_dir") or "").strip()
        csv_dir = Path(csv_dir_raw) if csv_dir_raw else None

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN - pass --confirm to apply project links."))

        def progress(message: str) -> None:
            self.stdout.write(message)

        with transaction.atomic():
            result = backfill_project_links_from_workbook(
                run_id,
                project_ref=project_ref,
                dry_run=dry_run,
                progress=progress,
                skip_gl_index=skip_gl_index,
                csv_dir=csv_dir,
            )
            if result.get("error"):
                raise CommandError(result["error"])

            self.stdout.write(
                f"ImportRun={run_id} rows={result['rows_scanned']} "
                f"with_project={result['rows_with_project']} "
                f"matched_docs={result['matched_documents']} "
                f"register_tagged={result.get('register_rows_tagged', 0)} "
                f"updated_lines={result['updated_lines']}"
            )
            for key in ("workbook_gl_index", "workbook_gl_index_preview", "gl_index", "gl_index_preview"):
                block = result.get(key)
                if block:
                    self.stdout.write(
                        f"{key}: projects={block.get('projects_indexed', 0)} "
                        f"rows={block.get('total_rows', 0)}"
                    )
            if result.get("conflicts"):
                self.stdout.write(self.style.WARNING("Conflicts:"))
                for conflict in result["conflicts"]:
                    self.stdout.write(f"  {conflict}")

            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write(self.style.WARNING("Dry run complete - pass --confirm to apply."))
            else:
                self.stdout.write(self.style.SUCCESS(f"Updated {result['updated_lines']} line(s)."))
