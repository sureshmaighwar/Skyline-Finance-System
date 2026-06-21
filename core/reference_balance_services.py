"""QuickBooks reference balance sync helpers (Suppliers.xls, Account List.csv)."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from django.db.models import Q

from core.accounting_docs_services import calc_supplier_open_balance
from core.import_services.base import parse_decimal
from core.import_services.chart_of_accounts import preview_rows as coa_preview_rows, suggested_mapping as coa_mapping
from core.import_services.suppliers import preview_rows as supplier_preview_rows, suggested_mapping as supplier_mapping
from core.import_services.reference_file_io import read_csv_rows, read_xls_rows
from core.models import BankAccount, CustomerProject, Supplier

_TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


def normalize_supplier_label(text: str) -> str:
    """Normalize QB vendor label for fuzzy DB matching."""
    label = re.sub(r"\s+", " ", (text or "").strip()).lower()
    label = re.sub(r"\s+(usd|egp)\s*$", "", label, flags=re.I)
    return label.strip()


def resolve_supplier_for_qb_name(display_name: str, account_no: str = "") -> Supplier | None:
    """Match Suppliers.xls row to Supplier — exact, account_no, then normalized display name."""
    name = (display_name or "").strip()
    if not name:
        return None

    by_exact = Supplier.objects.filter(display_name__iexact=name).first()
    if by_exact:
        return by_exact

    acct = (account_no or "").strip()
    if acct:
        by_acct = Supplier.objects.filter(account_no__iexact=acct).first()
        if by_acct:
            return by_acct

    target_norm = normalize_supplier_label(name)
    if not target_norm:
        return None

    for supplier in Supplier.objects.filter(is_active=True).only("id", "display_name", "account_no"):
        if normalize_supplier_label(supplier.display_name) == target_norm:
            return supplier
    return None


def validate_supplier_list_balances(path: Path, *, tolerance: Decimal = _TWO) -> dict[str, Any]:
    """Compare Suppliers.xls reference balances to Supplier.reported_open_balance."""
    headers, rows = read_xls_rows(path) if path.suffix.lower() in {".xls", ".xlsx"} else read_csv_rows(path)
    if not headers:
        return {"error": f"No headers in {path}", "mismatches": [], "missing_db": [], "null_reported": []}

    mapping = supplier_mapping(headers)
    preview = supplier_preview_rows(rows, headers, mapping, {"import_balances": True, "update_existing": True})

    mismatches: list[dict[str, Any]] = []
    missing_db: list[str] = []
    null_reported: list[str] = []
    matched_ok = 0

    for row in preview.get("parsed_rows") or []:
        if row.get("errors") or row.get("action") == "skip":
            continue
        display_name = row.get("display_name") or ""
        ref_balance = parse_decimal(str(row.get("reference_balance") or ""))
        if ref_balance is None:
            continue
        expected = _quantize(ref_balance)
        supplier = resolve_supplier_for_qb_name(display_name, str(row.get("account_no") or ""))
        if not supplier:
            missing_db.append(display_name)
            continue
        reported = supplier.reported_open_balance
        live = calc_supplier_open_balance(supplier.id)
        if reported is None:
            null_reported.append(display_name)
            mismatches.append(
                {
                    "display_name": display_name,
                    "xls_balance": str(expected),
                    "reported_open_balance": None,
                    "live_open_balance": str(live),
                    "delta": str(expected - live),
                }
            )
            continue
        delta = _quantize(reported) - expected
        if abs(delta) > tolerance:
            mismatches.append(
                {
                    "display_name": display_name,
                    "xls_balance": str(expected),
                    "reported_open_balance": str(_quantize(reported)),
                    "live_open_balance": str(live),
                    "delta": str(delta),
                }
            )
        else:
            matched_ok += 1

    return {
        "path": str(path),
        "matched_ok": matched_ok,
        "mismatch_count": len(mismatches),
        "missing_db_count": len(missing_db),
        "null_reported_count": len(null_reported),
        "mismatches": mismatches[:50],
        "missing_db": missing_db[:50],
        "null_reported": null_reported[:50],
    }


def validate_coa_reference_balances(path: Path, *, tolerance: Decimal = _TWO) -> dict[str, Any]:
    """Compare Account List.csv balances to BankAccount.reference_balance."""
    headers, rows = read_csv_rows(path)
    if not headers:
        return {"error": f"No headers in {path}", "mismatches": [], "missing_db": []}

    mapping = coa_mapping(headers)
    preview = coa_preview_rows(
        rows,
        headers,
        mapping,
        {"import_balances": True, "update_existing": True, "balance_mode": "set_from_csv"},
    )

    mismatches: list[dict[str, Any]] = []
    missing_db: list[str] = []
    matched_ok = 0

    for row in preview.get("parsed_rows") or []:
        if row.get("errors") or row.get("action") == "skip":
            continue
        code = (row.get("code") or "").strip()
        starting_raw = row.get("starting_balance") or row.get("reference_balance") or ""
        expected = parse_decimal(str(starting_raw))
        if expected is None or not code:
            continue
        expected = _quantize(expected)
        account = BankAccount.objects.filter(code=code).first()
        if not account:
            missing_db.append(code)
            continue
        actual = _quantize(Decimal(str(getattr(account, "reference_balance", None) or account.starting_balance or "0")))
        delta = actual - expected
        if abs(delta) > tolerance:
            mismatches.append(
                {
                    "code": code,
                    "name": account.name,
                    "csv_balance": str(expected),
                    "reference_balance": str(actual),
                    "delta": str(delta),
                }
            )
        else:
            matched_ok += 1

    return {
        "path": str(path),
        "matched_ok": matched_ok,
        "mismatch_count": len(mismatches),
        "missing_db_count": len(missing_db),
        "mismatches": mismatches[:50],
        "missing_db": missing_db[:50],
    }


def validate_projects_master_count(
    projects_dir: Path,
    *,
    pattern: str = "Projects*.xlsx",
) -> dict[str, Any]:
    """Compare Projects*.xlsx importable row count to active CustomerProject rows."""
    from core.import_services import projects as projects_module

    if not projects_dir.is_dir():
        return {"error": f"Directory not found: {projects_dir}", "missing_db": [], "extra_db": []}

    expected: list[dict[str, str]] = []
    for path in sorted(projects_dir.glob(pattern)):
        headers, rows = projects_module.load_projects_rows(path.read_bytes())
        if not headers:
            continue
        mapping = projects_module.suggested_mapping(headers)
        for idx, row in enumerate(rows):
            parsed = projects_module._parse_row(row, mapping, idx + 2)
            if parsed.get("errors") or not parsed.get("project_name"):
                continue
            expected.append(
                {
                    "project_name": parsed["project_name"],
                    "customer_name": parsed.get("customer_name") or "",
                    "source_file": path.name,
                }
            )

    missing_db: list[str] = []
    matched_ok = 0
    for item in expected:
        name = item["project_name"]
        customer = item["customer_name"]
        qs = CustomerProject.objects.filter(name__iexact=name, is_active=True)
        if customer:
            qs = qs.filter(Q(customer__name__iexact=customer) | Q(customer__display_name__iexact=customer))
        if qs.exists():
            matched_ok += 1
        else:
            missing_db.append(f"{name} ({customer or 'no customer'}) [{item['source_file']}]")

    db_count = CustomerProject.objects.filter(is_active=True).count()
    return {
        "projects_dir": str(projects_dir),
        "expected_count": len(expected),
        "db_count": db_count,
        "matched_ok": matched_ok,
        "missing_db_count": len(missing_db),
        "missing_db": missing_db[:50],
    }


def validate_suppliers_master_count(path: Path) -> dict[str, Any]:
    """Compare Suppliers.xls vendor row count to Supplier rows (no balance check)."""
    headers, rows = read_xls_rows(path) if path.suffix.lower() in {".xls", ".xlsx"} else read_csv_rows(path)
    if not headers:
        return {"error": f"No headers in {path}", "missing_db": []}

    mapping = supplier_mapping(headers)
    preview = supplier_preview_rows(rows, headers, mapping, {"import_balances": False, "update_existing": True})

    missing_db: list[str] = []
    matched_ok = 0
    expected_count = 0
    for row in preview.get("parsed_rows") or []:
        if row.get("errors") or row.get("action") == "skip":
            continue
        expected_count += 1
        display_name = row.get("display_name") or ""
        supplier = resolve_supplier_for_qb_name(display_name, str(row.get("account_no") or ""))
        if supplier:
            matched_ok += 1
        else:
            missing_db.append(display_name)

    db_count = Supplier.objects.filter(is_active=True).count()
    return {
        "path": str(path),
        "expected_count": expected_count,
        "db_count": db_count,
        "matched_ok": matched_ok,
        "missing_db_count": len(missing_db),
        "missing_db": missing_db[:50],
    }
