"""Rebuild COA register rows from GL RawLedgerRow and rebaseline starting balances."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from django.db import transaction

from core.bank_services import _bulk_manual_balance_deltas, _display_bank_balance, _quickbooks_reference_balance
from core.coa_account_diagnose_services import _workbook_signed_amount_sum, raw_rows_for_account_code
from core.coa_balance_validation_services import _load_coa_csv_expectations, _quantize
from core.import_services.gl_all_accounts_pipeline import _parse_date, _signed_amount
from core.models import BankAccount, BankRegisterEntry, BankTransactionType, ImportRun, RawLedgerRow

_TWO = Decimal("0.01")


def preview_rebuild_account_register_from_gl(
    *,
    account_code: str,
    import_run_id: int,
    gl_workbook: Path | None = None,
) -> dict[str, Any]:
    """Preview deleting and recreating GL register rows for one account."""
    account = BankAccount.objects.filter(code=account_code, is_active=True).first()
    if not account:
        return {"error": f"Account not found: {account_code}"}
    run = ImportRun.objects.filter(pk=import_run_id).first()
    if not run:
        return {"error": f"ImportRun {import_run_id} not found"}

    before = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
    existing = BankRegisterEntry.objects.filter(bank_account=account, import_run_id=import_run_id).count()
    raw_rows = raw_rows_for_account_code(import_run_id=import_run_id, account_code=account_code)
    wb_sum = _workbook_signed_amount_sum(gl_workbook, account_code) if gl_workbook else None

    return {
        "account_code": account_code,
        "import_run_id": import_run_id,
        "register_rows_to_delete": existing,
        "raw_ledger_rows_to_rebuild": len(raw_rows),
        "register_delta_before": str(_quantize(before)),
        "gl_workbook_signed_amount_sum": str(wb_sum) if wb_sum is not None else "",
        "dry_run": True,
    }


@transaction.atomic
def rebuild_account_register_from_gl(
    *,
    account_code: str,
    import_run_id: int,
    user,
    gl_workbook: Path | None = None,
) -> dict[str, Any]:
    """Delete GL register rows for account+run and recreate from RawLedgerRow."""
    account = BankAccount.objects.filter(code=account_code, is_active=True).first()
    if not account:
        return {"error": f"Account not found: {account_code}"}
    run = ImportRun.objects.filter(pk=import_run_id).first()
    if not run:
        return {"error": f"ImportRun {import_run_id} not found"}

    before = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
    deleted, _ = BankRegisterEntry.objects.filter(bank_account=account, import_run_id=import_run_id).delete()

    raw_rows = raw_rows_for_account_code(import_run_id=import_run_id, account_code=account_code)
    tx_type_cache: dict[str, BankTransactionType] = {}
    created = 0

    for row in raw_rows:
        payload = row.raw_payload or {}
        entry_date = _parse_date(payload.get("Date") or "") or row.entry_date
        if not entry_date:
            continue
        tx_name = (payload.get("Transaction Type") or row.transaction_type or "Other").strip()[:100] or "Other"
        tx_type = tx_type_cache.get(tx_name)
        if tx_type is None:
            tx_type, _ = BankTransactionType.objects.get_or_create(name=tx_name, defaults={"kind": "other"})
            tx_type_cache[tx_name] = tx_type
        side, amount = _signed_amount(payload.get("Amount") or str(row.amount or "0"))
        BankRegisterEntry.objects.create(
            import_run=run,
            bank_account=account,
            entry_date=entry_date,
            transaction_type=tx_type,
            entry_name=(payload.get("Name") or "")[:500],
            memo=(payload.get("Memo/Description") or "")[:5000],
            side=side,
            amount=amount,
            source_type=BankRegisterEntry.SOURCE_MANUAL,
            source_sheet_name=row.source_sheet_name,
            source_row_number=row.source_row_number,
            raw_row_fingerprint=row.raw_row_fingerprint,
            affects_balance=True,
            created_by=user,
        )
        created += 1

    after = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
    wb_sum = _workbook_signed_amount_sum(gl_workbook, account_code) if gl_workbook else None

    return {
        "account_code": account_code,
        "import_run_id": import_run_id,
        "register_rows_deleted": deleted,
        "register_rows_created": created,
        "register_delta_before": str(_quantize(before)),
        "register_delta_after": str(_quantize(after)),
        "live_balance_before": str(_display_bank_balance(account, before)),
        "live_balance_after": str(_display_bank_balance(account, after)),
        "gl_workbook_signed_amount_sum": str(wb_sum) if wb_sum is not None else "",
        "dry_run": False,
    }


def preview_rebaseline_coa_starting_balances(
    *,
    coa_csv: Path,
    import_run_id: int | None = None,
) -> dict[str, Any]:
    """Preview starting_balance = reference_balance - register_delta per account."""
    if not coa_csv.is_file():
        return {"error": f"COA CSV not found: {coa_csv}", "rows": []}

    csv_map = _load_coa_csv_expectations(coa_csv)
    accounts = list(BankAccount.objects.filter(is_active=True).order_by("code"))
    deltas = _bulk_manual_balance_deltas([a.id for a in accounts])
    rows: list[dict[str, Any]] = []

    for account in accounts:
        ref = csv_map.get(account.code)
        if ref is None:
            ref = _quickbooks_reference_balance(account)
        delta = deltas.get(account.id, Decimal("0"))
        new_starting = _quantize(ref - delta)
        old_starting = _quantize(Decimal(str(account.starting_balance or "0")))
        if new_starting == old_starting:
            continue
        rows.append(
            {
                "code": account.code,
                "name": account.name,
                "reference_balance": str(ref),
                "register_delta": str(_quantize(delta)),
                "starting_balance_before": str(old_starting),
                "starting_balance_after": str(new_starting),
                "live_balance_after": str(_quantize(new_starting + delta)),
            }
        )

    return {
        "coa_csv": str(coa_csv),
        "import_run_id": import_run_id,
        "accounts_to_update": len(rows),
        "rows": rows[:50],
        "dry_run": True,
    }


@transaction.atomic
def rebaseline_coa_starting_balances(*, coa_csv: Path) -> dict[str, Any]:
    """Set starting_balance so live bank balance aligns with CSV reference."""
    if not coa_csv.is_file():
        return {"error": f"COA CSV not found: {coa_csv}"}

    csv_map = _load_coa_csv_expectations(coa_csv)
    accounts = list(BankAccount.objects.filter(is_active=True).order_by("code"))
    deltas = _bulk_manual_balance_deltas([a.id for a in accounts])
    updated = 0

    for account in accounts:
        ref = csv_map.get(account.code)
        if ref is None:
            ref = _quickbooks_reference_balance(account)
        delta = deltas.get(account.id, Decimal("0"))
        new_starting = _quantize(ref - delta)
        old_starting = _quantize(Decimal(str(account.starting_balance or "0")))
        if new_starting == old_starting:
            continue
        account.starting_balance = new_starting
        account.save(update_fields=["starting_balance", "updated_at"])
        updated += 1

    return {
        "coa_csv": str(coa_csv),
        "accounts_updated": updated,
        "dry_run": False,
    }


def preview_reset_coa_starting_balances(*, only_nonzero: bool = True) -> dict[str, Any]:
    """Preview zeroing starting_balance so bank_balance equals register delta."""
    accounts = list(BankAccount.objects.filter(is_active=True).order_by("code"))
    rows: list[dict[str, Any]] = []
    for account in accounts:
        old_starting = _quantize(Decimal(str(account.starting_balance or "0")))
        if only_nonzero and old_starting == Decimal("0"):
            continue
        delta = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
        rows.append(
            {
                "code": account.code,
                "name": account.name,
                "starting_balance_before": str(old_starting),
                "starting_balance_after": "0.00",
                "register_delta": str(_quantize(delta)),
                "live_balance_before": str(_display_bank_balance(account, delta)),
                "live_balance_after": str(_quantize(delta)),
            }
        )
    return {
        "accounts_to_update": len(rows),
        "rows": rows[:50],
        "dry_run": True,
    }


@transaction.atomic
def reset_coa_starting_balances(*, only_nonzero: bool = True) -> dict[str, Any]:
    """Set starting_balance to 0 so Bank Balance reflects GL register rollup only."""
    accounts = list(BankAccount.objects.filter(is_active=True).order_by("code"))
    updated = 0
    for account in accounts:
        old_starting = _quantize(Decimal(str(account.starting_balance or "0")))
        if only_nonzero and old_starting == Decimal("0"):
            continue
        account.starting_balance = Decimal("0")
        account.save(update_fields=["starting_balance", "updated_at"])
        updated += 1
    return {
        "accounts_updated": updated,
        "dry_run": False,
    }
