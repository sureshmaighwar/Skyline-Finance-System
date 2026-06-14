"""Suppliers import from QuickBooks vendor exports."""

from __future__ import annotations

from typing import Any

from django.db import transaction

from core.import_services.base import (
    build_suggested_mapping,
    parse_bool_yes,
    parse_decimal,
    preview_slice,
    resolve_import_currency_code,
    row_value,
    summarize_preview_rows,
)
from core.models import Currency, Supplier

ENTITY = "suppliers"

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "display_name": ("vendor", "display name", "supplier"),
    "company_name": ("company", "company name"),
    "first_name": ("first name",),
    "last_name": ("last name",),
    "email": ("email", "e-mail", "email address", "main email", "primary email"),
    "phone": ("phone", "telephone", "phone number", "main phone", "work phone"),
    "mobile": ("mobile", "cell", "mobile phone", "alt phone", "alternate phone"),
    "fax": ("fax", "fax number"),
    "website": ("website", "web site", "web address"),
    "currency": ("currency",),
    "street_address_1": (
        "billing address street",
        "billing address line 1",
        "street address",
        "bill from 1",
        "address",
        "street",
    ),
    "street_address_2": ("billing address line 2", "bill from 2"),
    "city": ("billing address city", "city"),
    "province": ("billing address state", "state", "province"),
    "postal_code": ("billing address zip", "zip", "postal code"),
    "country": ("billing address country", "country"),
    "open_balance": ("open balance", "balance"),
    "business_id_no": ("tax id", "tax id no", "business id", "business id no"),
    "account_no": ("account no", "account number"),
    "is_active": ("active", "inactive", "active status"),
}

SYSTEM_FIELDS = [
    {"key": "display_name", "label": "Display name", "required": True},
    {"key": "company_name", "label": "Company", "required": False},
    {"key": "first_name", "label": "First name", "required": False},
    {"key": "last_name", "label": "Last name", "required": False},
    {"key": "email", "label": "Email", "required": False},
    {"key": "phone", "label": "Phone", "required": False},
    {"key": "mobile", "label": "Mobile", "required": False},
    {"key": "currency", "label": "Currency", "required": False},
    {"key": "open_balance", "label": "Open balance (reference)", "required": False},
]

_PREVIEW_TEXT_FIELDS = (
    "company_name",
    "first_name",
    "last_name",
    "email",
    "phone",
    "mobile",
    "fax",
    "website",
    "street_address_1",
    "street_address_2",
    "city",
    "province",
    "postal_code",
    "country",
    "business_id_no",
    "account_no",
)

_COMMIT_TEXT_FIELDS = _PREVIEW_TEXT_FIELDS


def suggested_mapping(headers: list[str]) -> dict[str, str | None]:
    return build_suggested_mapping(headers, FIELD_ALIASES)


def _default_currency_id() -> int:
    cur = Currency.objects.filter(code__iexact="EGP", is_active=True).first()
    if not cur:
        cur = Currency.objects.filter(is_active=True).order_by("code").first()
    if not cur:
        raise ValueError("No active currency found.")
    return cur.id


def _resolve_currency(raw: str) -> tuple[int | None, list[str]]:
    raw_in = (raw or "EGP").strip()
    code = resolve_import_currency_code(raw_in)
    cur = Currency.objects.filter(code__iexact=code, is_active=True).first()
    if not cur and raw_in:
        cur = Currency.objects.filter(name__iexact=raw_in, is_active=True).first()
    if not cur:
        return None, [f"Unknown currency '{raw_in or code}'."]
    return cur.id, []


def _is_supplier_footer_row(row: dict[str, str], mapping: dict[str, str | None]) -> bool:
    display_name = row_value(row, mapping, "display_name")
    if display_name:
        return False
    first_header = next(iter(row.keys()), "")
    first_val = (row.get(first_header) or "").strip().upper()
    return first_val in {"TOTAL", "STARTING BALANCE", "ENDING BALANCE"}


def _extract_row_fields(row: dict[str, str], mapping: dict[str, str | None]) -> dict[str, str]:
    return {field: row_value(row, mapping, field) for field in _PREVIEW_TEXT_FIELDS}


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    update_existing = options.get("update_existing", True) is not False
    preview: list[dict[str, Any]] = []

    for idx, row in enumerate(rows, start=1):
        if _is_supplier_footer_row(row, mapping):
            continue
        display_name = row_value(row, mapping, "display_name")
        if not display_name:
            continue
        inactive = parse_bool_yes(row_value(row, mapping, "is_active")) is False and row_value(row, mapping, "is_active")
        currency_id, currency_errors = _resolve_currency(row_value(row, mapping, "currency"))
        existing = Supplier.objects.filter(display_name__iexact=display_name).first()
        action = "update" if existing and update_existing else ("skip" if existing else "create")
        ref_balance = parse_decimal(row_value(row, mapping, "open_balance"))
        errors = list(currency_errors)
        fields = _extract_row_fields(row, mapping)
        preview.append(
            {
                "row": idx,
                "action": "error" if errors else action,
                "display_name": display_name,
                **fields,
                "currency_id": currency_id,
                "reference_balance": str(ref_balance) if ref_balance is not None else "",
                "is_active": not inactive,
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
    update_existing = options.get("update_existing", True) is not False
    default_currency_id = _default_currency_id()
    created = updated = skipped = errors = 0
    error_rows: list[dict[str, Any]] = []

    for row in parsed_rows:
        if row.get("action") == "skip":
            skipped += 1
            continue
        if row.get("errors"):
            errors += 1
            error_rows.append(row)
            continue
        display_name = row["display_name"]
        existing = Supplier.objects.filter(display_name__iexact=display_name).first()
        if existing and not update_existing:
            skipped += 1
            continue

        payload: dict[str, Any] = {
            "display_name": display_name[:255],
            "currency_id": row.get("currency_id") or default_currency_id,
            "is_active": row.get("is_active", True),
            "updated_by": user,
        }
        for field in _COMMIT_TEXT_FIELDS:
            val = row.get(field) or ""
            max_len = 255 if field in {"company_name", "street_address_1", "street_address_2"} else 100
            if field in {"email"}:
                max_len = 254
            elif field in {"phone", "mobile", "fax"}:
                max_len = 50
            elif field in {"postal_code"}:
                max_len = 20
            payload[field] = str(val)[:max_len]

        if existing:
            for key, val in payload.items():
                setattr(existing, key, val)
            existing.save()
            updated += 1
        else:
            Supplier.objects.create(created_by=user, **payload)
            created += 1

    return {
        "entity": ENTITY,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "error_rows": preview_slice(error_rows, 100),
    }


def template_csv() -> str:
    return """Vendor,Company,First Name,Last Name,Email,Phone,Currency,Open Balance
Acme Supplies,Acme LLC,John,Smith,john@acme.com,+201001112233,EGP,0.00
"""
