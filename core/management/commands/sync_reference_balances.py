"""Sync QuickBooks reference balances (Suppliers.xls + Account List.csv) without touching GL/register."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.import_services.base import parse_decimal
from core.import_services.reference_file_io import read_csv_rows, read_xls_rows
from core.import_services.suppliers import preview_rows as supplier_preview_rows, suggested_mapping as supplier_mapping
from core.models import BankAccount, Supplier
from core.reference_balance_services import resolve_supplier_for_qb_name
from core.import_services.chart_of_accounts import preview_rows as coa_preview_rows, suggested_mapping as coa_mapping

_TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


def _read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    return read_csv_rows(path)


def _read_xls_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    try:
        return read_xls_rows(path)
    except RuntimeError as exc:
        raise CommandError(str(exc)) from exc


def sync_supplier_reported_balances(
    path: Path,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    headers, rows = _read_xls_rows(path) if path.suffix.lower() in {".xls", ".xlsx"} else _read_csv_rows(path)
    if not headers:
        raise CommandError(f"No headers found in {path}")

    mapping = supplier_mapping(headers)
    preview = supplier_preview_rows(rows, headers, mapping, {"import_balances": True, "update_existing": True})
    updated = skipped = missing = 0
    changes: list[dict[str, Any]] = []

    for row in preview.get("parsed_rows") or []:
        if row.get("errors") or row.get("action") == "skip":
            skipped += 1
            continue
        display_name = row.get("display_name") or ""
        ref_raw = row.get("reference_balance") or ""
        ref_balance = parse_decimal(str(ref_raw))
        if ref_balance is None:
            skipped += 1
            continue
        supplier = resolve_supplier_for_qb_name(display_name, str(row.get("account_no") or ""))
        if not supplier:
            missing += 1
            continue
        new_balance = _quantize(ref_balance)
        old_balance = supplier.reported_open_balance
        if old_balance is not None and _quantize(old_balance) == new_balance:
            skipped += 1
            continue
        changes.append(
            {
                "display_name": display_name,
                "old": str(old_balance) if old_balance is not None else None,
                "new": str(new_balance),
            }
        )
        if not dry_run:
            supplier.reported_open_balance = new_balance
            supplier.save(update_fields=["reported_open_balance", "updated_at"])
        updated += 1

    return {
        "path": str(path),
        "updated": updated,
        "skipped": skipped,
        "missing_suppliers": missing,
        "changes": changes[:25],
    }


def sync_coa_starting_balances(
    path: Path,
    *,
    dry_run: bool,
) -> dict[str, Any]:
    headers, rows = _read_csv_rows(path)
    if not headers:
        raise CommandError(f"No headers found in {path}")

    mapping = coa_mapping(headers)
    preview = coa_preview_rows(
        rows,
        headers,
        mapping,
        {"import_balances": True, "update_existing": True, "balance_mode": "set_from_csv"},
    )
    updated = skipped = missing = 0
    changes: list[dict[str, Any]] = []

    for row in preview.get("parsed_rows") or []:
        if row.get("errors") or row.get("action") == "skip":
            skipped += 1
            continue
        code = row.get("code") or ""
        starting_raw = row.get("reference_balance") or row.get("starting_balance") or ""
        starting = parse_decimal(str(starting_raw))
        if starting is None:
            skipped += 1
            continue
        account = BankAccount.objects.filter(code=code).first()
        if not account:
            missing += 1
            continue
        new_reference = _quantize(starting)
        old_reference = _quantize(Decimal(str(getattr(account, "reference_balance", None) or account.starting_balance or "0")))
        if old_reference == new_reference:
            skipped += 1
            continue
        changes.append({"code": code, "name": account.name, "old": str(old_reference), "new": str(new_reference)})
        if not dry_run:
            account.reference_balance = new_reference
            account.save(update_fields=["reference_balance", "updated_at"])
        updated += 1

    return {
        "path": str(path),
        "updated": updated,
        "skipped": skipped,
        "missing_accounts": missing,
        "changes": changes[:25],
    }


class Command(BaseCommand):
    help = (
        "Sync QuickBooks reference balances only: Suppliers.xls open balance -> reported_open_balance; "
        "Account List.csv total balance -> reference_balance. Does not modify register/GL postings or starting_balance."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--suppliers-xls",
            type=str,
            default="",
            help="Path to QuickBooks Suppliers.xls (vendor open balances).",
        )
        parser.add_argument(
            "--coa-csv",
            type=str,
            default="",
            help="Path to QuickBooks Account List.csv (opening balances).",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply changes (default is dry-run preview).",
        )

    def handle(self, *args, **options) -> None:
        suppliers_path = (options.get("suppliers_xls") or "").strip()
        coa_path = (options.get("coa_csv") or "").strip()
        if not suppliers_path and not coa_path:
            raise CommandError("Provide --suppliers-xls and/or --coa-csv.")

        dry_run = not options.get("confirm")
        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN - pass --confirm to apply."))

        with transaction.atomic():
            if suppliers_path:
                result = sync_supplier_reported_balances(Path(suppliers_path), dry_run=dry_run)
                self.stdout.write(
                    f"Suppliers: updated={result['updated']} skipped={result['skipped']} "
                    f"missing={result['missing_suppliers']}"
                )
                for change in result["changes"]:
                    self.stdout.write(f"  {change['display_name']}: {change['old']} -> {change['new']}")

            if coa_path:
                result = sync_coa_starting_balances(Path(coa_path), dry_run=dry_run)
                self.stdout.write(
                    f"COA: updated={result['updated']} skipped={result['skipped']} "
                    f"missing={result['missing_accounts']}"
                )
                for change in result["changes"]:
                    self.stdout.write(f"  {change['code']} {change['name']}: {change['old']} -> {change['new']}")

            if dry_run:
                transaction.set_rollback(True)
