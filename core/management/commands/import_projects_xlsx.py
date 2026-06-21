"""Alias for batch-importing QuickBooks Projects xlsx files (Projects1-4.xlsx)."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from core.management.commands.import_qb_projects import Command as ImportQbProjectsCommand


class Command(BaseCommand):
    help = "Import QuickBooks Projects xlsx files (alias for import_qb_projects)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dir",
            type=str,
            default=r"C:\Users\sures\Downloads\Documents\DATA",
            help="Directory containing Projects1.xlsx ... Projects4.xlsx.",
        )
        parser.add_argument(
            "--pattern",
            type=str,
            default="Projects*.xlsx",
            help="Glob for project workbooks inside --dir.",
        )
        parser.add_argument(
            "--user-email",
            type=str,
            default="",
            help="User email for audit (defaults to first admin profile).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview counts only; do not write to database.",
        )
        parser.add_argument(
            "--list-only",
            action="store_true",
            help="Import project/customer master only; skip Income/Costs/Profit/Budget reference columns.",
        )

    def handle(self, *args, **options) -> None:
        delegated = {
            "xlsx_dir": options["dir"],
            "pattern": options.get("pattern"),
            "user_email": options.get("user_email"),
            "dry_run": options.get("dry_run"),
            "list_only": options.get("list_only"),
        }
        ImportQbProjectsCommand().handle(**delegated)
