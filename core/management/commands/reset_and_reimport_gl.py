"""Full QuickBooks GL reset and single-pass re-import (dry-run by default)."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.import_services.gl_backfill import resolve_gl_csv_paths
from core.import_services.gl_reimport import (
    count_reset_targets,
    resolve_reimport_user,
    run_gl_reimport_pipeline,
)


class Command(BaseCommand):
    help = (
        "Reset QB migration data and re-import GL + projects in one audited pass. "
        "Dry-run by default; pass --confirm to execute. Does NOT touch transactions_log."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Execute reset and re-import (required for writes).",
        )
        parser.add_argument(
            "--csv-dir",
            type=str,
            default="",
            help="Directory with GL CSVs, Projects xlsx, and Unpaid Bills.xls.",
        )
        parser.add_argument(
            "--include-suppliers",
            action="store_true",
            help="Also delete supplier master records during reset (re-import suppliers master after).",
        )
        parser.add_argument(
            "--skip-reset",
            action="store_true",
            help="Skip reset step (recovery after partial wipe - run COA+suppliers+GL only).",
        )
        parser.add_argument(
            "--skip-coa",
            action="store_true",
            help="Skip Account List CSV import.",
        )
        parser.add_argument(
            "--skip-suppliers-import",
            action="store_true",
            help="Skip Suppliers.xls master import.",
        )
        parser.add_argument(
            "--skip-projects",
            action="store_true",
            help="Skip Projects xlsx import (keep existing 162 projects).",
        )
        parser.add_argument(
            "--skip-gl",
            action="store_true",
            help="Skip GL bulk import (backfill only).",
        )
        parser.add_argument(
            "--skip-backfill",
            action="store_true",
            help="Skip AP backfill pass.",
        )
        parser.add_argument(
            "--skip-repair",
            action="store_true",
            help="Skip repair_bill_due_dates.",
        )
        parser.add_argument(
            "--skip-validate",
            action="store_true",
            help="Skip validate_gl_supplier_ap.",
        )
        parser.add_argument(
            "--unpaid-xls",
            type=str,
            default="",
            help="Path to Unpaid Bills.xls for validation (default: <csv-dir>/Unpaid Bills.xls).",
        )
        parser.add_argument(
            "--user-email",
            type=str,
            default="",
            help="User email for audit (defaults to first admin).",
        )
        parser.add_argument(
            "--reset-only",
            action="store_true",
            help="Only run reset step (requires --confirm).",
        )

    def handle(self, *args, **options) -> None:
        confirm = options["confirm"]
        csv_dir = Path(options["csv_dir"]).expanduser() if options.get("csv_dir") else Path.cwd()
        csv_dir_exists = csv_dir.is_dir()
        if confirm and not options["reset_only"] and not csv_dir_exists:
            raise CommandError(f"Directory not found: {csv_dir}")
        include_suppliers = options["include_suppliers"]
        unpaid_raw = (options.get("unpaid_xls") or "").strip()
        unpaid_xls = Path(unpaid_raw).expanduser() if unpaid_raw else csv_dir / "Unpaid Bills.xls"

        counts = count_reset_targets(include_suppliers=include_suppliers)
        self.stdout.write("QB GL reset scope (--all; legacy transactions_log NOT touched):")
        for label, count in counts.items():
            self.stdout.write(f"  {label}: {count}")

        paths = resolve_gl_csv_paths(csv_dir) if csv_dir_exists else []
        self.stdout.write(f"\nGL files resolved ({len(paths)}):")
        for path in paths:
            self.stdout.write(f"  - {path.name}")

        from core.import_services.gl_reimport import resolve_coa_csv_path, resolve_suppliers_path

        coa_path = resolve_coa_csv_path(csv_dir) if csv_dir_exists else None
        suppliers_path = resolve_suppliers_path(csv_dir) if csv_dir_exists else None
        if coa_path:
            self.stdout.write(f"COA file: {coa_path.name}")
        if suppliers_path:
            self.stdout.write(f"Suppliers file: {suppliers_path.name}")

        if not confirm:
            self.stdout.write(
                self.style.WARNING(
                    "\nDry run only. Pass --confirm to reset and re-import.\n"
                    "Pipeline: reset -> COA -> suppliers -> projects -> 13 GL files -> backfill -> repair -> validate.\n"
                    "Recovery (already wiped): --confirm --skip-reset --skip-projects\n"
                    "Do NOT import Transaction List CSV when using GL-only migration."
                )
            )
            return

        if options["reset_only"]:
            from core.import_services.gl_reimport import execute_qb_reset

            self.stdout.write(self.style.WARNING("Reset-only mode."))
            execute_qb_reset(include_suppliers=include_suppliers, reset_coa_balances=True)
            self.stdout.write(self.style.SUCCESS("Reset complete."))
            return

        user = resolve_reimport_user(options.get("user_email") or "")
        if not user:
            self.stdout.write(self.style.WARNING("No user found; imported records will have no created_by user."))

        self.stdout.write(f"Using user: {user.email if user else 'system'}")
        report = run_gl_reimport_pipeline(
            csv_dir,
            user,
            confirm=True,
            include_suppliers=include_suppliers,
            skip_reset=options["skip_reset"],
            skip_coa=options["skip_coa"],
            skip_suppliers=options["skip_suppliers_import"],
            skip_projects=options["skip_projects"],
            skip_gl=options["skip_gl"],
            skip_backfill=options["skip_backfill"],
            skip_repair=options["skip_repair"],
            skip_validate=options["skip_validate"],
            unpaid_xls=unpaid_xls,
            progress=self.stdout.write,
        )

        self.stdout.write(self.style.SUCCESS("\nRe-import pipeline complete."))
        coa_stats = report.get("coa_import")
        if isinstance(coa_stats, dict) and not coa_stats.get("skipped"):
            self.stdout.write(
                f"  COA import: created={coa_stats.get('created', 0)}, "
                f"updated={coa_stats.get('updated', 0)}"
            )
        suppliers_stats = report.get("suppliers_import")
        if isinstance(suppliers_stats, dict) and not suppliers_stats.get("skipped"):
            self.stdout.write(
                f"  Suppliers: created={suppliers_stats.get('created', 0)}, "
                f"updated={suppliers_stats.get('updated', 0)}"
            )
        gl_stats = report.get("gl_import")
        if isinstance(gl_stats, dict):
            self.stdout.write(
                f"  GL import: {gl_stats.get('files_processed', 0)} files, "
                f"created={gl_stats.get('created', 0)}, skipped={gl_stats.get('skipped', 0)}, "
                f"errors={gl_stats.get('errors', 0)}"
            )
        backfill = report.get("backfill")
        if isinstance(backfill, dict):
            self.stdout.write(
                f"  Backfill: bills={backfill.get('bills_created', 0)}, "
                f"payments={backfill.get('bill_payments_created', 0)}, "
                f"skipped={backfill.get('skipped', 0)}"
            )
        validate_status = report.get("validate")
        if validate_status == "failed":
            self.stdout.write(
                self.style.WARNING(
                    f"\nRe-import finished but validate failed: {report.get('validate_error', '')}\n"
                    "Imported GL data was NOT rolled back. Run validate_gl_supplier_ap manually."
                )
            )
            raise CommandError("Re-import completed; validate step failed (data not rolled back).")
