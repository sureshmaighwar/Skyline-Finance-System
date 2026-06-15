"""Expense bulk import from QuickBooks-style CSV exports."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from core.expense_services import create_expense
from core.import_services.base import (
    apply_import_balance_policy,
    build_suggested_mapping,
    finalize_import_balance_policy,
    parse_decimal,
    preview_slice,
    row_value,
    summarize_preview_rows,
)
from core.models import BankAccount, Currency, Expense, Room

ENTITY = "expenses"

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "payment_date": ("payment date", "txn date", "date"),
    "payment_account": ("payment account", "bank account", "account"),
    "payee": ("payee", "vendor", "name"),
    "category_account": ("category", "expense account", "split account", "account detail"),
    "amount": ("amount", "total"),
    "memo": ("memo", "memo/description", "description"),
    "currency": ("currency",),
    "ref_no": ("num", "ref no", "reference", "no"),
}

SYSTEM_FIELDS = [
    {"key": "payment_date", "label": "Payment date", "required": True},
    {"key": "payment_account", "label": "Payment account", "required": True},
    {"key": "payee", "label": "Payee", "required": False},
    {"key": "category_account", "label": "Category account", "required": True},
    {"key": "amount", "label": "Amount", "required": True},
    {"key": "memo", "label": "Memo", "required": False},
    {"key": "currency", "label": "Currency", "required": False},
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


def _resolve_account(label: str) -> BankAccount | None:
    text = (label or "").strip()
    if not text:
        return None
    return BankAccount.objects.filter(code__iexact=text).first() or BankAccount.objects.filter(name__iexact=text).first()


def _resolve_room(label: str) -> Room | None:
    text = (label or "").strip()
    if not text:
        return None
    return Room.objects.filter(room_number__iexact=text).first() or Room.objects.filter(room_name__iexact=text).first()


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    preview: list[dict[str, Any]] = []
    for idx, row in enumerate(rows, start=1):
        payment_date = _parse_date(row_value(row, mapping, "payment_date"))
        payment_account = _resolve_account(row_value(row, mapping, "payment_account"))
        category_account = _resolve_account(row_value(row, mapping, "category_account"))
        amount = parse_decimal(row_value(row, mapping, "amount"))
        errors: list[str] = []
        if not payment_date:
            errors.append("Invalid payment date.")
        if not payment_account:
            errors.append("Payment account not found.")
        if not category_account:
            errors.append("Category account not found.")
        if amount is None or amount <= 0:
            errors.append("Amount must be greater than zero.")
        preview.append(
            {
                "row": idx,
                "action": "error" if errors else "create",
                "payment_date": payment_date.isoformat() if payment_date else row_value(row, mapping, "payment_date"),
                "payment_account": payment_account.code if payment_account else row_value(row, mapping, "payment_account"),
                "category_account": category_account.code if category_account else row_value(row, mapping, "category_account"),
                "amount": str(amount) if amount is not None else "",
                "memo": row_value(row, mapping, "memo"),
                "payee": row_value(row, mapping, "payee"),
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
    default_currency = Currency.objects.filter(code__iexact="EGP", is_active=True).first()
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
        payment_account = _resolve_account(str(row.get("payment_account") or ""))
        category_account = _resolve_account(str(row.get("category_account") or ""))
        payment_date = _parse_date(str(row.get("payment_date") or ""))
        amount = parse_decimal(str(row.get("amount") or ""))
        if not payment_account or not category_account or not payment_date or not amount:
            errors += 1
            error_rows.append(row)
            continue
        room = _resolve_room(str(row.get("payee") or ""))
        payload = {
            "payment_account_id": payment_account.id,
            "payment_date": payment_date,
            "currency_id": payment_account.currency_id or (default_currency.id if default_currency else None),
            "memo": row.get("memo") or "",
            "payee_room_id": room.id if room else None,
            "lines": [
                {
                    "category_id": None,
                    "chart_account_id": category_account.id,
                    "description": row.get("payee") or "",
                    "amount": amount,
                    "tax_rate_id": None,
                }
            ],
        }
        create_expense(payload, user)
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
    return """Date,Payment Account,Payee,Category,Amount,Memo,Currency
2026-01-10,11201,Office Depot,Office/general administrative,250.00,Supplies,EGP
"""
