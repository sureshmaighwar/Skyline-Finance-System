"""Reconciliation helpers for GL all-accounts imports."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings

from core.bank_services import compute_register_balance_delta
from core.import_services.gl_workbook_ap_simulator import count_workbook_rows_by_sheet
from core.import_services.gl_workbook_summary import extract_account_code
from core.models import BankAccount, ImportRun, RawLedgerRow


def _resolve_coa_account(sheet_name: str) -> BankAccount | None:
    """Match COA row by exact name or account code prefix (truncated sheet tabs)."""
    account = BankAccount.objects.filter(name__iexact=sheet_name).first()
    if account:
        return account
    code = extract_account_code(sheet_name)
    if not code:
        return None
    return BankAccount.objects.filter(code=code, is_active=True).first()


@dataclass
class ReconcileResult:
    summary: dict[str, Any]
    account_rows: list[dict[str, Any]]


def _dec(value: Any) -> Decimal:
    return Decimal(str(value or "0")).quantize(Decimal("0.01"))


def reconcile_import_run(run: ImportRun, *, workbook_path: str | Path | None = None) -> ReconcileResult:
    tolerance = Decimal(str(getattr(settings, "GL_IMPORT_AMOUNT_TOLERANCE", "0.01")))
    path = workbook_path or run.source_file_path
    workbook_counts: dict[str, int] = {}
    if path and Path(path).is_file():
        workbook_counts = count_workbook_rows_by_sheet(path)

    by_sheet: dict[str, dict[str, Any]] = {}
    for row in RawLedgerRow.objects.filter(import_run=run).values("source_sheet_name", "raw_payload", "parse_status"):
        sheet = str(row["source_sheet_name"] or "")
        item = by_sheet.setdefault(
            sheet,
            {
                "sheet_name": sheet,
                "row_count": 0,
                "quarantined_rows": 0,
                "summary_net_amount": Decimal("0.00"),
            },
        )
        item["row_count"] += 1
        payload = row.get("raw_payload") or {}
        item["summary_net_amount"] += _dec(payload.get("Amount"))
        if row.get("parse_status") == RawLedgerRow.STATUS_QUARANTINED:
            item["quarantined_rows"] += 1

    account_rows: list[dict[str, Any]] = []
    mismatched_accounts = 0
    row_count_mismatches = 0
    rows_staged = 0
    rows_quarantined = 0
    for _, stats in sorted(by_sheet.items(), key=lambda pair: pair[0]):
        rows_staged += int(stats["row_count"])
        rows_quarantined += int(stats["quarantined_rows"])
        account = _resolve_coa_account(stats["sheet_name"])
        live = compute_register_balance_delta(account) if account else Decimal("0.00")
        net = stats["summary_net_amount"].quantize(Decimal("0.01"))
        delta = (live - net).quantize(Decimal("0.01"))
        if abs(delta) > tolerance:
            mismatched_accounts += 1
        expected_rows = workbook_counts.get(stats["sheet_name"])
        row_count_delta = None
        if expected_rows is not None:
            row_count_delta = int(stats["row_count"]) - int(expected_rows)
            if row_count_delta != 0:
                row_count_mismatches += 1
        account_rows.append(
            {
                "sheet_name": stats["sheet_name"],
                "row_count": stats["row_count"],
                "workbook_row_count": expected_rows,
                "row_count_delta": row_count_delta,
                "quarantined_rows": stats["quarantined_rows"],
                "summary_net_amount": str(net),
                "live_ledger_balance": str(live),
                "delta": str(delta),
            }
        )
    return ReconcileResult(
        summary={
            "accounts_checked": len(account_rows),
            "rows_staged": rows_staged,
            "rows_quarantined": rows_quarantined,
            "mismatched_accounts": mismatched_accounts,
            "row_count_mismatches": row_count_mismatches,
        },
        account_rows=account_rows,
    )
