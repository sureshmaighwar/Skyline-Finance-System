"""Import QuickBooks Transaction List by Supplier / Purchases by Supplier reports."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from core.accounting_docs_services import (
    create_bill,
    create_vendor_credit_bill,
    import_bill_payment_from_qb,
)
from core.expense_services import create_expense
from core.import_services.account_resolve import resolve_bank_account, resolve_split_account
from core.import_services.gl_transaction_router import is_bank_cash_account
from core.import_services.import_dedup import is_cross_import_duplicate
from core.import_services.base import (
    MAX_IMPORT_ROWS,
    apply_import_balance_policy,
    build_suggested_mapping,
    finalize_import_balance_policy,
    normalize_header,
    parse_decimal,
    preview_slice,
    row_value,
    summarize_preview_rows,
)
from core.models import Bill, BillPayment, Currency, Expense, Supplier

ENTITY = "supplier_transactions"
_QB_MEMO_PREFIX = "QuickBooks import:"

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "section_supplier": ("__section_supplier__",),
    "txn_date": ("date", "transaction date"),
    "transaction_type": ("transaction type", "txn type"),
    "number": ("number", "num", "no"),
    "memo": ("memo", "memo/description", "description"),
    "account": ("account full name", "account", "split"),
    "amount": ("amount",),
    "due_date": ("due date",),
}

SYSTEM_FIELDS = [
    {"key": "section_supplier", "label": "Supplier (section)", "required": True},
    {"key": "txn_date", "label": "Date", "required": True},
    {"key": "transaction_type", "label": "Transaction type", "required": True},
    {"key": "number", "label": "Number", "required": False},
    {"key": "account", "label": "Account", "required": False},
    {"key": "amount", "label": "Amount", "required": True},
    {"key": "memo", "label": "Memo", "required": False},
]

_SKIP_TX_TYPES = frozenset({"exchange", "other"})


def suggested_mapping(headers: list[str]) -> dict[str, str | None]:
    mapping = build_suggested_mapping(headers, FIELD_ALIASES)
    if "__section_supplier__" in headers:
        mapping["section_supplier"] = "__section_supplier__"
    return mapping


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


def _looks_like_date(value: str) -> bool:
    return _parse_date(value) is not None


def _is_footer_row(first_col: str, row_text: str) -> bool:
    first = (first_col or "").strip().lower()
    text = row_text.lower()
    if first in {"total", "grand total"}:
        return True
    if first.startswith("total for"):
        return True
    if "gmtz" in text and "basis" in text:
        return True
    return False


def load_supplier_report_rows(file_bytes: bytes) -> tuple[list[str], list[dict[str, str]]]:
    """Parse QB section-per-supplier CSV reports into row dicts."""
    text = file_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    raw_rows = [[(cell or "").strip() for cell in row] for row in reader if any((cell or "").strip() for cell in row)]

    header_idx = None
    header_row: list[str] = []
    for idx, row in enumerate(raw_rows[:30]):
        norms = {normalize_header(cell) for cell in row if cell}
        if "transaction_type" in norms and "date" in norms and "amount" in norms:
            header_idx = idx
            header_row = row
            break
    if header_idx is None:
        raise ValueError("Could not locate supplier transaction report header row.")

    headers = ["__section_supplier__", *header_row]
    expanded: list[dict[str, str]] = []
    current_supplier = ""

    for row in raw_rows[header_idx + 1 :]:
        if len(row) < len(header_row):
            row = row + [""] * (len(header_row) - len(row))
        first = (row[0] or "").strip()
        row_text = " | ".join(row)
        if _is_footer_row(first, row_text):
            continue

        date_val = (row[1] if len(row) > 1 else "").strip()
        tx_type = (row[2] if len(row) > 2 else "").strip()

        if first and not _looks_like_date(date_val) and not tx_type and not _looks_like_date(first):
            current_supplier = first
            continue

        if not date_val or not tx_type:
            continue

        record: dict[str, str] = {"__section_supplier__": current_supplier}
        for i, header in enumerate(header_row):
            key = header or f"col_{i}"
            record[key] = row[i] if i < len(row) else ""
        expanded.append(record)

    if not expanded:
        raise ValueError("No supplier transaction rows found in report.")
    if len(expanded) > MAX_IMPORT_ROWS:
        raise ValueError(f"Import exceeds {MAX_IMPORT_ROWS} row limit.")
    return headers, expanded


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip())[:40].strip("-")
    return slug or "SUP"


def _normalize_tx_type(raw: str) -> str:
    value = (raw or "").strip().lower()
    if value == "bill":
        return "bill"
    if "bill payment" in value:
        return "bill_payment"
    if "supplier credit" in value:
        return "supplier_credit"
    if value == "expense":
        return "expense"
    if value == "deposit":
        return "deposit"
    if "exchange" in value:
        return "exchange"
    return "other"


def _currency_code_from_account_label(label: str) -> str:
    upper = (label or "").upper()
    if " - USD" in upper or upper.endswith(" USD"):
        return "USD"
    if " - EUR" in upper or "EURO" in upper:
        return "EUR"
    if " - SAR" in upper:
        return "SAR"
    if " - AED" in upper:
        return "AED"
    return "EGP"


def _resolve_currency_id(code: str, supplier: Supplier | None) -> tuple[int | None, list[str]]:
    cur = Currency.objects.filter(code__iexact=code, is_active=True).first()
    if cur:
        return cur.id, []
    if supplier and supplier.currency_id:
        return supplier.currency_id, [f"Currency '{code}' not found; using supplier currency."]
    default = Currency.objects.filter(code__iexact="EGP", is_active=True).first()
    if default:
        return default.id, [f"Currency '{code}' not found; using EGP."]
    return None, [f"Currency '{code}' not found."]


def _resolve_supplier(name: str) -> Supplier | None:
    text = (name or "").strip()
    if not text:
        return None
    return Supplier.objects.filter(display_name__iexact=text).first()


def _resolve_payment_account(label: str):
    text = (label or "").strip()
    if not text:
        return None
    return resolve_bank_account(text)


def _default_expense_account():
    account, _ = resolve_split_account("Opening balance equity")
    if account:
        return account
    from core.models import BankAccount

    return BankAccount.objects.filter(is_active=True).order_by("code").first()


def _default_bill_account():
    account, _ = resolve_split_account("Opening balance equity")
    return account


def _idempotency_key(
    supplier_name: str,
    tx_type: str,
    number: str,
    txn_date: date,
    amount: Decimal,
) -> str:
    type_code = {
        "bill": "BILL",
        "bill_payment": "PAY",
        "supplier_credit": "CR",
        "expense": "EXP",
        "deposit": "DEP",
    }.get(tx_type, "TX")
    num = re.sub(r"[^a-zA-Z0-9]+", "", number or "") or "NONE"
    raw = f"{_slug(supplier_name)}-{type_code}-{num}-{txn_date.isoformat()}-{amount}"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    return f"QB-{_slug(supplier_name)[:12]}-{type_code}-{num[:8]}-{txn_date.strftime('%Y%m%d')}-{digest}"


def _already_imported(key: str, tx_type: str) -> bool:
    short_key = key[:50]
    if Bill.objects.filter(bill_no=short_key).exists():
        return True
    if BillPayment.objects.filter(memo__icontains=key).exists():
        return True
    if Expense.objects.filter(memo__startswith=f"[QB:{key}]").exists():
        return True
    return False


def _parse_row(row: dict[str, str], mapping: dict[str, str | None]) -> dict[str, Any]:
    supplier_name = row_value(row, mapping, "section_supplier") or row.get("__section_supplier__", "")
    txn_date = _parse_date(row_value(row, mapping, "txn_date"))
    tx_raw = row_value(row, mapping, "transaction_type")
    tx_type = _normalize_tx_type(tx_raw)
    amount = parse_decimal(row_value(row, mapping, "amount"))
    number = row_value(row, mapping, "number")
    memo = row_value(row, mapping, "memo")
    account_label = row_value(row, mapping, "account")
    due_date = _parse_date(row_value(row, mapping, "due_date"))

    errors: list[str] = []
    warnings: list[str] = []
    if not supplier_name:
        errors.append("Missing supplier section name.")
    if not txn_date:
        errors.append("Invalid or missing date.")
    if tx_type in _SKIP_TX_TYPES:
        return {
            "action": "skip",
            "supplier_name": supplier_name,
            "transaction_type": tx_raw,
            "txn_date": row_value(row, mapping, "txn_date"),
            "amount": str(amount) if amount is not None else "",
            "errors": [],
            "warnings": ["Skipped unsupported transaction type."],
        }
    if amount is None or amount == 0:
        return {
            "action": "skip",
            "supplier_name": supplier_name,
            "transaction_type": tx_raw,
            "txn_date": txn_date.isoformat() if txn_date else "",
            "amount": "",
            "errors": [],
            "warnings": ["Skipped zero/blank amount row."],
        }

    supplier = _resolve_supplier(supplier_name)
    if not supplier:
        errors.append(f"Supplier '{supplier_name}' not found. Import suppliers master first.")

    currency_code = _currency_code_from_account_label(account_label)
    currency_id, currency_warnings = _resolve_currency_id(currency_code, supplier)
    warnings.extend(currency_warnings)
    if not currency_id:
        errors.append("Could not resolve currency.")

    payment_account = _resolve_payment_account(account_label)
    if tx_type in {"bill_payment", "expense"} and not payment_account:
        errors.append(f"Payment account not found: {account_label or '(blank)'}")
    elif payment_account and tx_type in {"bill_payment", "expense"}:
        if not is_bank_cash_account(payment_account):
            errors.append(
                f"Payment account must be bank/cash, not {payment_account.account_type}: {account_label}"
            )
        pay_currency = payment_account.currency.code if payment_account.currency_id else ""
        if pay_currency and pay_currency.upper() != currency_code.upper():
            errors.append(
                f"Payment account currency {pay_currency} does not match row currency {currency_code} "
                f"({account_label})"
            )

    key = _idempotency_key(supplier_name, tx_type, number, txn_date, amount) if txn_date and amount is not None else ""
    action = "error" if errors else ("skip" if key and _already_imported(key, tx_type) else "create")
    if key and action == "create" and is_cross_import_duplicate(supplier_key=key):
        action = "skip"
        warnings.append("Already imported (cross-source idempotency).")

    return {
        "action": action,
        "supplier_name": supplier_name,
        "supplier_id": supplier.id if supplier else None,
        "transaction_type": tx_raw,
        "tx_type": tx_type,
        "txn_date": txn_date.isoformat() if txn_date else "",
        "due_date": due_date.isoformat() if due_date else "",
        "number": number,
        "memo": memo,
        "account_label": account_label,
        "amount": str(amount),
        "currency_id": currency_id,
        "payment_account_id": payment_account.id if payment_account else None,
        "payment_account_code": payment_account.code if payment_account else "",
        "idempotency_key": key,
        "errors": errors,
        "warnings": warnings,
    }


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    create_linked = options.get("create_linked_documents", False) is not False
    preview: list[dict[str, Any]] = []
    for row in rows:
        parsed = _parse_row(row, mapping)
        tx_type = parsed.get("tx_type") or _normalize_tx_type(str(parsed.get("transaction_type") or ""))
        if not create_linked and tx_type in {"bill_payment", "expense"}:
            parsed["action"] = "skip"
            parsed["warnings"] = [
                *parsed.get("warnings", []),
                "Skipped (Create linked documents unchecked — AP bills/credits only).",
            ]
        preview.append(parsed)
    missing_suppliers = sorted({p["supplier_name"] for p in preview if p.get("errors") and "not found" in " ".join(p["errors"])})
    return {
        "entity": ENTITY,
        "system_fields": SYSTEM_FIELDS,
        "suggested_mapping": suggested_mapping(headers),
        "column_mapping": mapping or suggested_mapping(headers),
        "rows": preview_slice(preview),
        "total_rows": len(preview),
        "summary": summarize_preview_rows(preview),
        "parsed_rows": preview,
        "missing_suppliers": missing_suppliers[:50],
    }


def _commit_bill_row(row: dict[str, Any], user) -> bool:
    supplier = Supplier.objects.get(pk=row["supplier_id"])
    amount = parse_decimal(str(row.get("amount") or "0")) or Decimal("0")
    txn_date = _parse_date(str(row.get("txn_date") or ""))
    if not txn_date:
        return False
    key = str(row.get("idempotency_key") or "")[:50]
    if Bill.objects.filter(bill_no=key).exists():
        return False
    chart = _default_bill_account()
    memo = f"{_QB_MEMO_PREFIX} {row.get('memo') or row.get('transaction_type') or 'Bill'}"
    due = _parse_date(str(row.get("due_date") or "")) or txn_date
    if amount < 0:
        create_vendor_credit_bill(
            supplier=supplier,
            bill_date=txn_date,
            amount=amount,
            currency_id=row["currency_id"],
            bill_no=key,
            memo=memo,
            chart_account_id=chart.id if chart else None,
            user=user,
            due_date=due,
        )
        return True
    create_bill(
        {
            "supplier_id": supplier.id,
            "currency_id": row["currency_id"],
            "bill_date": txn_date,
            "due_date": due,
            "bill_no": key,
            "memo": memo,
            "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
            "category_lines": [
                {
                    "chart_account_id": chart.id if chart else None,
                    "description": row.get("memo") or "Bill",
                    "amount": amount,
                    "tax_rate_id": None,
                }
            ],
            "item_lines": [],
        },
        user,
    )
    return True


def _commit_expense_row(row: dict[str, Any], user) -> bool:
    key = str(row.get("idempotency_key") or "")
    if Expense.objects.filter(memo__startswith=f"[QB:{key}]").exists():
        return False
    amount = abs(parse_decimal(str(row.get("amount") or "0")) or Decimal("0"))
    txn_date = _parse_date(str(row.get("txn_date") or ""))
    if not txn_date or amount <= 0:
        return False
    chart = _default_expense_account()
    supplier_name = row.get("supplier_name") or ""
    base_memo = row.get("memo") or "Expense"
    memo = f"[QB:{key}] [Supplier: {supplier_name}] {base_memo}"
    create_expense(
        {
            "payment_account_id": row["payment_account_id"],
            "payment_date": txn_date,
            "currency_id": row["currency_id"],
            "memo": memo[:5000],
            "lines": [
                {
                    "chart_account_id": chart.id if chart else None,
                    "description": base_memo[:500],
                    "amount": amount,
                    "tax_rate_id": None,
                }
            ],
        },
        user,
    )
    return True


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    create_linked = options.get("create_linked_documents", False) is not False
    watermark, freeze_balances = apply_import_balance_policy(options)
    created = skipped = errors = 0
    bills = payments = expenses = credits = 0
    error_rows: list[dict[str, Any]] = []

    ordered = sorted(
        [row for row in parsed_rows if row.get("action") != "skip"],
        key=lambda r: (r.get("supplier_name") or "", r.get("txn_date") or "", r.get("number") or ""),
    )

    for row in ordered:
        if row.get("action") == "skip":
            skipped += 1
            continue
        if row.get("errors"):
            errors += 1
            error_rows.append(row)
            continue

        tx_type = row.get("tx_type") or _normalize_tx_type(str(row.get("transaction_type") or ""))
        supplier = Supplier.objects.filter(pk=row.get("supplier_id")).first()
        if not supplier:
            errors += 1
            error_rows.append(row)
            continue

        try:
            if tx_type == "bill":
                if _commit_bill_row(row, user):
                    bills += 1
                    created += 1
                else:
                    skipped += 1
            elif tx_type == "supplier_credit":
                amount = parse_decimal(str(row.get("amount") or "0")) or Decimal("0")
                credit_row = {**row, "amount": str(-abs(amount))}
                if _commit_bill_row(credit_row, user):
                    credits += 1
                    created += 1
                else:
                    skipped += 1
            elif tx_type == "deposit":
                amount = parse_decimal(str(row.get("amount") or "0")) or Decimal("0")
                credit_row = {**row, "amount": str(-abs(amount))}
                if _commit_bill_row(credit_row, user):
                    credits += 1
                    created += 1
                else:
                    skipped += 1
            elif tx_type == "bill_payment":
                if not create_linked:
                    skipped += 1
                    continue
                txn_date = _parse_date(str(row.get("txn_date") or ""))
                signed = parse_decimal(str(row.get("amount") or "0")) or Decimal("0")
                if not txn_date or not row.get("payment_account_id"):
                    errors += 1
                    error_rows.append(row)
                    continue
                key = str(row.get("idempotency_key") or "")
                if _already_imported(key, tx_type):
                    skipped += 1
                    continue
                import_bill_payment_from_qb(
                    supplier=supplier,
                    payment_date=txn_date,
                    signed_amount=signed,
                    payment_account_id=row["payment_account_id"],
                    currency_id=row["currency_id"],
                    bill_no=str(row.get("number") or ""),
                    memo=str(row.get("memo") or ""),
                    idempotency_key=key,
                    user=user,
                )
                payments += 1
                created += 1
            elif tx_type == "expense":
                if not create_linked:
                    skipped += 1
                    continue
                if _commit_expense_row(row, user):
                    expenses += 1
                    created += 1
                else:
                    skipped += 1
            else:
                skipped += 1
        except Exception as exc:
            row = {**row, "errors": [str(exc)]}
            errors += 1
            error_rows.append(row)

    frozen_register_rows = finalize_import_balance_policy(watermark=watermark, freeze=freeze_balances)

    return {
        "entity": ENTITY,
        "created": created,
        "updated": 0,
        "skipped": skipped,
        "errors": errors,
        "bills": bills,
        "bill_payments": payments,
        "expenses": expenses,
        "vendor_credits": credits,
        "error_rows": preview_slice(error_rows, 100),
        "frozen_register_rows": frozen_register_rows,
        "coa_balances_unchanged": freeze_balances,
    }


def template_csv() -> str:
    return """SkyLine Tours,,,,,,,
Transaction List by Supplier,,,,,,,
All Dates,,,,,,,

,Date,Transaction type,Number,Posting (Y/N),Memo,Account full name,Amount
Sample Vendor,,,,,,,
,01/15/2026,Bill,,Yes,Sample bill,21100 Accounts Payable (A/P),1000.00
,01/20/2026,Bill Payment (Cheque),1,Yes,Sample payment,11101 Cash on hand EGP,-1000.00
"""
