"""Repair source/chart/project metadata on QuickBooks GL-import register rows."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from core.import_services.gl_register_metadata_repair import repair_gl_register_import_metadata


class Command(BaseCommand):
    help = (
        "Backfill metadata on GL workbook register rows: source type, linked document id, "
        "chart/split account, ref number, unit/customer/project QB metadata."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--run-id", type=int, default=None, help="Repair one ImportRun only. Defaults to all GL runs.")
        parser.add_argument("--confirm", action="store_true", help="Apply changes. Default is dry-run.")
        parser.add_argument("--limit", type=int, default=None, help="Scan at most N raw rows.")

    def handle(self, *args, **options) -> None:
        try:
            result = repair_gl_register_import_metadata(
                import_run_id=options.get("run_id"),
                confirm=bool(options.get("confirm")),
                limit=options.get("limit"),
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(json.dumps(result, indent=2, sort_keys=True))
        if result["dry_run"]:
            self.stdout.write(self.style.WARNING("Dry-run only. Re-run with --confirm to apply."))
        else:
            self.stdout.write(self.style.SUCCESS(f"Updated {result['updated']} register row(s)."))
