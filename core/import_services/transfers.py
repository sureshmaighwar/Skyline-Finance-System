"""Bank transfer bulk import from QuickBooks-style CSV exports."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from django.db import transaction

from core.accounting_docs_services import create_transfer
from core.import_services.base import (
    apply_import_balance_policy,
    build_suggested_mapping,
    finalize_import_balance_policy,
    parse_decimal,
    preview_slice,
    row_value,
    summarize_preview_rows,
)
from core.models import BankAccount, Currency

ENTITY = "transfers"

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "transfer_date": ("transfer date", "txn date", "date"),
    "from_account": ("transfer from", "from account", "from"),
    "to_account": ("transfer to", "to account", "to"),
    "amount": ("amount",),
    "memo": ("memo", "memo/description", "description"),
    "currency": ("currency",),
}

SYSTEM_FIELDS = [
    {"key": "transfer_date", "label": "Transfer date", "required": True},
    {"key": "from_account", "label": "From account", "required": True},
    {"key": "to_account", "label": "To account", "required": True},
    {"key": "amount", "label": "Amount", "required": True},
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
        transfer_date = _parse_date(row_value(row, mapping, "transfer_date"))
        from_account = _resolve_account(row_value(row, mapping, "from_account"))
        to_account = _resolve_account(row_value(row, mapping, "to_account"))
        amount = parse_decimal(row_value(row, mapping, "amount"))
        errors: list[str] = []
        if not transfer_date:
            errors.append("Invalid transfer date.")
        if not from_account:
            errors.append("From account not found.")
        if not to_account:
            errors.append("To account not found.")
        if from_account and to_account and from_account.id == to_account.id:
            errors.append("From and to accounts must differ.")
        if amount is None or amount <= 0:
            errors.append("Amount must be greater than zero.")
        preview.append(
            {
                "row": idx,
                "action": "error" if errors else "create",
                "transfer_date": transfer_date.isoformat() if transfer_date else row_value(row, mapping, "transfer_date"),
                "from_account": from_account.code if from_account else row_value(row, mapping, "from_account"),
                "to_account": to_account.code if to_account else row_value(row, mapping, "to_account"),
                "amount": str(amount) if amount is not None else "",
                "memo": row_value(row, mapping, "memo"),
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
        from_account = _resolve_account(str(row.get("from_account") or ""))
        to_account = _resolve_account(str(row.get("to_account") or ""))
        transfer_date = _parse_date(str(row.get("transfer_date") or ""))
        amount = parse_decimal(str(row.get("amount") or ""))
        if not from_account or not to_account or not transfer_date or not amount:
            errors += 1
            error_rows.append(row)
            continue
        currency_id = from_account.currency_id or (default_currency.id if default_currency else None)
        payload = {
            "from_account_id": from_account.id,
            "to_account_id": to_account.id,
            "transfer_date": transfer_date,
            "amount": amount,
            "currency_id": currency_id,
            "memo": row.get("memo") or "",
        }
        create_transfer(payload, user)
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
    return """Date,From Account,To Account,Amount,Memo,Currency
2026-01-12,11201,11202,1500.00,Move to savings,EGP
"""
