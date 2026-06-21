"""Orchestrated QuickBooks GL reset and single-pass re-import."""

from __future__ import annotations

import gc
from pathlib import Path
from typing import Any, Callable

from django.core.management import call_command
from django.db import transaction

from core.import_services.account_history import commit_rows, preview_rows, suggested_mapping
from core.import_services.base import load_tabular_rows
from core.import_services.gl_backfill import backfill_gl_ap_documents, resolve_gl_csv_paths
from core.import_services.migration_checkpoint import (
    clear_checkpoint,
    default_gl_pipeline_id,
    get_completed_files,
    mark_file_complete,
)
from core.models import (
    BankAccount,
    BankRegisterEntry,
    Bill,
    BillPayment,
    Expense,
    Invoice,
    InvoicePayment,
    JournalEntry,
    Supplier,
    UsersProfile,
)


ProgressFn = Callable[[str], None] | None


def resolve_data_file(csv_dir: Path, patterns: tuple[str, ...]) -> Path | None:
    """Find first matching data file under csv_dir (case-insensitive glob)."""
    for pattern in patterns:
        matches = sorted(csv_dir.glob(pattern))
        if matches:
            return matches[0]
        lower = pattern.lower()
        for path in sorted(csv_dir.iterdir()):
            if path.is_file() and lower.replace("*", "") in path.name.lower():
                return path
    return None


def resolve_coa_csv_path(csv_dir: Path) -> Path | None:
    return resolve_data_file(
        csv_dir,
        (
            "*Account List*.csv",
            "*Account*List*.csv",
            "SkyLine Tours_Account List.csv",
        ),
    )


def resolve_suppliers_path(csv_dir: Path) -> Path | None:
    return resolve_data_file(
        csv_dir,
        (
            "Suppliers.xls",
            "Suppliers.xlsx",
            "*Suppliers*.xls",
            "*Suppliers*.xlsx",
        ),
    )


def import_chart_of_accounts(csv_dir: Path, user, *, progress: ProgressFn = None) -> dict[str, Any]:
    """Import QuickBooks Account List CSV and restore opening balances."""
    from core.import_services import chart_of_accounts as coa_module

    path = resolve_coa_csv_path(csv_dir)
    if not path:
        return {"skipped": True, "reason": "Account List CSV not found"}

    if progress:
        progress(f"  Importing COA from {path.name}...")
    file_bytes = path.read_bytes()
    headers, rows = load_tabular_rows(file_bytes, path.name, entity=coa_module.ENTITY)
    mapping = coa_module.suggested_mapping(headers)
    options = {
        "import_balances": True,
        "update_existing": True,
        "balance_mode": "set_from_csv",
    }
    preview = coa_module.preview_rows(rows, headers, mapping, options)
    parsed = [
        row
        for row in (preview.get("parsed_rows") or [])
        if row.get("action") in {"create", "update"} and not row.get("errors")
    ]
    result = coa_module.commit_rows(parsed, options, user)
    result["source_file"] = path.name
    guard = coa_module.verify_coa_count_guard()
    result["coa_guard"] = guard
    if guard.get("exceeded"):
        result["coa_guard_warning"] = guard.get("warning")
    return result


def import_suppliers_master(
    csv_dir: Path, user, *, progress: ProgressFn = None, list_only: bool = False
) -> dict[str, Any]:
    """Upsert supplier master from Suppliers.xls (no opening-balance bills — GL owns AP)."""
    from core.import_services import suppliers as suppliers_module

    path = resolve_suppliers_path(csv_dir)
    if not path:
        return {"skipped": True, "reason": "Suppliers.xls not found"}

    if progress:
        if list_only:
            progress(f"  Importing suppliers from {path.name} (master list only, no reference balances)...")
        else:
            progress(f"  Importing suppliers from {path.name} (master only, no open-balance bills)...")
    file_bytes = path.read_bytes()
    headers, rows = load_tabular_rows(file_bytes, path.name, entity=suppliers_module.ENTITY)
    mapping = suppliers_module.suggested_mapping(headers)
    options = {
        "import_balances": not list_only,
        "balance_sync_only": not list_only,
        "update_existing": True,
    }
    preview = suppliers_module.preview_rows(rows, headers, mapping, options)
    parsed = [
        row
        for row in (preview.get("parsed_rows") or [])
        if row.get("action") in {"create", "update"} and not row.get("errors")
    ]
    result = suppliers_module.commit_rows(parsed, options, user)
    result["source_file"] = path.name
    return result


def default_gl_import_options(*, import_filename: str) -> dict[str, Any]:
    """Recommended GL bulk-import options (bank + AP sections, smart dedup)."""
    return {
        "create_linked_documents": True,
        "import_ap_sections": True,
        "bank_sections_only": True,
        "skip_duplicates": True,
        "update_existing": False,
        "update_coa_balances": False,
        "strict_balance_check": False,
        "allow_balance_mismatch": True,
        "is_general_ledger": True,
        "import_filename": import_filename,
    }


def count_reset_targets(*, include_suppliers: bool = False, include_invoices: bool = False) -> dict[str, int]:
    """Dry-run counts for QB migration wipe (does not touch transactions_log)."""
    return {
        "register_entries": BankRegisterEntry.objects.count(),
        "bills": Bill.objects.count(),
        "bill_payments": BillPayment.objects.count(),
        "expenses": Expense.objects.count(),
        "journal_entries": JournalEntry.objects.count(),
        "invoices": Invoice.objects.count() if include_invoices else 0,
        "invoice_payments": InvoicePayment.objects.count() if include_invoices else 0,
        "suppliers": Supplier.objects.count() if include_suppliers else 0,
        "coa_accounts": BankAccount.objects.count(),
    }


def execute_qb_reset(
    *,
    include_suppliers: bool = False,
    include_invoices: bool = False,
    reset_coa_balances: bool = True,
) -> None:
    """Delete all QB migration documents and register rows; legacy tables untouched."""
    args = ["reset_quickbooks_migration", "--confirm", "--all"]
    if include_suppliers:
        args.append("--include-suppliers")
    if include_invoices:
        args.append("--include-invoices")
    if reset_coa_balances:
        args.append("--reset-coa-balances")
    call_command(*args)


def resolve_reimport_user(email: str = ""):
    """Return admin user for import audit."""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    if email:
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user:
            return user
    admin_profile = (
        UsersProfile.objects.filter(role__iexact="admin")
        .select_related("user")
        .order_by("user_id")
        .first()
    )
    if admin_profile:
        return admin_profile.user
    return User.objects.filter(is_active=True).order_by("id").first()


def import_gl_files(
    csv_dir: Path,
    user,
    *,
    progress: ProgressFn = None,
    max_files: int | None = None,
    resume: bool = True,
    checkpoint_id: str | None = None,
) -> dict[str, Any]:
    """Import all resolved GL CSV files in chronological order (one pass each)."""
    paths = resolve_gl_csv_paths(csv_dir)
    if max_files is not None and max_files > 0:
        paths = paths[:max_files]

    pipeline_id = checkpoint_id or default_gl_pipeline_id(csv_dir)
    completed = get_completed_files(pipeline_id) if resume else set()

    totals: dict[str, Any] = {
        "files_processed": 0,
        "file_names": [],
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "errors": 0,
        "expenses_created": 0,
        "bills_created": 0,
        "bill_payments_created": 0,
        "journals_created": 0,
        "checkpoint_id": pipeline_id,
        "skipped_checkpoint_files": [],
    }

    for index, csv_path in enumerate(paths, start=1):
        if resume and csv_path.name in completed:
            totals["skipped_checkpoint_files"].append(csv_path.name)
            if progress:
                progress(f"  [{index}/{len(paths)}] Skipping {csv_path.name} (checkpoint)...")
            continue
        if progress:
            progress(f"  [{index}/{len(paths)}] Importing {csv_path.name}...")
        file_bytes = csv_path.read_bytes()
        try:
            headers, rows = load_tabular_rows(file_bytes, csv_path.name, entity="account_history")
            mapping = suggested_mapping(headers)
            options = default_gl_import_options(import_filename=csv_path.name)
            preview = preview_rows(rows, headers, mapping, options)
            parsed = [
                row
                for row in (preview.get("parsed_rows") or [])
                if row.get("action") in {"create", "update"} and not row.get("errors")
            ]
            result = commit_rows(parsed, options, user)
            totals["files_processed"] += 1
            totals["file_names"].append(csv_path.name)
            for key in ("created", "updated", "skipped", "errors"):
                totals[key] += int(result.get(key) or 0)
            for doc_key in (
                "expenses_created",
                "bills_created",
                "bill_payments_created",
                "journals_created",
            ):
                totals[doc_key] += int(result.get(doc_key) or 0)
            mark_file_complete(pipeline_id, csv_path.name)
        finally:
            del file_bytes
            gc.collect()

    if resume and totals["files_processed"] and len(completed) + totals["files_processed"] >= len(paths):
        clear_checkpoint(pipeline_id)

    return totals


def run_gl_reimport_pipeline(
    csv_dir: Path,
    user,
    *,
    confirm: bool,
    include_suppliers: bool = False,
    skip_reset: bool = False,
    skip_coa: bool = False,
    skip_suppliers: bool = False,
    skip_projects: bool = False,
    skip_gl: bool = False,
    skip_backfill: bool = False,
    skip_repair: bool = False,
    skip_validate: bool = False,
    unpaid_xls: Path | None = None,
    progress: ProgressFn = None,
) -> dict[str, Any]:
    """Full reset → COA → suppliers → projects → GL import → backfill → repair → validate."""
    report: dict[str, Any] = {"confirm": confirm, "csv_dir": str(csv_dir)}

    report["reset_counts"] = count_reset_targets(include_suppliers=include_suppliers)
    if not confirm:
        report["dry_run"] = True
        paths = resolve_gl_csv_paths(csv_dir)
        report["gl_files"] = [path.name for path in paths]
        coa_path = resolve_coa_csv_path(csv_dir)
        suppliers_path = resolve_suppliers_path(csv_dir)
        report["coa_file"] = coa_path.name if coa_path else None
        report["suppliers_file"] = suppliers_path.name if suppliers_path else None
        report["steps"] = [
            "reset_quickbooks_migration --confirm --all [--include-suppliers] [--reset-coa-balances] (skip with --skip-reset)",
            "import Account List.csv (restore COA opening balances)",
            "import Suppliers.xls master (no opening-balance bills)",
            "import_projects_xlsx --dir DATA (unless --skip-projects)",
            "import_gl_files (13 GL CSVs, bank+AP, skip_duplicates smart)",
            "backfill_gl_documents --confirm (missing AP bills/payments)",
            "repair_bill_due_dates --confirm",
            "validate_gl_supplier_ap --compare-db --unpaid-xls ...",
        ]
        return report

    step = 0
    total_steps = 8

    def step_msg(label: str) -> None:
        nonlocal step
        step += 1
        if progress:
            progress(f"Step {step}/{total_steps}: {label}")

    if not skip_reset:
        step_msg("Resetting QB migration data...")
        with transaction.atomic():
            execute_qb_reset(include_suppliers=include_suppliers, reset_coa_balances=True)
        report["reset"] = "done"
    else:
        report["reset"] = "skipped"

    if not skip_coa:
        step_msg("Importing Chart of Accounts (Account List.csv)...")
        report["coa_import"] = import_chart_of_accounts(csv_dir, user, progress=progress)
        coa_guard = (report.get("coa_import") or {}).get("coa_guard") if isinstance(report.get("coa_import"), dict) else None
        if coa_guard and coa_guard.get("exceeded") and progress:
            progress(f"  WARN: {coa_guard.get('warning')}")
    else:
        report["coa_import"] = "skipped"

    if not skip_suppliers:
        step_msg("Importing supplier master (Suppliers.xls)...")
        report["suppliers_import"] = import_suppliers_master(csv_dir, user, progress=progress)
    else:
        report["suppliers_import"] = "skipped"

    if not skip_projects:
        step_msg("Importing Projects xlsx...")
        call_command("import_projects_xlsx", dir=str(csv_dir))
        report["projects"] = "done"
    else:
        report["projects"] = "skipped"

    if not skip_gl:
        step_msg("GL bulk import (bank + AP sections)...")
        report["gl_import"] = import_gl_files(csv_dir, user, progress=progress)
    else:
        report["gl_import"] = "skipped"

    if not skip_backfill:
        step_msg("Backfill missing AP bills/payments...")
        report["backfill"] = backfill_gl_ap_documents(
            resolve_gl_csv_paths(csv_dir),
            user,
            confirm=True,
            progress=progress,
        )
    else:
        report["backfill"] = "skipped"

    if not skip_repair:
        step_msg("Repair bill due dates...")
        call_command("repair_bill_due_dates", confirm=True)
        report["repair_due_dates"] = "done"
    else:
        report["repair_due_dates"] = "skipped"

    if not skip_validate:
        step_msg("Validating GL supplier AP...")
        validate_args = [
            "validate_gl_supplier_ap",
            "--compare-db",
            "--vendor-only",
            "--match-supplier-master",
            "--egp-banner",
            f"--csv-dir={csv_dir}",
        ]
        if unpaid_xls and unpaid_xls.is_file():
            validate_args.append(f"--unpaid-xls={unpaid_xls}")
        try:
            call_command(*validate_args)
            report["validate"] = "done"
        except Exception as exc:
            from core.console_safe import console_safe

            report["validate"] = "failed"
            report["validate_error"] = console_safe(str(exc))
            if progress:
                progress(
                    f"  WARN: validate step failed (import data NOT rolled back): "
                    f"{report['validate_error']}"
                )
    else:
        report["validate"] = "skipped"

    return report
