"""Suppliers import from QuickBooks vendor exports."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction

from core.accounting_docs_services import build_supplier_mailing_address
from core.import_services.account_resolve import resolve_split_account
from core.import_services.base import (
    build_suggested_mapping,
    parse_bool_yes,
    parse_decimal,
    preview_slice,
    resolve_import_currency_code,
    row_value,
    summarize_preview_rows,
)
from core.models import Bill, BillCategoryLine, Currency, Supplier

ENTITY = "suppliers"
OPENING_BILL_NO = "QB-OPEN-BAL"
OPENING_BILL_MEMO = "QuickBooks vendor open balance import"
_TWO = Decimal("0.01")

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
    {"key": "open_balance", "label": "Open balance", "required": False},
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


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_TWO, rounding=ROUND_HALF_UP)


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


def _resolve_opening_equity_account():
    account, _ = resolve_split_account("Opening balance equity")
    if account:
        return account
    from core.models import BankAccount

    return BankAccount.objects.filter(name__icontains="opening balance equity").first()


def _upsert_opening_balance_bill(
    supplier: Supplier,
    balance: Decimal | None,
    user,
    *,
    import_balances: bool,
) -> None:
    """Create or update idempotent opening AP bill from QuickBooks vendor open balance."""
    if not import_balances or balance is None:
        return

    bal = _quantize(balance)
    existing_bill = Bill.objects.filter(supplier_id=supplier.id, bill_no=OPENING_BILL_NO).first()

    if bal == 0:
        if existing_bill:
            existing_bill.subtotal = Decimal("0")
            existing_bill.tax_total = Decimal("0")
            existing_bill.total = Decimal("0")
            existing_bill.balance_due = Decimal("0")
            existing_bill.status = Bill.STATUS_PAID
            existing_bill.save(update_fields=["subtotal", "tax_total", "total", "balance_due", "status"])
            existing_bill.category_lines.all().delete()
        return

    equity = _resolve_opening_equity_account()
    line_amount = _quantize(abs(bal))
    signed_line = -line_amount if bal < 0 else line_amount

    if existing_bill:
        bill = existing_bill
        bill.currency_id = supplier.currency_id
        bill.memo = OPENING_BILL_MEMO
        bill.subtotal = signed_line
        bill.tax_total = Decimal("0")
        bill.total = bal
        bill.balance_due = bal
        bill.status = Bill.STATUS_OPEN
        bill.save()
        bill.category_lines.all().delete()
    else:
        bill = Bill.objects.create(
            supplier=supplier,
            bill_no=OPENING_BILL_NO,
            bill_date=date.today(),
            currency_id=supplier.currency_id,
            mailing_address=build_supplier_mailing_address(supplier),
            memo=OPENING_BILL_MEMO,
            status=Bill.STATUS_OPEN,
            subtotal=signed_line,
            tax_total=Decimal("0"),
            total=bal,
            balance_due=bal,
            created_by=user,
        )

    BillCategoryLine.objects.create(
        bill=bill,
        chart_account=equity,
        description="Opening balance",
        amount=signed_line,
        sort_order=0,
    )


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
    import_balances = options.get("import_balances", True) is not False
    equity_missing = import_balances and _resolve_opening_equity_account() is None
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
        warnings: list[str] = []
        if options.get("import_opening_bills") and import_balances and ref_balance is not None and ref_balance != 0 and equity_missing:
            warnings.append("Opening balance equity account not found; import opening bill without split.")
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
                "warnings": warnings,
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
    import_balances = options.get("import_balances", True) is not False
    default_currency_id = _default_currency_id()
    created = updated = skipped = errors = opening_bills = 0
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
            supplier_obj = existing
            updated += 1
        else:
            supplier_obj = Supplier.objects.create(created_by=user, **payload)
            created += 1

        ref_balance = parse_decimal(str(row.get("reference_balance") or ""))
        balance_sync_only = options.get("balance_sync_only", False) is True
        import_opening_bills = options.get("import_opening_bills", False) is True
        # Master import: reference balance only unless explicitly importing opening AP bills.
        if ref_balance is not None and (import_balances or balance_sync_only):
            supplier_obj.reported_open_balance = _quantize(ref_balance)
            if hasattr(supplier_obj, "save"):
                supplier_obj.save(update_fields=["reported_open_balance", "updated_at"])

        if import_balances and import_opening_bills and not balance_sync_only and ref_balance is not None:
            _upsert_opening_balance_bill(supplier_obj, ref_balance, user, import_balances=True)
            opening_bills += 1

    return {
        "entity": ENTITY,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "opening_bills": opening_bills,
        "error_rows": preview_slice(error_rows, 100),
    }


def template_csv() -> str:
    return """Vendor,Company,First Name,Last Name,Email,Phone,Currency,Open Balance
Acme Supplies,Acme LLC,John,Smith,john@acme.com,+201001112233,EGP,0.00
"""
