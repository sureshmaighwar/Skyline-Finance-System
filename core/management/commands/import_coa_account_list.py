"""Import QuickBooks Account List CSV into Chart of Accounts (reference balances only)."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.import_services.gl_reimport import import_chart_of_accounts, resolve_coa_csv_path, resolve_reimport_user


class Command(BaseCommand):
    help = (
        "Import QuickBooks Account List CSV: upsert COA accounts and set reference_balance "
        "from Total balance. starting_balance stays 0 until GL import builds live register."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--csv",
            type=str,
            default="",
            help="Path to Account List CSV (e.g. SkyLine Tours_Account List.csv).",
        )
        parser.add_argument(
            "--csv-dir",
            type=str,
            default="",
            help="Directory to search for *Account List*.csv when --csv is omitted.",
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

    def handle(self, *args, **options) -> None:
        csv_raw = (options.get("csv") or "").strip()
        csv_dir_raw = (options.get("csv_dir") or "").strip()
        if csv_raw:
            csv_path = Path(csv_raw).expanduser()
            if not csv_path.is_file():
                raise CommandError(f"CSV not found: {csv_path}")
            csv_dir = csv_path.parent
        elif csv_dir_raw:
            csv_dir = Path(csv_dir_raw).expanduser()
            if not csv_dir.is_dir():
                raise CommandError(f"Directory not found: {csv_dir}")
            resolved = resolve_coa_csv_path(csv_dir)
            if not resolved:
                raise CommandError(f"No Account List CSV found in {csv_dir}")
            self.stdout.write(f"Using {resolved.name}")
        else:
            raise CommandError("Provide --csv or --csv-dir.")

        user = resolve_reimport_user(options.get("user_email") or "")
        if not user:
            raise CommandError("No user found for import audit. Pass --user-email.")

        if options.get("dry_run"):
            from core.import_services import chart_of_accounts as coa_module
            from core.import_services.base import load_tabular_rows

            path = Path(csv_raw) if csv_raw else resolve_coa_csv_path(csv_dir)
            if not path:
                raise CommandError("Account List CSV not found.")
            headers, rows = load_tabular_rows(path.read_bytes(), path.name, entity=coa_module.ENTITY)
            mapping = coa_module.suggested_mapping(headers)
            preview = coa_module.preview_rows(
                rows,
                headers,
                mapping,
                {"import_balances": True, "update_existing": True, "balance_mode": "set_from_csv"},
            )
            summary = preview.get("summary") or {}
            mismatches = [
                row
                for row in preview.get("parsed_rows") or []
                if row.get("warnings") and row.get("action") in {"create", "update"}
            ]
            safe_write(
                self.stdout,
                f"Dry run — importable accounts: {summary.get('importable_accounts', summary.get('create', 0))} "
                f"(create={summary.get('create', 0)}, update={summary.get('update', 0)}, "
                f"skip={summary.get('skip', 0)}, error={summary.get('error', 0)})",
            )
            if mismatches:
                safe_write(self.stdout, self.style.WARNING("Top register vs CSV drift warnings:"))
                for row in mismatches[:10]:
                    for warning in row.get("warnings") or []:
                        safe_write(self.stdout, f"  {row.get('code')} {row.get('name')}: {warning}")
            return

        result = import_chart_of_accounts(csv_dir, user)
        if result.get("skipped"):
            raise CommandError(result.get("reason") or "COA import skipped.")
        self.stdout.write(
            self.style.SUCCESS(
                f"COA import from {result.get('source_file', 'Account List')}: "
                f"created={result.get('created', 0)}, updated={result.get('updated', 0)}, "
                f"skipped={result.get('skipped', 0)}, errors={result.get('errors', 0)}"
            )
        )
        guard = result.get("coa_guard") or {}
        if guard.get("exceeded"):
            self.stdout.write(self.style.WARNING(str(guard.get("warning"))))
