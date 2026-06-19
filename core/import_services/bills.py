"""Bill bulk import from QuickBooks-style CSV exports."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from django.db import transaction

from core.accounting_docs_services import create_bill
from core.import_services.base import (
    apply_import_balance_policy,
    build_suggested_mapping,
    finalize_import_balance_policy,
    parse_decimal,
    preview_slice,
    row_value,
    summarize_preview_rows,
)
from core.models import BankAccount, Bill, Currency, Supplier

ENTITY = "bills"

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "bill_date": ("bill date", "txn date", "date"),
    "due_date": ("due date",),
    "bill_no": ("bill no", "num", "reference", "ref no"),
    "supplier": ("vendor", "supplier", "payee"),
    "category_account": ("account", "category", "expense account", "split account"),
    "amount": ("amount", "open balance", "total"),
    "memo": ("memo", "memo/description", "description"),
    "currency": ("currency",),
}

SYSTEM_FIELDS = [
    {"key": "bill_date", "label": "Bill date", "required": True},
    {"key": "supplier", "label": "Supplier", "required": True},
    {"key": "category_account", "label": "Category account", "required": True},
    {"key": "amount", "label": "Amount", "required": True},
    {"key": "bill_no", "label": "Bill number", "required": False},
    {"key": "due_date", "label": "Due date", "required": False},
    {"key": "memo", "label": "Memo", "required": False},
]


def suggested_mapping(headers: list[str]) -> dict[str, str | None]:
    return build_suggested_mapping(headers, FIELD_ALIASES)


def _parse_date(raw: str) -> date | None:
    value = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _resolve_supplier(label: str) -> Supplier | None:
    text = (label or "").strip()
    if not text:
        return None
    exact = Supplier.objects.filter(display_name__iexact=text).first() or Supplier.objects.filter(
        company_name__iexact=text
    ).first()
    if exact:
        return exact
    normalized = " ".join(text.lower().split())
    for row in Supplier.objects.filter(is_active=True):
        if " ".join(row.display_name.lower().split()) == normalized:
            return row
        if row.company_name and " ".join(row.company_name.lower().split()) == normalized:
            return row
    if " - " in text:
        base = text.rsplit(" - ", 1)[0].strip()
        if base and base != text:
            return _resolve_supplier(base)
    return None


def _resolve_account(label: str) -> BankAccount | None:
    text = (label or "").strip()
    if not text:
        return None
    return BankAccount.objects.filter(code__iexact=text).first() or BankAccount.objects.filter(name__iexact=text).first()


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    preview: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        bill_date = _parse_date(row_value(row, mapping, "bill_date"))
        supplier = _resolve_supplier(row_value(row, mapping, "supplier"))
        category = _resolve_account(row_value(row, mapping, "category_account"))
        amount = parse_decimal(row_value(row, mapping, "amount"))
        errors: list[str] = []
        if not bill_date:
            errors.append("Invalid bill date.")
        if not supplier:
            errors.append("Supplier not found. Import suppliers first.")
        if not category:
            errors.append("Category account not found.")
        if amount is None or amount <= 0:
            errors.append("Amount must be greater than zero.")
        preview.append(
            {
                "row": idx,
                "action": "error" if errors else "create",
                "bill_date": bill_date.isoformat() if bill_date else row_value(row, mapping, "bill_date"),
                "supplier": supplier.display_name if supplier else row_value(row, mapping, "supplier"),
                "category_account": category.code if category else row_value(row, mapping, "category_account"),
                "amount": str(amount) if amount is not None else "",
                "bill_no": row_value(row, mapping, "bill_no"),
                "errors": errors,
                "warnings": [],
            }
        )
    return {
        "entity": ENTITY,
        "system_fields": SYSTEM_FIELDS,
        "suggested_mapping": suggested_mapping(headers),
        "column_mapping": mapping or suggested_mapping(headers),
        "rows": preview_slice(preview),
        "total_rows": len(preview),
        "summary": summarize_preview_rows(preview),
        "parsed_rows": preview,
    }


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    watermark, freeze_balances = apply_import_balance_policy(options)
    created = skipped = errors = 0
    error_rows: list[dict[str, Any]] = []

    for row in parsed_rows:
        if row.get("action") == "skip":
            skipped += 1
            continue
        if row.get("errors"):
            errors += 1
            error_rows.append(row)
            continue
        supplier = _resolve_supplier(str(row.get("supplier") or ""))
        category = _resolve_account(str(row.get("category_account") or ""))
        bill_date = _parse_date(str(row.get("bill_date") or ""))
        amount = parse_decimal(str(row.get("amount") or ""))
        if not supplier or not category or not bill_date or not amount:
            errors += 1
            error_rows.append(row)
            continue
        payload = {
            "supplier_id": supplier.id,
            "currency_id": supplier.currency_id,
            "bill_date": bill_date,
            "due_date": _parse_date(str(row.get("due_date") or "")) or bill_date,
            "bill_no": row.get("bill_no") or "",
            "memo": row.get("memo") or "",
            "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
            "category_lines": [
                {
                    "chart_account_id": category.id,
                    "description": row.get("memo") or category.name,
                    "amount": amount,
                    "tax_rate_id": None,
                }
            ],
            "item_lines": [],
        }
        create_bill(payload, user)
        created += 1

    frozen_register_rows = finalize_import_balance_policy(watermark=watermark, freeze=freeze_balances)
    return {
        "entity": ENTITY,
        "created": created,
        "skipped": skipped,
        "errors": errors,
        "error_rows": preview_slice(error_rows, 100),
        "frozen_register_rows": frozen_register_rows,
        "coa_balances_unchanged": freeze_balances,
    }


def template_csv() -> str:
    return """Bill Date,Due Date,Bill No,Vendor,Account,Amount,Memo,Currency
2026-01-05,2026-02-05,INV-100,Acme Supplies,Office/general administrative,500.00,January supplies,EGP
"""
