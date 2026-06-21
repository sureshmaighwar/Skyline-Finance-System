"""Backfill project_id on GL-linked document lines from QuickBooks GL CSVs."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.project_gl_index_services import default_gl_csv_dir
from core.project_backfill_services import backfill_project_links_from_gl
from core.project_gl_index_services import rebuild_project_gl_caches_single_pass


class Command(BaseCommand):
    help = (
        "Scan QuickBooks GL CSVs and set project_id on existing expense/bill/journal lines "
        "using Project/Unit columns. Does not re-import GL or touch supplier AP."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--csv-dir",
            type=str,
            default="",
            help="Directory containing GL CSV files (defaults to PROJECT_GL_CSV_DIR).",
        )
        parser.add_argument(
            "--project-ref",
            type=str,
            default="",
            help="Optional filter - only backfill one project (e.g. 108 or Unit 108).",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply updates (default is dry-run preview).",
        )
        parser.add_argument(
            "--skip-gl-index",
            action="store_true",
            help="Skip GL JSON cache rebuild after document line tagging (faster).",
        )
        parser.add_argument(
            "--rebuild-gl-index-only",
            action="store_true",
            help="Only rebuild GL display caches from CSVs (no document line updates).",
        )

    def handle(self, *args, **options) -> None:
        csv_dir_raw = (options["csv_dir"] or "").strip()
        csv_dir = Path(csv_dir_raw).expanduser() if csv_dir_raw else default_gl_csv_dir()
        if not csv_dir.is_dir():
            raise CommandError(f"CSV directory not found: {csv_dir}")

        dry_run = not options.get("confirm")
        project_ref = (options.get("project_ref") or "").strip()
        skip_gl_index = bool(options.get("skip_gl_index"))
        rebuild_only = bool(options.get("rebuild_gl_index_only"))

        if rebuild_only and skip_gl_index:
            raise CommandError("Use only one of --rebuild-gl-index-only or --skip-gl-index.")

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN - pass --confirm to apply project links."))
        if project_ref:
            self.stdout.write(f"Filtering to project ref/name: {project_ref}")

        def progress(message: str) -> None:
            self.stdout.write(message)

        if rebuild_only:
            with transaction.atomic():
                gl_index = rebuild_project_gl_caches_single_pass(
                    csv_dir,
                    project_ref=project_ref,
                    dry_run=dry_run,
                    progress=progress,
                )
                self._write_gl_index_summary(gl_index)
                if dry_run:
                    transaction.set_rollback(True)
                    self.stdout.write(self.style.WARNING("Dry run complete - pass --confirm to apply."))
                else:
                    self.stdout.write(self.style.SUCCESS("GL index rebuild complete."))
            return

        with transaction.atomic():
            result = backfill_project_links_from_gl(
                csv_dir,
                project_ref=project_ref,
                dry_run=dry_run,
                progress=progress,
                skip_gl_index=skip_gl_index,
            )
            if result.get("error"):
                raise CommandError(result["error"])

            self.stdout.write(
                f"Files={result['files_scanned']} rows={result['rows_scanned']} "
                f"with_project={result['rows_with_project']} matched_docs={result['matched_documents']} "
                f"register_matched={result.get('register_rows_matched', 0)} "
                f"register_tagged={result.get('register_rows_tagged', 0)} "
                f"updated_lines={result['updated_lines']}"
            )
            if result.get("skipped_no_register"):
                self.stdout.write(f"Skipped (no register mirror): {result['skipped_no_register']}")
            if result["skipped_no_document"]:
                self.stdout.write(f"Skipped (no fingerprint document): {result['skipped_no_document']}")
            gl_index = result.get("gl_index") or result.get("gl_index_preview")
            if gl_index:
                self._write_gl_index_summary(gl_index)
            elif skip_gl_index:
                self.stdout.write("GL index rebuild skipped (--skip-gl-index).")
            if result["conflicts"]:
                self.stdout.write(self.style.WARNING("Conflicts (existing different project_id):"))
                for conflict in result["conflicts"]:
                    self.stdout.write(f"  {conflict}")

            if dry_run:
                transaction.set_rollback(True)
                self.stdout.write(self.style.WARNING("Dry run complete - pass --confirm to apply."))
            else:
                self.stdout.write(self.style.SUCCESS(f"Updated {result['updated_lines']} line(s)."))

    def _write_gl_index_summary(self, gl_index: dict) -> None:
        self.stdout.write(
            f"GL index: projects={gl_index.get('projects_indexed', 0)} "
            f"rows={gl_index.get('total_rows', 0)}"
        )
        for detail in gl_index.get("details") or []:
            self.stdout.write(
                f"  project {detail.get('project_id')} {detail.get('name')}: {detail.get('count')} rows"
            )
