"""Import QuickBooks Suppliers.xls master list (reference balances only, no opening bills)."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.import_services.gl_reimport import import_suppliers_master, resolve_reimport_user, resolve_suppliers_path


class Command(BaseCommand):
    help = (
        "Import QuickBooks Suppliers.xls: upsert vendor master. "
        "Default: list-only (names/contact only, no reported_open_balance). "
        "Use --with-reference-balances to sync Open Balance column (no opening AP bills)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--file",
            type=str,
            default="",
            help="Path to Suppliers.xls or Suppliers.xlsx.",
        )
        parser.add_argument(
            "--csv-dir",
            type=str,
            default="",
            help="Directory to search for Suppliers.xls when --file is omitted.",
        )
        parser.add_argument(
            "--user-email",
            type=str,
            default="",
            help="Audit user email (defaults to first admin profile).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview counts only; do not write to database.",
        )
        parser.add_argument(
            "--with-reference-balances",
            action="store_true",
            help="Also set reported_open_balance from Suppliers.xls Open Balance column.",
        )

    def handle(self, *args, **options) -> None:
        file_raw = (options.get("file") or "").strip()
        csv_dir_raw = (options.get("csv_dir") or "").strip()
        if file_raw:
            file_path = Path(file_raw).expanduser()
            if not file_path.is_file():
                raise CommandError(f"File not found: {file_path}")
            csv_dir = file_path.parent
        elif csv_dir_raw:
            csv_dir = Path(csv_dir_raw).expanduser()
            if not csv_dir.is_dir():
                raise CommandError(f"Directory not found: {csv_dir}")
            if not resolve_suppliers_path(csv_dir):
                raise CommandError(f"No Suppliers.xls/xlsx found in {csv_dir}")
        else:
            raise CommandError("Provide --file or --csv-dir.")

        user = resolve_reimport_user(options.get("user_email") or "")
        if not user:
            raise CommandError("No user found for import audit. Pass --user-email.")

        list_only = not bool(options.get("with_reference_balances"))
        if options.get("dry_run"):
            from core.import_services import suppliers as suppliers_module
            from core.import_services.base import load_tabular_rows

            path = Path(file_raw) if file_raw else resolve_suppliers_path(csv_dir)
            if not path:
                raise CommandError("Suppliers file not found.")
            headers, rows = load_tabular_rows(path.read_bytes(), path.name, entity=suppliers_module.ENTITY)
            mapping = suppliers_module.suggested_mapping(headers)
            preview_opts = {
                "import_balances": not list_only,
                "balance_sync_only": not list_only,
                "update_existing": True,
            }
            preview = suppliers_module.preview_rows(
                rows,
                headers,
                mapping,
                preview_opts,
            )
            summary = preview.get("summary") or {}
            safe_write(
                self.stdout,
                f"Dry run — create={summary.get('create', 0)}, update={summary.get('update', 0)}, "
                f"skip={summary.get('skip', 0)}, error={summary.get('error', 0)}",
            )
            return

        result = import_suppliers_master(csv_dir, user, list_only=list_only)
        if result.get("skipped"):
            raise CommandError(result.get("reason") or "Suppliers import skipped.")
        self.stdout.write(
            self.style.SUCCESS(
                f"Suppliers import from {result.get('source_file', 'Suppliers')}: "
                f"created={result.get('created', 0)}, updated={result.get('updated', 0)}, "
                f"skipped={result.get('skipped', 0)}, errors={result.get('errors', 0)}"
            )
        )
