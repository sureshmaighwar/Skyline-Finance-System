"""Batch-import QuickBooks Projects exports (Projects1-4.xlsx) into CustomerProject."""

from __future__ import annotations

from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.import_services import projects
from core.import_services.base import summarize_preview_rows
from core.models import UsersProfile


class Command(BaseCommand):
    help = "Import QuickBooks Projects xlsx files into customers/projects (idempotent by name or external ref)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--xlsx-dir",
            "--dir",
            type=str,
            default=r"C:\Users\sures\Downloads\Documents\DATA",
            dest="xlsx_dir",
            help="Directory containing Projects1.xlsx ... Projects4.xlsx (or any Projects*.xlsx).",
        )
        parser.add_argument(
            "--pattern",
            type=str,
            default="Projects*.xlsx",
            help="Glob for project workbooks inside --xlsx-dir.",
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
        xlsx_dir = Path(options["xlsx_dir"]).expanduser()
        if not xlsx_dir.is_dir():
            raise CommandError(f"Directory not found: {xlsx_dir}")

        pattern = (options.get("pattern") or "Projects*.xlsx").strip()
        files = sorted(xlsx_dir.glob(pattern))
        if not files:
            raise CommandError(f"No files matching {pattern!r} in {xlsx_dir}")

        User = get_user_model()
        email = (options.get("user_email") or "").strip()
        if email:
            user = User.objects.filter(email__iexact=email).first()
        else:
            admin_profile = (
                UsersProfile.objects.filter(role__iexact="admin")
                .select_related("user")
                .order_by("user_id")
                .first()
            )
            user = admin_profile.user if admin_profile else User.objects.filter(is_active=True).order_by("id").first()
        if not user:
            raise CommandError("No user found for import audit. Pass --user-email.")

        dry_run = bool(options.get("dry_run"))
        list_only = bool(options.get("list_only"))
        commit_options = {"import_balances": not list_only}
        safe_write(self.stdout, f"Using user: {user.email}")
        if list_only:
            safe_write(
                self.stdout,
                "List-only mode — reference Income/Costs/Profit/Budget columns skipped.",
            )
        safe_write(self.stdout, f"Found {len(files)} file(s) in {xlsx_dir}:")
        for path in files:
            safe_write(self.stdout, f"  - {path.name}")

        totals = {"created": 0, "updated": 0, "skipped": 0, "errors": 0, "rows": 0}
        for path in files:
            file_bytes = path.read_bytes()
            headers, rows = projects.load_projects_rows(file_bytes)
            if not headers:
                safe_write(self.stdout, f"  Skipping empty file: {path.name}", self.style.WARNING)
                continue
            mapping = projects.suggested_mapping(headers)
            all_parsed = [projects._parse_row(row, mapping, idx + 2) for idx, row in enumerate(rows)]
            summary = summarize_preview_rows(all_parsed)
            totals["rows"] += len(all_parsed)
            if dry_run:
                safe_write(
                    self.stdout,
                    f"  {path.name}: {summary.get('create', 0)} create, "
                    f"{summary.get('update', 0)} update, "
                    f"{summary.get('error', 0)} error(s) (dry-run)",
                )
                continue
            result = projects.commit_rows(all_parsed, commit_options, user)
            totals["created"] += result.get("created", 0)
            totals["updated"] += result.get("updated", 0)
            totals["skipped"] += result.get("skipped", 0)
            totals["errors"] += result.get("errors", 0)
            safe_write(
                self.stdout,
                f"  {path.name}: created {result.get('created', 0)}, "
                f"updated {result.get('updated', 0)}, errors {result.get('errors', 0)}",
            )

        if dry_run:
            safe_write(
                self.stdout,
                f"Dry run complete - {totals['rows']} row(s) parsed across {len(files)} file(s). "
                "Re-run without --dry-run to apply.",
                self.style.WARNING,
            )
            return

        safe_write(
            self.stdout,
            f"Done - created {totals['created']}, updated {totals['updated']}, "
            f"skipped {totals['skipped']}, errors {totals['errors']} "
            f"from {totals['rows']} row(s).",
            self.style.SUCCESS,
        )
