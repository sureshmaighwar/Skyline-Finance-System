"""Validate Projects*.xlsx master rows exist in CustomerProject (count/name check)."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.reference_balance_services import validate_projects_master_count


class Command(BaseCommand):
    help = "Compare Projects*.xlsx importable rows to active CustomerProject records."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dir",
            type=str,
            required=True,
            help="Directory containing Projects1.xlsx ... Projects4.xlsx.",
        )
        parser.add_argument(
            "--pattern",
            type=str,
            default="Projects*.xlsx",
            help="Glob for project workbooks inside --dir.",
        )

    def handle(self, *args, **options) -> None:
        projects_dir = Path(options["dir"]).expanduser()
        result = validate_projects_master_count(projects_dir, pattern=options.get("pattern") or "Projects*.xlsx")
        if result.get("error"):
            raise CommandError(result["error"])

        self.stdout.write(
            f"Expected from xlsx: {result['expected_count']} | DB active projects: {result['db_count']} | "
            f"matched: {result['matched_ok']} | missing DB: {result['missing_db_count']}"
        )
        for label in result.get("missing_db") or []:
            self.stdout.write(f"  MISSING DB: {label}")

        if result["missing_db_count"]:
            safe_write(self.stdout, "FAIL — re-run import_projects_xlsx --list-only", self.style.WARNING)
        else:
            safe_write(self.stdout, "PASS — all Projects xlsx rows found in DB.", self.style.SUCCESS)
