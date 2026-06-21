"""Import a QuickBooks GL all-accounts workbook through the v3 pipeline."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.import_services.gl_all_accounts_pipeline import GlAllAccountsPipeline
from core.import_services.gl_workbook_parser import compute_source_file_hash
from core.models import BankRegisterEntry, ImportRun, RawLedgerRow, UsersProfile


def _resolve_user(email: str | None):
    from django.contrib.auth import get_user_model

    User = get_user_model()
    if email:
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user:
            return user
    profile = (
        UsersProfile.objects.filter(role__in=["admin", "accounting_head"]).select_related("user").order_by("user_id").first()
    )
    if profile:
        return profile.user
    return User.objects.filter(is_active=True).order_by("id").first()


def _cleanup_stale_empty_hash_runs(organization_id: int, mode: str) -> None:
    """Remove orphan ImportRuns that block unique (org, hash, mode) before hash is computed."""
    stale_qs = ImportRun.objects.filter(
        organization_id=organization_id,
        mode=mode,
        source_file_hash="",
    )
    for stale in stale_qs:
        has_rows = RawLedgerRow.objects.filter(import_run=stale).exists()
        has_register = BankRegisterEntry.objects.filter(import_run=stale).exists()
        if has_rows or has_register:
            stale.source_file_hash = f"orphan-{stale.id}".ljust(64, "0")[:64]
            stale.save(update_fields=["source_file_hash", "updated_at"])
        else:
            stale.delete()


def _resolve_import_run(
    *,
    workbook_path: Path,
    organization_id: int,
    mode: str,
    user,
    run_id: int,
    resume: bool,
) -> ImportRun:
    file_bytes = workbook_path.read_bytes()
    source_hash = compute_source_file_hash(file_bytes)
    file_size = len(file_bytes)

    if run_id:
        run = ImportRun.objects.filter(pk=run_id, organization_id=organization_id).first()
        if not run:
            raise CommandError(f"ImportRun {run_id} not found for organization.")
        updates: list[str] = []
        if not run.source_file_hash:
            run.source_file_hash = source_hash
            updates.append("source_file_hash")
        elif run.source_file_hash != source_hash:
            raise CommandError(
                f"ImportRun {run_id} hash mismatch. File changed since run was created."
            )
        if run.source_file_path != str(workbook_path):
            run.source_file_path = str(workbook_path)
            updates.append("source_file_path")
        if run.source_file_name != workbook_path.name:
            run.source_file_name = workbook_path.name
            updates.append("source_file_name")
        if run.source_file_size_bytes != file_size:
            run.source_file_size_bytes = file_size
            updates.append("source_file_size_bytes")
        if resume and run.status == ImportRun.STATUS_FAILED:
            run.status = ImportRun.STATUS_PENDING
            updates.append("status")
        if updates:
            run.save(update_fields=updates + ["updated_at"])
        return run

    _cleanup_stale_empty_hash_runs(organization_id, mode)

    existing = (
        ImportRun.objects.filter(
            organization_id=organization_id,
            source_file_hash=source_hash,
            mode=mode,
        )
        .order_by("-id")
        .first()
    )
    if existing:
        if existing.status == ImportRun.STATUS_RUNNING:
            raise CommandError(f"ImportRun {existing.id} is already running.")
        if existing.status in {
            ImportRun.STATUS_COMPLETED,
            ImportRun.STATUS_COMPLETED_WITH_QUARANTINE,
        } and not resume:
            raise CommandError(
                f"ImportRun {existing.id} already completed for this workbook+mode. "
                f"Use --run-id {existing.id} --resume to continue, or delete that run / rollback first."
            )
        existing.source_file_path = str(workbook_path)
        existing.source_file_name = workbook_path.name
        existing.source_file_size_bytes = file_size
        existing.created_by = user
        if resume or existing.status == ImportRun.STATUS_FAILED:
            existing.status = ImportRun.STATUS_PENDING
        existing.save(
            update_fields=[
                "source_file_path",
                "source_file_name",
                "source_file_size_bytes",
                "created_by",
                "status",
                "updated_at",
            ]
        )
        return existing

    return ImportRun.objects.create(
        organization_id=organization_id,
        mode=mode,
        source_file_name=workbook_path.name,
        source_file_path=str(workbook_path),
        source_file_size_bytes=file_size,
        source_file_hash=source_hash,
        created_by=user,
    )


class Command(BaseCommand):
    help = "Run GL all-accounts import pipeline."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", required=True, type=str, help="Workbook path (.xlsx)")
        parser.add_argument("--ref-dir", default="", type=str, help="Reference directory for masters stage.")
        parser.add_argument("--organization-id", type=int, default=getattr(settings, "DEFAULT_ORGANIZATION_ID", 1))
        parser.add_argument(
            "--mode",
            choices=[ImportRun.MODE_INITIAL_MIGRATION, ImportRun.MODE_INCREMENTAL],
            default=ImportRun.MODE_INCREMENTAL,
        )
        parser.add_argument("--run-id", type=int, default=0)
        parser.add_argument("--resume", action="store_true")
        parser.add_argument("--sheet-limit", type=int, default=0)
        parser.add_argument("--override-lock-date", action="store_true")
        parser.add_argument("--user-email", type=str, default="")
        parser.add_argument("--halt-pct", type=float, default=None)
        parser.add_argument("--max-quarantine-pct", type=float, default=None)
        parser.add_argument(
            "--routing-only",
            action="store_true",
            help="Re-run Stage 3 document routing only (resets quarantined rows, keeps register).",
        )
        parser.add_argument("--verbose", action="store_true", help="Print pipeline progress to stdout.")

    def handle(self, *args, **options) -> None:
        workbook_path = Path(options["file"]).expanduser()
        if not workbook_path.is_file():
            raise CommandError(f"Workbook not found: {workbook_path}")
        user = _resolve_user(options.get("user_email"))
        if not user:
            raise CommandError("No active user found for audit.")

        run_id = int(options.get("run_id") or 0)
        run = _resolve_import_run(
            workbook_path=workbook_path,
            organization_id=options["organization_id"],
            mode=options["mode"],
            user=user,
            run_id=run_id,
            resume=bool(options.get("resume")),
        )

        stop_go_overrides: dict[str, float] = {}
        if options.get("halt_pct") is not None:
            stop_go_overrides["halt_pct"] = options["halt_pct"]
        if options.get("max_quarantine_pct") is not None:
            stop_go_overrides["max_quarantine_pct"] = options["max_quarantine_pct"]

        progress_callback = (lambda msg: safe_write(self.stdout, msg)) if options.get("verbose") else None

        pipeline = GlAllAccountsPipeline(
            import_run=run,
            workbook_path=workbook_path,
            user=user,
            organization_id=options["organization_id"],
            mode=options["mode"],
            sheet_limit=options["sheet_limit"] or None,
            override_lock_date=bool(options["override_lock_date"]),
            stop_go_overrides=stop_go_overrides or None,
            progress_callback=progress_callback,
            routing_only=bool(options.get("routing_only")),
        )
        summary = pipeline.run()
        self.stdout.write(self.style.SUCCESS(f"Import run {run.id} finished with status {run.status}."))
        self.stdout.write(str(summary))
