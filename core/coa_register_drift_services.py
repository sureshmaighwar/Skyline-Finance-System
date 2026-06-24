"""Row-level COA register vs GL/FX workbook drift audit and orphan row purge."""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from django.db import transaction

from core.bank_services import (
    _bulk_manual_balance_deltas,
    _display_bank_balance,
    _quickbooks_reference_balance,
)
from core.coa_balance_validation_services import (
    _bulk_gl_register_deltas,
    _load_fx_summary_expectations,
    _quantize,
    _register_counts,
    gl_summary_net_by_code,
)
from core.import_services.base import parse_decimal
from core.import_services.gl_all_accounts_pipeline import _signed_amount
from core.import_services.gl_foreign_account_classifier import is_true_foreign_account
from core.import_services.gl_foreign_workbook_parser import iter_foreign_workbook_rows, sheet_account_code
from core.import_services.gl_workbook_parser import iter_workbook_rows
from core.import_services.gl_workbook_summary import extract_account_code
from core.models import BankAccount, BankRegisterEntry, RawLedgerRow

_TWO = Decimal("0.01")


def _register_fingerprint(entry: BankRegisterEntry) -> str:
    side = entry.side or "debit"
    mag = _quantize(Decimal(str(entry.amount or "0")))
    memo = (entry.memo or "")[:80]
    date = entry.entry_date.isoformat() if entry.entry_date else ""
    return f"{date}|{side}|{mag}|{memo}"


def _is_coded_sheet_for_account(sheet_name: str, account_code: str) -> bool:
    """True when the workbook sheet name carries the target account code."""
    return extract_account_code(sheet_name or "") == account_code


def list_orphan_sheet_register_rows(
    *,
    account: BankAccount,
    import_run_id: int,
) -> list[BankRegisterEntry]:
    """Register rows posted from uncoded orphan sheets (e.g. Payroll Expenses -> 61001)."""
    extras: list[BankRegisterEntry] = []
    qs = BankRegisterEntry.objects.filter(
        bank_account=account,
        import_run_id=import_run_id,
        affects_balance=True,
    ).order_by("entry_date", "id")
    for entry in qs:
        sheet = (entry.source_sheet_name or "").strip()
        if not sheet:
            continue
        if not _is_coded_sheet_for_account(sheet, account.code):
            extras.append(entry)
    return extras


def _workbook_rows_by_fingerprint(
    workbook_path: Path,
    account_code: str,
    *,
    strict_sheet_code: bool = False,
) -> dict[str, dict[str, str]]:
    """Index workbook rows by date|side|amount|memo for an account."""
    out: dict[str, dict[str, str]] = {}
    for row in iter_workbook_rows(workbook_path):
        sheet_code = extract_account_code(row.sheet_name)
        dist_code = extract_account_code(row.raw_payload.get("Distribution Account") or "")
        if strict_sheet_code:
            if sheet_code != account_code:
                continue
        elif account_code not in {sheet_code, dist_code}:
            continue
        payload = row.raw_payload or {}
        amount_raw = payload.get("Amount") or ""
        amount = parse_decimal(amount_raw)
        if amount is None:
            continue
        side, mag = _signed_amount(amount_raw)
        memo = (payload.get("Memo/Description") or "")[:80]
        date = (payload.get("Date") or "")[:10]
        key = f"{date}|{side}|{mag}|{memo}"
        out[key] = payload
    return out


def _fx_workbook_fingerprints(workbook_path: Path, account_code: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    if not workbook_path.is_file():
        return out
    for row in iter_foreign_workbook_rows(workbook_path):
        if sheet_account_code(row.sheet_name) != account_code:
            continue
        payload = row.raw_payload or {}
        amount_raw = payload.get("Amount") or ""
        amount = parse_decimal(amount_raw)
        if amount is None:
            foreign_raw = row.fx_payload.get("Foreign Amount") or payload.get("Foreign Amount") or ""
            amount = parse_decimal(foreign_raw)
        if amount is None:
            continue
        side, mag = _signed_amount(amount_raw if parse_decimal(amount_raw or "") is not None else str(amount))
        memo = (payload.get("Memo/Description") or "")[:80]
        date = (payload.get("Date") or "")[:10]
        key = f"{date}|{side}|{mag}|{memo}"
        out[key] = payload
    return out


def list_extra_register_rows(
    *,
    account: BankAccount,
    import_run_id: int,
    workbook_index: dict[str, dict[str, str]],
) -> list[BankRegisterEntry]:
    """Register GL rows whose fingerprint is absent from the workbook index."""
    extras: list[BankRegisterEntry] = []
    qs = BankRegisterEntry.objects.filter(
        bank_account=account,
        import_run_id=import_run_id,
        affects_balance=True,
    ).order_by("entry_date", "id")
    for entry in qs:
        if _register_fingerprint(entry) not in workbook_index:
            extras.append(entry)
    return extras


def diagnose_coa_register_vs_workbook(
    *,
    account_code: str,
    import_run_id: int,
    gl_workbook: Path,
    strict_sheet_code: bool = True,
) -> dict[str, Any]:
    """Compare GL register rows vs workbook detail for one account."""
    account = BankAccount.objects.filter(code=account_code, is_active=True).first()
    if not account:
        return {"error": f"Account not found: {account_code}"}

    if not gl_workbook.is_file():
        return {"error": f"GL workbook not found: {gl_workbook}"}

    wb_index = _workbook_rows_by_fingerprint(gl_workbook, account_code, strict_sheet_code=strict_sheet_code)

    register_qs = BankRegisterEntry.objects.filter(
        bank_account=account,
        import_run_id=import_run_id,
        affects_balance=True,
    ).order_by("entry_date", "id")
    register_rows = list(register_qs)
    non_gl_count = BankRegisterEntry.objects.filter(
        bank_account=account,
        affects_balance=True,
    ).exclude(import_run_id=import_run_id).count()

    wb_signed = Decimal("0")
    for payload in wb_index.values():
        amt = parse_decimal(payload.get("Amount") or "")
        if amt is not None:
            wb_signed += amt

    reg_signed = Decimal("0")
    for entry in register_rows:
        mag = Decimal(str(entry.amount or "0"))
        if entry.side == "credit":
            reg_signed -= mag
        else:
            reg_signed += mag

    extra_entries = list_orphan_sheet_register_rows(
        account=account,
        import_run_id=import_run_id,
    )
    if not extra_entries and abs(reg_signed - wb_signed) > _TWO:
        extra_entries = list_extra_register_rows(
            account=account,
            import_run_id=import_run_id,
            workbook_index=wb_index,
        )
    extra_in_register = [
        {
            "register_id": str(entry.id),
            "date": entry.entry_date.isoformat() if entry.entry_date else "",
            "side": entry.side or "debit",
            "amount": str(_quantize(Decimal(str(entry.amount or "0")))),
            "memo": (entry.memo or "")[:80],
            "source_type": entry.source_type or "",
            "source_sheet_name": entry.source_sheet_name or "",
        }
        for entry in extra_entries[:50]
    ]

    return {
        "account_code": account_code,
        "import_run_id": import_run_id,
        "strict_sheet_code": strict_sheet_code,
        "workbook_row_count": len(wb_index),
        "register_gl_row_count": len(register_rows),
        "non_gl_register_row_count": non_gl_count,
        "workbook_signed_sum": str(_quantize(wb_signed)),
        "register_gl_signed_sum": str(_quantize(reg_signed)),
        "delta_register_vs_workbook": str(_quantize(reg_signed - wb_signed)),
        "extra_in_register": extra_in_register,
        "extra_in_register_count": len(extra_entries),
        "extra_register_ids": [entry.id for entry in extra_entries],
        "issue_summary": {
            k: v
            for k, v in {
                "non_gl_rows": non_gl_count,
                "register_workbook_drift": 1 if abs(reg_signed - wb_signed) > _TWO else 0,
                "extra_register_rows": len(extra_entries),
            }.items()
            if v
        },
    }


def preview_purge_coa_register_orphan_rows(
    *,
    account_code: str,
    import_run_id: int,
    gl_workbook: Path | None = None,
    fx_workbook: Path | None = None,
    strict_sheet_code: bool = True,
) -> dict[str, Any]:
    """Preview register rows to delete (not in coded workbook sheet)."""
    account = BankAccount.objects.filter(code=account_code, is_active=True).first()
    if not account:
        return {"error": f"Account not found: {account_code}"}

    if is_true_foreign_account(account):
        if not fx_workbook or not fx_workbook.is_file():
            return {"error": f"FX workbook required for foreign account {account_code}"}
        wb_index = _fx_workbook_fingerprints(fx_workbook, account_code)
    else:
        if not gl_workbook or not gl_workbook.is_file():
            return {"error": f"GL workbook required for EGP account {account_code}"}
        wb_index = _workbook_rows_by_fingerprint(gl_workbook, account_code, strict_sheet_code=strict_sheet_code)

    extras = list_orphan_sheet_register_rows(account=account, import_run_id=import_run_id)
    if not extras:
        extras = list_extra_register_rows(
            account=account,
            import_run_id=import_run_id,
            workbook_index=wb_index,
        )
    before = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
    delete_sum = Decimal("0")
    for entry in extras:
        mag = Decimal(str(entry.amount or "0"))
        delete_sum += mag if entry.side == "debit" else -mag

    return {
        "account_code": account_code,
        "import_run_id": import_run_id,
        "rows_to_delete": len(extras),
        "register_balance_before": str(_quantize(before)),
        "register_balance_after": str(_quantize(before - delete_sum)),
        "delete_sample": [
            {
                "id": entry.id,
                "date": entry.entry_date.isoformat() if entry.entry_date else "",
                "side": entry.side,
                "amount": str(entry.amount),
                "memo": (entry.memo or "")[:80],
                "source_sheet_name": entry.source_sheet_name or "",
            }
            for entry in extras[:25]
        ],
        "register_ids": [entry.id for entry in extras],
        "dry_run": True,
    }


@transaction.atomic
def purge_coa_register_orphan_rows(
    *,
    account_code: str,
    import_run_id: int,
    gl_workbook: Path | None = None,
    fx_workbook: Path | None = None,
    strict_sheet_code: bool = True,
) -> dict[str, Any]:
    """Delete register rows not present on the account's coded workbook sheet."""
    preview = preview_purge_coa_register_orphan_rows(
        account_code=account_code,
        import_run_id=import_run_id,
        gl_workbook=gl_workbook,
        fx_workbook=fx_workbook,
        strict_sheet_code=strict_sheet_code,
    )
    if preview.get("error"):
        return preview

    ids = preview.get("register_ids") or []
    deleted, _ = BankRegisterEntry.objects.filter(id__in=ids).delete()
    account = BankAccount.objects.filter(code=account_code).first()
    balance_after = Decimal("0")
    if account:
        balance_after = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))

    return {
        **preview,
        "rows_deleted": deleted,
        "register_balance_after": str(_quantize(balance_after)),
        "dry_run": False,
    }


def audit_coa_balance_drift(
    *,
    gl_workbook: Path,
    fx_workbook: Path | None,
    import_run_id: int,
    tolerance: Decimal = _TWO,
) -> dict[str, Any]:
    """Bulk audit: register vs GL/FX Summary; flag dual-column and row-level drift."""
    if not gl_workbook.is_file():
        return {"error": f"GL workbook not found: {gl_workbook}", "rows": []}

    gl_summary = gl_summary_net_by_code(gl_workbook)
    fx_summary = _load_fx_summary_expectations(fx_workbook) if fx_workbook and fx_workbook.is_file() else {}

    accounts = list(BankAccount.objects.filter(is_active=True).select_related("currency").order_by("code"))
    account_ids = [a.id for a in accounts]
    all_deltas = _bulk_manual_balance_deltas(account_ids)
    gl_deltas = _bulk_gl_register_deltas(account_ids, import_run_id=import_run_id)

    rows: list[dict[str, Any]] = []
    drift_accounts: list[dict[str, Any]] = []

    for account in accounts:
        is_foreign = is_true_foreign_account(account)
        summary_net = fx_summary.get(account.code) if is_foreign else gl_summary.get(account.code)
        if summary_net is None:
            continue

        register_gl = gl_deltas.get(account.id, Decimal("0"))
        register_all = all_deltas.get(account.id, Decimal("0"))
        live = _display_bank_balance(account, register_all)
        qb_ref = _quickbooks_reference_balance(account)
        counts = _register_counts(account.id, gl_run_id=import_run_id)

        extra_ids: list[int] = []
        if not is_foreign and abs(register_gl - summary_net) > tolerance:
            extra_ids = [
                entry.id
                for entry in list_orphan_sheet_register_rows(
                    account=account,
                    import_run_id=import_run_id,
                )
            ]

        fail_reasons: list[str] = []
        if counts["non_gl_row_count"] > 0:
            fail_reasons.append("non_gl_rows")
        if abs(register_gl - summary_net) > tolerance:
            fail_reasons.append("register_vs_summary")
        if abs(live - summary_net) > tolerance:
            fail_reasons.append("bank_vs_summary")
        if abs(qb_ref - live) > tolerance:
            fail_reasons.append("quickbooks_vs_bank")
        if abs(qb_ref - summary_net) > tolerance:
            fail_reasons.append("quickbooks_vs_summary")

        row = {
            "code": account.code,
            "name": account.name,
            "currency": account.currency.code if account.currency_id else "",
            "account_class": "foreign" if is_foreign else "egp",
            "summary_expected": str(summary_net),
            "register_gl_delta": str(register_gl),
            "bank_balance": str(live),
            "quickbooks_balance": str(qb_ref),
            "delta_register_vs_summary": str(_quantize(register_gl - summary_net)),
            "delta_bank_vs_summary": str(_quantize(live - summary_net)),
            "delta_qb_vs_bank": str(_quantize(qb_ref - live)),
            "extra_register_ids": json.dumps(extra_ids[:50]),
            "extra_register_count": len(extra_ids),
            "non_gl_row_count": counts["non_gl_row_count"],
            "checks_failed": fail_reasons,
        }
        rows.append(row)
        if fail_reasons:
            drift_accounts.append(row)

    return {
        "gl_workbook": str(gl_workbook),
        "fx_workbook": str(fx_workbook) if fx_workbook else "",
        "import_run_id": import_run_id,
        "accounts_audited": len(rows),
        "drift_account_count": len(drift_accounts),
        "drift_accounts": drift_accounts,
        "rows": rows,
    }
