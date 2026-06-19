"""Backfill missing GL-linked bills and bill payments without deleting existing data."""

from __future__ import annotations

from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core.import_services.gl_backfill import (
    backfill_gl_ap_documents,
    default_cache_path,
    resolve_gl_csv_paths,
)
from core.models import UsersProfile


class Command(BaseCommand):
    help = "Create missing Bill/BillPayment documents from GL AP and bank sections (dry-run by default)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--csv-dir",
            type=str,
            default=r"C:\Users\sures\Downloads\Documents\DATA",
            help="Directory containing General Ledger CSV files.",
        )
        parser.add_argument(
            "--scan-only",
            action="store_true",
            default=False,
            help="Scan GL files and write candidate cache only (default when --confirm omitted).",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply creates for missing GL fingerprints (single scan unless --confirm-from-cache).",
        )
        parser.add_argument(
            "--confirm-from-cache",
            type=str,
            default="",
            help="Apply creates from a prior scan JSONL cache (skips GL re-scan).",
        )
        parser.add_argument(
            "--cache-path",
            type=str,
            default="",
            help="JSONL path for candidate cache (default: <csv-dir>/.gl_backfill_candidates.jsonl).",
        )
        parser.add_argument(
            "--user-email",
            type=str,
            default="",
            help="User email for document creation audit (defaults to first admin profile).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=0,
            help="Process only the first N missing candidates (0 = all). Useful for smoke tests.",
        )
        parser.add_argument(
            "--max-files",
            type=int,
            default=0,
            help="Scan/process only the first N resolved GL files (0 = all).",
        )

    def handle(self, *args, **options) -> None:
        csv_dir = Path(options["csv_dir"]).expanduser()
        if not csv_dir.is_dir():
            raise CommandError(f"Directory not found: {csv_dir}")

        confirm_from_cache_raw = (options.get("confirm_from_cache") or "").strip()
        confirm_from_cache = Path(confirm_from_cache_raw).expanduser() if confirm_from_cache_raw else None
        # --confirm-from-cache implies apply (no separate --confirm required).
        confirm = bool(options.get("confirm")) or confirm_from_cache is not None

        if confirm and options.get("scan_only"):
            raise CommandError("Use either --scan-only or --confirm, not both.")

        paths = resolve_gl_csv_paths(csv_dir)
        if not paths and confirm_from_cache is None:
            raise CommandError(f"No GL CSV files in {csv_dir}")

        cache_path_raw = (options.get("cache_path") or "").strip()
        cache_path = Path(cache_path_raw).expanduser() if cache_path_raw else default_cache_path(csv_dir)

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
            raise CommandError("No user found for document creation. Pass --user-email.")

        limit_raw = int(options.get("limit") or 0)
        limit = limit_raw if limit_raw > 0 else None
        max_files_raw = int(options.get("max_files") or 0)
        max_files = max_files_raw if max_files_raw > 0 else None

        self.stdout.write(f"Using user: {user.email}")
        if confirm_from_cache:
            self.stdout.write(f"Confirm from cache: {confirm_from_cache}")
        else:
            self.stdout.write(f"Scanning {len(paths)} GL file(s)...")
            for path in paths[: max_files or len(paths)]:
                self.stdout.write(f"  - {path.name}")
        if not confirm:
            self.stdout.write(f"Candidate cache: {cache_path}")
        if limit:
            self.stdout.write(self.style.WARNING(f"Limit active: processing first {limit} candidate(s) only."))
        if max_files:
            self.stdout.write(self.style.WARNING(f"Max files active: first {max_files} GL file(s) only."))

        try:
            stats = backfill_gl_ap_documents(
                paths,
                user,
                confirm=confirm,
                limit=limit,
                progress=self.stdout.write,
                cache_path=cache_path if not confirm_from_cache else None,
                confirm_from_cache=confirm_from_cache,
                max_files=max_files,
            )
        except FileNotFoundError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(f"GL files scanned: {stats['files_scanned']}")
        self.stdout.write(f"Missing candidates: {stats['candidates']}")
        if stats.get("cache_path"):
            self.stdout.write(f"Cache file: {stats['cache_path']}")
        if limit and stats.get("candidates_processed") != stats.get("candidates"):
            self.stdout.write(
                f"Candidates processed (limit): {stats.get('candidates_processed')} of {stats.get('candidates')}"
            )

        if stats.get("dry_run"):
            self.stdout.write(
                self.style.WARNING(
                    f"Dry run - would create {stats.get('bills_pending', 0)} bills and "
                    f"{stats.get('bill_payments_pending', 0)} bill payments. "
                    f"Pass --confirm or --confirm-from-cache {cache_path} to apply."
                )
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {stats['bills_created']} bills, {stats['bill_payments_created']} bill payments; "
                f"skipped {stats['skipped']}, errors {stats['errors']}."
            )
        )
        if stats.get("payments_deferred_retry"):
            self.stdout.write(
                self.style.SUCCESS(f"Deferred payment retries applied: {stats['payments_deferred_retry']}.")
            )
        skipped_by_reason = stats.get("skipped_by_reason") or {}
        if skipped_by_reason:
            self.stdout.write("Skip reasons:")
            for reason, count in sorted(skipped_by_reason.items(), key=lambda item: (-item[1], item[0])):
                self.stdout.write(f"  {reason}: {count}")
            samples = stats.get("skip_samples_by_reason") or {}
            for reason, rows in samples.items():
                if not rows:
                    continue
                self.stdout.write(f"  Sample {reason}:")
                for sample in rows[:10]:
                    self.stdout.write(
                        f"    {sample.get('date')} {sample.get('name')} "
                        f"({sample.get('target')}) - {sample.get('message')}"
                    )
        for sample in stats.get("error_samples") or []:
            self.stdout.write(self.style.ERROR(f"  {sample}"))

