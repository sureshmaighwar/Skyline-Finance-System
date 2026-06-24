"""Validate live COA cumulative balances against QuickBooks reference exports."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from django.db import transaction
from django.db.models import Q

from core.bank_services import _bulk_manual_balance_deltas, _display_bank_balance
from core.import_services.base import load_tabular_rows, parse_decimal
from core.import_services.chart_of_accounts import preview_rows as coa_preview_rows, suggested_mapping as coa_mapping
from core.import_services.gl_foreign_account_classifier import is_true_foreign_account
from core.import_services.gl_foreign_workbook_parser import iter_summary_validation_rows
from core.import_services.gl_workbook_analyze import analyze_workbook
from core.import_services.gl_workbook_summary import extract_account_code, parse_summary_sheet
from core.models import BankAccount, BankRegisterEntry

_TWO = Decimal("0.01")

PL_ACCOUNT_TYPES: frozenset[str] = frozenset(
    {"income", "other_income", "expense", "other_expense", "cost_of_goods_sold"}
)


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


def _load_coa_csv_expectations(path: Path) -> dict[str, Decimal]:
    """Map account code -> expected balance from Account List.csv."""
    if not path.is_file():
        return {}
    headers, rows = load_tabular_rows(path.read_bytes(), path.name, entity="chart_of_accounts")
    if not headers:
        return {}
    mapping = coa_mapping(headers)
    preview = coa_preview_rows(
        rows,
        headers,
        mapping,
        {"import_balances": True, "update_existing": True, "balance_mode": "set_from_csv"},
    )
    out: dict[str, Decimal] = {}
    for row in preview.get("parsed_rows") or []:
        if row.get("errors") or row.get("action") == "skip":
            continue
        code = (row.get("code") or "").strip()
        ref_raw = row.get("reference_balance") or ""
        expected = parse_decimal(str(ref_raw))
        if expected is None:
            expected = parse_decimal(str(row.get("starting_balance") or ""))
        if expected is None or not code:
            continue
        out[code] = _quantize(expected)
    return out


def _load_fx_summary_expectations(workbook_path: Path) -> dict[str, Decimal]:
    """Map account code -> ending foreign balance from FX workbook Summary tab."""
    out: dict[str, Decimal] = {}
    for row in iter_summary_validation_rows(workbook_path):
        code = extract_account_code(row.account_code or "") or (row.account_code or "").strip()
        if not code:
            continue
        parsed = parse_decimal(row.ending_foreign_balance or "")
        if parsed is not None:
            out[code] = _quantize(parsed)
    return out


def _register_counts(account_id: int, *, gl_run_id: int | None) -> dict[str, int]:
    qs = BankRegisterEntry.objects.filter(bank_account_id=account_id, affects_balance=True)
    total = qs.count()
    non_gl = qs.filter(Q(import_run_id__isnull=True) | ~Q(import_run_id=gl_run_id)).count() if gl_run_id else qs.filter(
        import_run_id__isnull=True
    ).count()
    return {"register_row_count": total, "non_gl_row_count": non_gl}


def is_pl_account_type(account: BankAccount) -> bool:
    """True for income/expense P&L account types (Account List balance often 0)."""
    return (account.account_type or "").lower() in PL_ACCOUNT_TYPES


def gl_summary_net_by_code(workbook_path: Path) -> dict[str, Decimal]:
    """Map account code -> net_amount from GL all-accounts workbook Summary tab."""
    if not workbook_path.is_file():
        return {}
    out: dict[str, Decimal] = {}
    for row in parse_summary_sheet(workbook_path):
        code = (row.account_code or "").strip()
        if not code:
            continue
        out[code] = _quantize(row.net_amount)
    return out


def gl_workbook_net_by_code(workbook_path: Path) -> dict[str, Decimal]:
    """Map account code -> sum(Amount) from GL all-accounts workbook detail sheets."""
    if not workbook_path.is_file():
        return {}
    analysis = analyze_workbook(workbook_path)
    out: dict[str, Decimal] = {}
    for sheet, net in analysis.net_by_sheet.items():
        code = extract_account_code(sheet)
        if not code:
            continue
        out[code] = _quantize(out.get(code, Decimal("0")) + net)
    return out


def _bulk_gl_register_deltas(account_ids: list[int], *, import_run_id: int) -> dict[int, Decimal]:
    """Per-account signed register delta from GL import run rows (EGP or foreign magnitude)."""
    from core.bank_services import _ledger_signed_delta

    if not account_ids:
        return {}
    accounts = {
        row.id: row
        for row in BankAccount.objects.filter(id__in=account_ids).select_related("currency")
    }
    out: dict[int, Decimal] = {aid: Decimal("0") for aid in account_ids}
    qs = (
        BankRegisterEntry.objects.filter(
            bank_account_id__in=account_ids,
            affects_balance=True,
            import_run_id=import_run_id,
        )
        .select_related("bank_account", "bank_account__currency")
        .only(
            "bank_account_id",
            "side",
            "amount",
            "foreign_amount",
            "exchange_rate",
        )
    )
    for entry in qs.iterator(chunk_size=500):
        account = accounts.get(entry.bank_account_id)
        if not account:
            continue
        out[entry.bank_account_id] += _ledger_signed_delta(entry, account)
    return {aid: _quantize(val) for aid, val in out.items()}


def classify_coa_mismatch(
    *,
    non_gl_row_count: int,
    register_gl_delta: Decimal,
    summary_expected: Decimal | None,
    live_balance: Decimal,
    tolerance: Decimal = _TWO,
) -> str:
    """Classify balance drift: corrupt data, missing GL, display-only, or ok."""
    if non_gl_row_count > 0:
        return "corrupt_non_gl"
    if summary_expected is not None:
        if abs(register_gl_delta) <= tolerance and abs(summary_expected) > tolerance:
            return "missing_gl"
        if abs(register_gl_delta - summary_expected) > tolerance:
            return "gl_register_drift"
    if summary_expected is not None and abs(live_balance - summary_expected) > tolerance:
        return "display_only"
    return "ok"


def validate_coa_gl_register_truth(
    *,
    gl_workbook: Path,
    import_run_id: int,
    fx_workbook: Path | None = None,
    coa_csv: Path | None = None,
    tolerance: Decimal = _TWO,
) -> dict[str, Any]:
    """Validate register GL delta and live balance vs GL/FX Summary sheets."""
    if not gl_workbook.is_file():
        return {"error": f"GL workbook not found: {gl_workbook}", "mismatches": []}

    csv_map = _load_coa_csv_expectations(coa_csv) if coa_csv and coa_csv.is_file() else {}
    gl_summary = gl_summary_net_by_code(gl_workbook)
    gl_detail = gl_workbook_net_by_code(gl_workbook)
    fx_summary = _load_fx_summary_expectations(fx_workbook) if fx_workbook and fx_workbook.is_file() else {}

    accounts = list(BankAccount.objects.filter(is_active=True).select_related("currency").order_by("code"))
    account_ids = [a.id for a in accounts]
    all_deltas = _bulk_manual_balance_deltas(account_ids)
    gl_deltas = _bulk_gl_register_deltas(account_ids, import_run_id=import_run_id)

    rows: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    matched_ok = 0

    for account in accounts:
        is_foreign = is_true_foreign_account(account)
        summary_net = fx_summary.get(account.code) if is_foreign else gl_summary.get(account.code)
        if summary_net is None and not is_foreign:
            summary_net = gl_detail.get(account.code)
        if summary_net is None:
            continue

        register_gl = gl_deltas.get(account.id, Decimal("0"))
        register_all = all_deltas.get(account.id, Decimal("0"))
        live = _display_bank_balance(account, register_all)
        counts = _register_counts(account.id, gl_run_id=import_run_id)
        csv_ref = csv_map.get(account.code)

        delta_gl_vs_summary = _quantize(register_gl - summary_net)
        mismatch_class = classify_coa_mismatch(
            non_gl_row_count=counts["non_gl_row_count"],
            register_gl_delta=register_gl,
            summary_expected=summary_net,
            live_balance=live,
            tolerance=tolerance,
        )

        fail_reasons: list[str] = []
        if counts["non_gl_row_count"] > 0:
            fail_reasons.append("non_gl_rows")
        if abs(register_gl - summary_net) > tolerance:
            fail_reasons.append("register_gl_vs_summary")
        if abs(live - summary_net) > tolerance:
            fail_reasons.append("live_vs_summary")
        qb_ref = _quantize(Decimal(str(getattr(account, "reference_balance", None) or account.starting_balance or "0")))
        qb_vs_bank = abs(qb_ref - live) > tolerance
        qb_vs_summary = abs(qb_ref - summary_net) > tolerance
        if qb_vs_bank:
            row_qb_check = "quickbooks_vs_bank"
        else:
            row_qb_check = ""
        if qb_vs_summary:
            row_qb_check_summary = "quickbooks_vs_summary"
        else:
            row_qb_check_summary = ""

        row = {
            "code": account.code,
            "name": account.name,
            "currency": account.currency.code if account.currency_id else "",
            "account_class": "foreign" if is_foreign else "egp",
            "summary_expected": str(summary_net),
            "gl_summary_net": str(gl_summary.get(account.code, "")) if not is_foreign else "",
            "gl_detail_net": str(gl_detail.get(account.code, "")) if not is_foreign else "",
            "csv_reference": str(csv_ref) if csv_ref is not None else "",
            "register_gl_delta": str(register_gl),
            "register_delta_all": str(_quantize(register_all)),
            "live_bank_balance": str(live),
            "quickbooks_balance": str(qb_ref),
            "starting_balance": str(_quantize(Decimal(str(account.starting_balance or "0")))),
            "delta_gl_vs_summary": str(delta_gl_vs_summary),
            "delta_live_vs_summary": str(_quantize(live - summary_net)),
            "delta_qb_vs_bank": str(_quantize(qb_ref - live)),
            "delta_qb_vs_summary": str(_quantize(qb_ref - summary_net)),
            "mismatch_class": mismatch_class,
            "quickbooks_vs_bank_pending": row_qb_check or None,
            "quickbooks_vs_summary_pending": row_qb_check_summary or None,
            **counts,
        }
        rows.append(row)

        if fail_reasons:
            mismatches.append({**row, "checks_failed": fail_reasons})
        else:
            matched_ok += 1

    priority = {"corrupt_non_gl": 0, "missing_gl": 1, "gl_register_drift": 2, "display_only": 3, "ok": 4}
    rows.sort(key=lambda r: (priority.get(str(r["mismatch_class"]), 9), r["code"]))

    return {
        "coa_csv": str(coa_csv) if coa_csv else "",
        "gl_workbook": str(gl_workbook),
        "fx_workbook": str(fx_workbook) if fx_workbook else "",
        "import_run_id": import_run_id,
        "accounts_checked": len(rows),
        "matched_ok": matched_ok,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "rows": rows,
    }


def validate_coa_all_balances(
    *,
    coa_csv: Path | None = None,
    gl_workbook: Path | None = None,
    fx_workbook: Path | None = None,
    tolerance: Decimal = _TWO,
    gl_run_id: int | None = None,
) -> dict[str, Any]:
    """Compare live COA balances to GL Summary (EGP) and FX Summary (foreign)."""
    egp_expected: dict[str, Decimal] = {}
    if gl_workbook and gl_workbook.is_file():
        egp_expected = gl_summary_net_by_code(gl_workbook)
    elif coa_csv and coa_csv.is_file():
        egp_expected = _load_coa_csv_expectations(coa_csv)

    foreign_expected: dict[str, Decimal] = {}
    if fx_workbook and fx_workbook.is_file():
        foreign_expected = _load_fx_summary_expectations(fx_workbook)

    if not egp_expected and not foreign_expected:
        return {"error": "Provide gl_workbook and/or fx_workbook for Summary validation.", "mismatches": []}

    accounts = list(BankAccount.objects.filter(is_active=True).select_related("currency").order_by("code"))
    account_ids = [account.id for account in accounts]
    deltas = _bulk_manual_balance_deltas(account_ids)

    mismatches: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    matched_ok = 0

    for account in accounts:
        delta = deltas.get(account.id, Decimal("0"))
        actual = _display_bank_balance(account, delta)
        counts = _register_counts(account.id, gl_run_id=gl_run_id)

        if is_true_foreign_account(account):
            expected = foreign_expected.get(account.code)
            source = "fx_summary"
            if expected is None:
                continue
        else:
            expected = egp_expected.get(account.code)
            source = "gl_summary"
            if expected is None:
                continue

        ref_bal = _quantize(Decimal(str(getattr(account, "reference_balance", None) or account.starting_balance or "0")))
        diag = {
            "code": account.code,
            "name": account.name,
            "currency": account.currency.code if account.currency_id else "",
            "source": source,
            "reference_balance": str(ref_bal),
            "register_delta": str(_quantize(delta)),
            "expected": str(expected),
            "actual": str(actual),
            "delta": str(_quantize(actual - expected)),
            **counts,
        }
        diagnostics.append(diag)

        if abs(actual - expected) > tolerance:
            mismatches.append({**diag, "check": "live_balance_vs_summary"})
        elif abs(ref_bal - actual) > tolerance:
            mismatches.append({**diag, "check": "quickbooks_vs_bank"})
        elif abs(ref_bal - expected) > tolerance:
            mismatches.append({**diag, "check": "quickbooks_vs_summary"})
        else:
            matched_ok += 1

    return {
        "coa_csv": str(coa_csv) if coa_csv else "",
        "gl_workbook": str(gl_workbook) if gl_workbook else "",
        "fx_workbook": str(fx_workbook) if fx_workbook else "",
        "egp_accounts_in_summary": len(egp_expected),
        "foreign_accounts_in_summary": len(foreign_expected),
        "accounts_checked": matched_ok + len(mismatches),
        "matched_ok": matched_ok,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "diagnostics": diagnostics[:50],
    }


def _coa_reference_sync_target(
    account: BankAccount,
    *,
    gl_summary: dict[str, Decimal],
    fx_summary: dict[str, Decimal],
    all_deltas: dict[int, Decimal],
    gl_deltas: dict[int, Decimal],
    tolerance: Decimal,
) -> tuple[Decimal | None, Decimal, str]:
    """Return (target_reference_or_None, live_balance, source) for one account.

    Foreign accounts always show a foreign-currency reference: the FX Summary value
    when present, otherwise the live foreign register rollup (the same value used for
    Bank Balance). This prevents a foreign account from displaying its EGP equivalent
    in the QuickBooks Balance column (e.g. BM Bank USD showing 650000 EGP instead of
    13635 USD).
    """
    is_foreign = is_true_foreign_account(account)
    register_all = all_deltas.get(account.id, Decimal("0"))
    live = _display_bank_balance(account, register_all)

    if is_foreign:
        summary_net = fx_summary.get(account.code)
        if summary_net is not None:
            if abs(live - summary_net) <= tolerance:
                return summary_net, live, "fx_summary"
            return None, live, "fx_summary_mismatch"
        # Foreign account absent from FX Summary: reference must equal the foreign
        # rollup that Bank Balance already shows, never the EGP equivalent.
        return live, live, "foreign_register_rollup"

    summary_net = gl_summary.get(account.code)
    if summary_net is None:
        return None, live, "no_summary"
    register_gl = gl_deltas.get(account.id, register_all)
    if abs(register_gl - summary_net) <= tolerance and abs(live - summary_net) <= tolerance:
        return summary_net, live, "gl_summary"
    return None, live, "gl_summary_mismatch"


def preview_sync_coa_reference_from_summary(
    *,
    gl_workbook: Path,
    fx_workbook: Path | None = None,
    import_run_id: int | None = None,
    tolerance: Decimal = _TWO,
) -> dict[str, Any]:
    """Preview setting reference_balance to GL/FX Summary when register already matches."""
    if not gl_workbook.is_file():
        return {"error": f"GL workbook not found: {gl_workbook}", "rows": []}

    gl_summary = gl_summary_net_by_code(gl_workbook)
    fx_summary = _load_fx_summary_expectations(fx_workbook) if fx_workbook and fx_workbook.is_file() else {}
    accounts = list(BankAccount.objects.filter(is_active=True).select_related("currency").order_by("code"))
    account_ids = [a.id for a in accounts]
    all_deltas = _bulk_manual_balance_deltas(account_ids)
    gl_deltas = _bulk_gl_register_deltas(account_ids, import_run_id=import_run_id) if import_run_id else {}

    rows: list[dict[str, Any]] = []
    for account in accounts:
        target, live, source = _coa_reference_sync_target(
            account,
            gl_summary=gl_summary,
            fx_summary=fx_summary,
            all_deltas=all_deltas,
            gl_deltas=gl_deltas,
            tolerance=tolerance,
        )
        if target is None:
            continue
        current_ref = _quantize(
            Decimal(str(getattr(account, "reference_balance", None) or account.starting_balance or "0"))
        )
        if current_ref == target:
            continue
        rows.append(
            {
                "code": account.code,
                "name": account.name,
                "reference_balance_before": str(current_ref),
                "reference_balance_after": str(target),
                "bank_balance": str(live),
                "source": source,
            }
        )
    return {"accounts_to_update": len(rows), "rows": rows[:100], "dry_run": True}


@transaction.atomic
def sync_coa_reference_from_summary(
    *,
    gl_workbook: Path,
    fx_workbook: Path | None = None,
    import_run_id: int | None = None,
    tolerance: Decimal = _TWO,
) -> dict[str, Any]:
    """Set reference_balance to GL/FX Summary value when register matches summary (no starting_balance change)."""
    preview = preview_sync_coa_reference_from_summary(
        gl_workbook=gl_workbook,
        fx_workbook=fx_workbook,
        import_run_id=import_run_id,
        tolerance=tolerance,
    )
    if preview.get("error"):
        return preview

    gl_summary = gl_summary_net_by_code(gl_workbook)
    fx_summary = _load_fx_summary_expectations(fx_workbook) if fx_workbook and fx_workbook.is_file() else {}
    accounts = list(BankAccount.objects.filter(is_active=True).select_related("currency"))
    account_ids = [a.id for a in accounts]
    all_deltas = _bulk_manual_balance_deltas(account_ids)
    gl_deltas = _bulk_gl_register_deltas(account_ids, import_run_id=import_run_id) if import_run_id else {}

    updated = 0
    with transaction.atomic():
        for account in accounts:
            target, _live, _source = _coa_reference_sync_target(
                account,
                gl_summary=gl_summary,
                fx_summary=fx_summary,
                all_deltas=all_deltas,
                gl_deltas=gl_deltas,
                tolerance=tolerance,
            )
            if target is None:
                continue
            current_ref = _quantize(
                Decimal(str(getattr(account, "reference_balance", None) or account.starting_balance or "0"))
            )
            if current_ref == target:
                continue
            account.reference_balance = target
            account.save(update_fields=["reference_balance", "updated_at"])
            updated += 1

    return {**preview, "accounts_updated": updated, "dry_run": False}
