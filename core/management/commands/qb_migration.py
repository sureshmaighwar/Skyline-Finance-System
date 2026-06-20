"""Unified QuickBooks migration CLI (backup, reset, import, repair, verify)."""

from __future__ import annotations

from pathlib import Path

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from core.console_safe import console_safe
from core.import_services.gl_reimport import run_gl_reimport_pipeline, resolve_reimport_user


class Command(BaseCommand):
    help = (
        "QuickBooks migration wrapper: assess, backup guidance, master import, GL import, "
        "banner repair, and verification. Does not replace pg_dump — run backup separately."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "action",
            choices=["assess", "master", "gl", "repair-banner", "post-steps", "verify", "full-reset"],
            help="Migration phase to run.",
        )
        parser.add_argument(
            "--csv-dir",
            type=str,
            default="QB-Data",
            help="Directory with QB exports (GL CSVs, Account List, Suppliers, Projects, Unpaid Bills).",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Execute writes (required for destructive/import actions).",
        )
        parser.add_argument(
            "--user-email",
            type=str,
            default="",
            help="Audit user email (defaults to first admin).",
        )
        parser.add_argument(
            "--unpaid-xls",
            type=str,
            default="",
            help="Path to Unpaid Bills.xls (default: <csv-dir>/Unpaid Bills.xls).",
        )

    def handle(self, *args, **options) -> None:
        action = options["action"]
        csv_dir = Path(options["csv_dir"]).expanduser()
        if not csv_dir.is_dir():
            raise CommandError(f"Directory not found: {csv_dir}")

        unpaid_raw = (options.get("unpaid_xls") or "").strip()
        unpaid_xls = Path(unpaid_raw).expanduser() if unpaid_raw else csv_dir / "Unpaid Bills.xls"

        if action == "assess":
            self._assess(csv_dir)
            return

        if not options["confirm"]:
            self.stdout.write(
                self.style.WARNING(
                    f"Dry-run: pass --confirm to execute `{action}`. "
                    "Run `pg_dump` before any destructive step on production."
                )
            )
            if action == "full-reset":
                call_command(
                    "reset_quickbooks_migration",
                    all=True,
                    include_suppliers=True,
                    reset_coa_balances=True,
                )
            return

        user = resolve_reimport_user(options.get("user_email") or "")
        if not user and action not in {"repair-banner", "verify"}:
            raise CommandError("No user found. Pass --user-email.")

        if action == "full-reset":
            call_command(
                "reset_quickbooks_migration",
                confirm=True,
                all=True,
                include_suppliers=True,
                reset_coa_balances=True,
            )
            self.stdout.write(self.style.SUCCESS("Full QB reset complete."))
            return

        if action == "master":
            report = run_gl_reimport_pipeline(
                csv_dir,
                user,
                confirm=True,
                skip_reset=True,
                skip_gl=True,
                skip_backfill=True,
                skip_repair=True,
                skip_validate=True,
                skip_projects=True,
                progress=self.stdout.write,
            )
            self._print_report(report)
            coa = report.get("coa_import")
            if isinstance(coa, dict) and (coa.get("coa_guard") or {}).get("exceeded"):
                raise CommandError(str((coa.get("coa_guard") or {}).get("warning")))
            return

        if action == "gl":
            report = run_gl_reimport_pipeline(
                csv_dir,
                user,
                confirm=True,
                skip_reset=True,
                skip_coa=True,
                skip_suppliers=True,
                skip_projects=True,
                unpaid_xls=unpaid_xls,
                progress=self.stdout.write,
            )
            self._print_report(report)
            if report.get("validate") == "failed":
                raise CommandError(
                    f"GL import finished; validate failed: {report.get('validate_error')}"
                )
            return

        if action == "repair-banner":
            if not unpaid_xls.is_file():
                raise CommandError(f"Unpaid Bills.xls not found: {unpaid_xls}")
            call_command("restore_open_bills_from_unpaid_xls", xls=str(unpaid_xls), confirm=True)
            call_command("dedupe_open_bills", confirm=True, egp_only=True)
            self.stdout.write(self.style.SUCCESS("Banner repair complete. Re-run verify."))
            return

        if action == "post-steps":
            call_command("import_projects_xlsx", dir=str(csv_dir))
            call_command("backfill_project_links", csv_dir=str(csv_dir), confirm=True)
            coa_csv = csv_dir / "SkyLine Tours_Account List.csv"
            if coa_csv.is_file():
                call_command(
                    "reconcile_coa_bank_balances",
                    confirm=True,
                    coa_csv=str(coa_csv),
                )
            else:
                call_command("reconcile_coa_bank_balances", confirm=True)
            suppliers_xls = csv_dir / "Suppliers.xls"
            if suppliers_xls.is_file() and coa_csv.is_file():
                call_command(
                    "sync_reference_balances",
                    suppliers_xls=str(suppliers_xls),
                    coa_csv=str(coa_csv),
                    confirm=True,
                )
            if coa_csv.is_file():
                call_command("validate_coa_import", csv=str(coa_csv), strict=True)
            self.stdout.write(self.style.SUCCESS("Post-steps complete."))
            return

        if action == "verify":
            validate_args = [
                "validate_gl_supplier_ap",
                "--compare-db",
                "--egp-banner",
                f"--csv-dir={csv_dir}",
            ]
            if unpaid_xls.is_file():
                validate_args.append(f"--unpaid-xls={unpaid_xls}")
            call_command(*validate_args)
            self.stdout.write(self.style.SUCCESS("Verify complete."))
            return

        raise CommandError(f"Unknown action: {action}")

    def _assess(self, csv_dir: Path) -> None:
        from core.models import BankAccount, BankRegisterEntry, Bill, CustomerProject

        gl_count = len(list(csv_dir.glob("**/SkyLine Tours_General Ledger*.csv")))
        self.stdout.write(f"Data dir: {csv_dir}")
        self.stdout.write(f"GL CSV files (glob): {gl_count}")
        self.stdout.write(f"COA accounts in DB: {BankAccount.objects.count()}")
        self.stdout.write(f"Register entries: {BankRegisterEntry.objects.count()}")
        open_egp = Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
            currency__code="EGP",
        ).count()
        self.stdout.write(f"Open EGP bills: {open_egp}")
        self.stdout.write(f"Projects: {CustomerProject.objects.count()}")
        unpaid = csv_dir / "Unpaid Bills.xls"
        if unpaid.is_file():
            self.stdout.write(f"Unpaid Bills.xls: present ({unpaid})")
        else:
            self.stdout.write("Unpaid Bills.xls: missing")

    def _print_report(self, report: dict) -> None:
        for key in ("coa_import", "suppliers_import", "gl_import", "backfill", "validate"):
            value = report.get(key)
            if value:
                self.stdout.write(f"{key}: {console_safe(str(value))}")
