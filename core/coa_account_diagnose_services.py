"""Diagnose COA account balances vs QuickBooks references and GL workbooks."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from django.db.models import Case, DecimalField, Q, Sum, Value, When

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.bank_services import (
    _bulk_manual_balance_deltas,
    _display_bank_balance,
    _ledger_signed_delta,
    _quickbooks_reference_balance,
)
from core.coa_balance_validation_services import (
    _bulk_gl_register_deltas,
    classify_coa_mismatch,
    gl_summary_net_by_code,
    gl_workbook_net_by_code,
    _load_coa_csv_expectations,
)
from core.import_services.account_resolve import resolve_bank_account
from core.import_services.base import parse_decimal
from core.import_services.gl_workbook_parser import iter_workbook_rows
from core.import_services.gl_workbook_summary import extract_account_code
from core.models import BankAccount, BankRegisterEntry

_TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


def _workbook_signed_amount_sum(workbook_path: Path | None, account_code: str) -> Decimal | None:
    """Sum signed Amount column from workbook rows for an account."""
    if not workbook_path or not workbook_path.is_file():
        return None
    total = Decimal("0")
    found = False
    for row in iter_workbook_rows(workbook_path):
        sheet_code = extract_account_code(row.sheet_name)
        dist_code = extract_account_code(row.raw_payload.get("Distribution Account") or "")
        if account_code not in {sheet_code, dist_code}:
            continue
        amount = parse_decimal(row.raw_payload.get("Amount") or "")
        if amount is None:
            continue
        total += amount
        found = True
    return _quantize(total) if found else None


def _register_debit_credit_sums(account_id: int, *, import_run_id: int | None = None, gl_only: bool = False) -> dict[str, Decimal]:
    qs = BankRegisterEntry.objects.filter(bank_account_id=account_id, affects_balance=True)
    if gl_only and import_run_id is not None:
        qs = qs.filter(import_run_id=import_run_id)
    agg = qs.aggregate(
        debits=Sum(
            Case(
                When(side=SIDE_DEBIT, then="amount"),
                default=Value(0),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        ),
        credits=Sum(
            Case(
                When(side=SIDE_CREDIT, then="amount"),
                default=Value(0),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        ),
    )
    deb = _quantize(Decimal(str(agg["debits"] or "0")))
    cred = _quantize(Decimal(str(agg["credits"] or "0")))
    return {"debit_sum": deb, "credit_sum": cred, "net_debit_minus_credit": _quantize(deb - cred)}


def _scoped_register_delta(account: BankAccount, *, import_run_id: int | None) -> dict[str, str]:
    all_delta = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
    gl_delta = Decimal("0")
    non_gl_delta = Decimal("0")
    qs = BankRegisterEntry.objects.filter(bank_account=account, affects_balance=True).select_related(
        "bank_account", "bank_account__currency"
    )
    for entry in qs.iterator(chunk_size=500):
        signed = _ledger_signed_delta(entry, account)
        if import_run_id is not None and entry.import_run_id == import_run_id:
            gl_delta += signed
        elif import_run_id is None or entry.import_run_id is None or entry.import_run_id != import_run_id:
            non_gl_delta += signed
    return {
        "register_delta_all": str(_quantize(all_delta)),
        "register_delta_gl": str(_quantize(gl_delta)),
        "register_delta_non_gl": str(_quantize(non_gl_delta)),
    }


def _row_counts_by_source_type(account_id: int) -> dict[str, int]:
    out: dict[str, int] = {}
    rows = (
        BankRegisterEntry.objects.filter(bank_account_id=account_id, affects_balance=True)
        .values_list("source_type", flat=True)
    )
    for source_type in rows:
        key = source_type or "unknown"
        out[key] = out.get(key, 0) + 1
    return out


def diagnose_coa_account_balance(
    *,
    account_code: str,
    coa_csv: Path | None = None,
    gl_workbook: Path | None = None,
    supplemental_workbook: Path | None = None,
    import_run_id: int | None = None,
) -> dict[str, Any]:
    """Build a diagnostic report for one COA account."""
    account = BankAccount.objects.filter(code=account_code, is_active=True).select_related("currency").first()
    if not account:
        return {"error": f"Account not found: {account_code}"}

    csv_map = _load_coa_csv_expectations(coa_csv) if coa_csv and coa_csv.is_file() else {}
    csv_ref = csv_map.get(account_code)
    db_ref = _quickbooks_reference_balance(account)
    delta = _bulk_manual_balance_deltas([account.id]).get(account.id, Decimal("0"))
    live_display = _display_bank_balance(account, delta)
    scoped = _scoped_register_delta(account, import_run_id=import_run_id)
    drc = _register_debit_credit_sums(account.id)
    gl_drc = _register_debit_credit_sums(account.id, import_run_id=import_run_id, gl_only=True) if import_run_id else drc

    gl_wb_sum = _workbook_signed_amount_sum(gl_workbook, account_code)
    supp_sum = _workbook_signed_amount_sum(supplemental_workbook, account_code)

    reference_for_delta = csv_ref if csv_ref is not None else db_ref
    non_gl_delta = Decimal(str(scoped.get("register_delta_non_gl") or "0"))
    recommendation = ""
    if abs(non_gl_delta) > _TWO and abs(Decimal(str(scoped.get("register_delta_gl") or "0")) - db_ref) <= _TWO:
        recommendation = (
            "GL register delta matches reference; non-GL rows are causing drift. "
            "Run: rollback_account_register --account-code {code} --keep-import-run-id {run}".format(
                code=account.code,
                run=import_run_id or 1,
            )
        )
    return {
        "code": account.code,
        "name": account.name,
        "account_id": account.id,
        "currency": account.currency.code if account.currency_id else "",
        "import_run_id": import_run_id,
        "csv_reference_balance": str(csv_ref) if csv_ref is not None else "",
        "db_reference_balance": str(db_ref),
        "starting_balance": str(_quantize(Decimal(str(account.starting_balance or "0")))),
        "live_bank_balance": str(live_display),
        "delta_vs_csv": str(_quantize(live_display - reference_for_delta)) if csv_ref is not None else "",
        "delta_vs_db_reference": str(_quantize(live_display - db_ref)),
        "recommendation": recommendation,
        "gl_workbook_signed_amount_sum": str(gl_wb_sum) if gl_wb_sum is not None else "",
        "supplemental_signed_amount_sum": str(supp_sum) if supp_sum is not None else "",
        "row_counts_by_source_type": _row_counts_by_source_type(account.id),
        **scoped,
        **{f"all_{k}": str(v) for k, v in drc.items()},
        **{f"gl_{k}": str(v) for k, v in gl_drc.items()},
    }


def diagnose_coa_all_balances(
    *,
    coa_csv: Path,
    import_run_id: int | None = None,
    gl_workbook: Path | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List EGP accounts with GL/register/CSV drift and mismatch classification."""
    if not coa_csv.is_file():
        return {"error": f"COA CSV not found: {coa_csv}", "rows": []}

    csv_map = _load_coa_csv_expectations(coa_csv)
    summary_by_code = gl_summary_net_by_code(gl_workbook) if gl_workbook else {}
    wb_by_code = gl_workbook_net_by_code(gl_workbook) if gl_workbook else {}
    accounts = list(BankAccount.objects.filter(is_active=True).select_related("currency").order_by("code"))
    account_ids = [a.id for a in accounts]
    deltas = _bulk_manual_balance_deltas(account_ids)
    gl_deltas = (
        _bulk_gl_register_deltas(account_ids, import_run_id=import_run_id)
        if import_run_id
        else {}
    )
    rows: list[dict[str, Any]] = []

    for account in accounts:
        if (account.currency.code or "").upper() != "EGP":
            continue
        expected = csv_map.get(account.code)
        if expected is None:
            continue
        delta = deltas.get(account.id, Decimal("0"))
        register_gl = gl_deltas.get(account.id, Decimal("0")) if import_run_id else delta
        actual = _display_bank_balance(account, delta)
        drift = _quantize(actual - expected)
        counts = BankRegisterEntry.objects.filter(bank_account=account, affects_balance=True).count()
        non_gl = 0
        if import_run_id:
            non_gl = BankRegisterEntry.objects.filter(
                bank_account=account,
                affects_balance=True,
            ).filter(Q(import_run_id__isnull=True) | ~Q(import_run_id=import_run_id)).count()
        gl_wb_net = wb_by_code.get(account.code)
        summary_net = summary_by_code.get(account.code, gl_wb_net)
        delta_gl_vs_wb = (
            _quantize(register_gl - summary_net) if summary_net is not None else None
        )
        mismatch_class = classify_coa_mismatch(
            non_gl_row_count=non_gl,
            register_gl_delta=register_gl,
            summary_expected=summary_net,
            live_balance=actual,
        )
        rows.append(
            {
                "code": account.code,
                "name": account.name,
                "csv_reference_balance": str(expected),
                "db_reference_balance": str(_quickbooks_reference_balance(account)),
                "register_delta": str(_quantize(delta)),
                "register_delta_gl": str(_quantize(register_gl)),
                "gl_summary_net": str(summary_net) if summary_net is not None else "",
                "gl_workbook_net": str(gl_wb_net) if gl_wb_net is not None else "",
                "delta_gl_vs_summary": str(delta_gl_vs_wb) if delta_gl_vs_wb is not None else "",
                "live_bank_balance": str(actual),
                "delta_vs_csv": str(drift),
                "mismatch_class": mismatch_class,
                "register_row_count": counts,
                "non_gl_row_count": non_gl,
            }
        )

    priority = {"corrupt_non_gl": 0, "missing_gl": 1, "gl_register_drift": 2, "display_only": 3, "ok": 4}
    rows.sort(
        key=lambda r: (
            priority.get(str(r["mismatch_class"]), 9),
            -abs(Decimal(str(r["delta_vs_csv"]))),
        )
    )
    return {
        "coa_csv": str(coa_csv),
        "gl_workbook": str(gl_workbook) if gl_workbook else "",
        "import_run_id": import_run_id,
        "accounts_compared": len(rows),
        "rows": rows[:limit],
    }


def raw_rows_for_account_code(
    *,
    import_run_id: int,
    account_code: str,
    strict_code_only: bool = True,
) -> list[Any]:
    """RawLedgerRow items for an account (code-only match by default)."""
    from core.models import RawLedgerRow

    matched: list[Any] = []
    qs = RawLedgerRow.objects.filter(import_run_id=import_run_id).exclude(
        parse_status=RawLedgerRow.STATUS_QUARANTINED
    )
    qs = qs.filter(
        Q(source_sheet_name__startswith=f"{account_code} ") | Q(source_sheet_name=account_code)
    )
    for row in qs.iterator(chunk_size=500):
        payload = row.raw_payload or {}
        labels = (
            row.source_sheet_name or "",
            payload.get("Distribution Account") or "",
            payload.get("Account") or "",
        )
        codes = {extract_account_code(label) for label in labels if label}
        if account_code in codes:
            matched.append(row)
            continue
        if not strict_code_only:
            account = BankAccount.objects.filter(code=account_code).first()
            if account:
                for label in labels:
                    resolved = resolve_bank_account(label)
                    if resolved and resolved.id == account.id:
                        matched.append(row)
                        break
    return matched
