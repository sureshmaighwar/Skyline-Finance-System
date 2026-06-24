"""Enrich GL register rows with FX columns from foreign-currency workbook."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.import_services.gl_foreign_enrichment import run_foreign_enrichment, write_coverage_report
from core.models import ImportRun, UsersProfile


def _resolve_user(email: str | None):
    from django.contrib.auth import get_user_model

    User = get_user_model()
    if email:
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user:
            return user
    profile = (
        UsersProfile.objects.filter(role__in=["admin", "accounting_head"])
        .select_related("user")
        .order_by("user_id")
        .first()
    )
    if profile:
        return profile.user
    return User.objects.filter(is_active=True).order_by("id").first()


class Command(BaseCommand):
    help = "Update/create register FX fields from workbook; full backfill on original run."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", required=True, help="Path to FX enrichment workbook (.xlsx).")
        parser.add_argument("--organization-id", type=int, default=1)
        parser.add_argument("--original-run-id", type=int, required=True, help="Original GL import run id.")
        parser.add_argument("--user-email", default="", help="Audit user email (defaults to import run creator).")
        parser.add_argument("--dry-run", action="store_true", help="Simulate passes A+B without writes.")
        parser.add_argument("--confirm", action="store_true", help="Apply enrichment (blocked if FX still missing).")
        parser.add_argument(
            "--workbook-only",
            action="store_true",
            help="Skip Pass B backfill (not recommended — violates zero-skip).",
        )
        parser.add_argument(
            "--force-refresh",
            action="store_true",
            help="Re-apply workbook FX and re-backfill rows without workbook checksum.",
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

        run_id = int(options["original_run_id"])
        org_id = int(options["organization_id"])
        run = ImportRun.objects.filter(pk=run_id, organization_id=org_id).first()
        if not run:
            raise CommandError(f"ImportRun {run_id} not found for organization {org_id}.")

        dry_run = bool(options.get("dry_run")) or not bool(options.get("confirm"))
        if options.get("dry_run") and options.get("confirm"):
            raise CommandError("Use either --dry-run or --confirm, not both.")

        user = _resolve_user(options.get("user_email") or None) or run.created_by
        if not user:
            raise CommandError("Could not resolve audit user; pass --user-email.")

        stats = run_foreign_enrichment(
            workbook_path=workbook,
            organization_id=org_id,
            original_run_id=run_id,
            user=user,
            dry_run=dry_run,
            workbook_only=bool(options.get("workbook_only")),
            force_refresh=bool(options.get("force_refresh")),
        )
        safe_write(self.stdout, json.dumps(stats, indent=2, default=str))

        report_path = Path(options["report"])
        write_coverage_report(report_path, stats.get("coverage_rows") or [])
        safe_write(self.stdout, f"Wrote coverage report: {report_path}")

        if dry_run:
            safe_write(self.stdout, "Dry run complete — pass --confirm to apply.")
            return

        missing_fx = int(stats.get("missing_fx_after", 0))
        ambiguous = int(stats.get("workbook_ambiguous", 0))
        unmatched = int(stats.get("workbook_unmatched", 0))
        if missing_fx or ambiguous or unmatched:
            raise CommandError(
                f"Enrichment incomplete: missing_fx={missing_fx} ambiguous={ambiguous} unmatched={unmatched}"
            )

        safe_write(self.stdout, self.style.SUCCESS("Foreign currency enrichment completed."))
