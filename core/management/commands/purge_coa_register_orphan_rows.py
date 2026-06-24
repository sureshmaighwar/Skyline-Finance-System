"""Delete COA register rows not on the account coded GL/FX workbook sheet."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_register_drift_services import preview_purge_coa_register_orphan_rows, purge_coa_register_orphan_rows
from core.console_safe import safe_write


class Command(BaseCommand):
    help = "Purge register rows whose fingerprint is absent from the coded workbook sheet for one account."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--code", required=True)
        parser.add_argument("--run-id", type=int, default=1)
        parser.add_argument("--gl-workbook", default="")
        parser.add_argument("--fx-workbook", default="")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--confirm", action="store_true")

    def handle(self, *args, **options) -> None:
        code = str(options["code"]).strip()
        run_id = int(options["run_id"])
        gl_raw = (options.get("gl_workbook") or "").strip()
        fx_raw = (options.get("fx_workbook") or "").strip()
        gl_path = Path(gl_raw).expanduser().resolve() if gl_raw else None
        fx_path = Path(fx_raw).expanduser().resolve() if fx_raw else None
        dry_run = options.get("dry_run") or not options.get("confirm")

        if dry_run:
            result = preview_purge_coa_register_orphan_rows(
                account_code=code,
                import_run_id=run_id,
                gl_workbook=gl_path,
                fx_workbook=fx_path,
            )
        else:
            result = purge_coa_register_orphan_rows(
                account_code=code,
                import_run_id=run_id,
                gl_workbook=gl_path,
                fx_workbook=fx_path,
            )

        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))
        if dry_run:
            safe_write(
                self.stdout,
                self.style.WARNING(
                    f"Dry run — would delete {result.get('rows_to_delete', 0)} row(s). Pass --confirm."
                ),
            )
        else:
            safe_write(
                self.stdout,
                self.style.SUCCESS(f"Deleted {result.get('rows_deleted', 0)} orphan register row(s)."),
            )
