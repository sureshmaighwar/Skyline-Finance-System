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
    apply_deferred_bill_payment_from_qb,
    apply_vendor_credits_fifo,
    create_bill,
    create_vendor_credit_bill,
    import_bill_payment_from_qb,
    resolve_bill_due_date,
)
from core.expense_services import create_expense
from core.import_services.account_resolve import resolve_bank_account, resolve_split_account
from core.import_services.gl_transaction_router import is_bank_cash_account, resolve_supplier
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

_PASS1_TX_TYPES = frozenset({"bill", "supplier_credit", "deposit", "expense"})
_PASS2_TX_TYPES = frozenset({"bill_payment"})


def normalize_amount_for_tx_type(tx_type: str, raw: Decimal | None) -> Decimal | None:
    """Normalize QuickBooks Transaction List amounts by document type."""
    if raw is None:
        return None
    value = Decimal(str(raw))
    if value == 0:
        return Decimal("0")
    if tx_type == "bill":
        return abs(value)
    if tx_type == "bill_payment":
        return abs(value)
    if tx_type in {"supplier_credit", "deposit"}:
        return -abs(value)
    return value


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
    source_row = 0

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

        source_row += 1
        record: dict[str, str] = {
            "__section_supplier__": current_supplier,
            "__source_row__": str(source_row),
        }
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
    return resolve_supplier(name, "")


def _foreign_supplier_row_amounts(
    supplier: Supplier,
    *,
    txn_date: date,
    amount: Decimal,
    tx_type: str,
    currency_id: int | None,
) -> tuple[Decimal, int | None, Decimal | None]:
    """Use FX workbook lookup when a foreign supplier row was stored with EGP ledger scale."""
    from core.supplier_foreign_document_services import (
        is_foreign_currency_supplier,
        resolve_document_amounts_for_supplier,
    )

    if not getattr(supplier, "currency_id", None) or not is_foreign_currency_supplier(supplier):
        return amount, currency_id, None
    egp = Currency.objects.filter(code__iexact="EGP", is_active=True).first()
    if egp and currency_id == egp.id:
        doc_amount, doc_currency_id, doc_rate = resolve_document_amounts_for_supplier(
            supplier,
            ledger_amount=amount,
            entry_date=txn_date,
            tx_type=tx_type,
        )
        if doc_currency_id:
            return doc_amount, doc_currency_id, doc_rate
    return amount, currency_id, None


def _resolve_payment_account(label: str):
    text = (label or "").strip()
    if not text:
        return None
    return resolve_bank_account(text)


def _resolve_row_currency_code(
    supplier: Supplier | None,
    tx_type: str,
    account_label: str,
    payment_account,
) -> str:
    """Resolve document currency: AP/supplier for bills; bank account for payments/expenses."""
    if tx_type in {"bill_payment", "expense"}:
        if supplier:
            from core.supplier_foreign_document_services import is_foreign_currency_supplier

            if is_foreign_currency_supplier(supplier):
                return supplier.currency.code
        pay_currency_id = getattr(payment_account, "currency_id", None) if payment_account else None
        if payment_account and pay_currency_id:
            pay_cur = getattr(payment_account, "currency", None)
            if pay_cur is not None and getattr(pay_cur, "code", None):
                return pay_cur.code
            from core.models import Currency

            cur = Currency.objects.filter(pk=pay_currency_id).first()
            if cur:
                return cur.code
        code = _currency_code_from_account_label(account_label)
        if supplier and supplier.currency_id and code == "EGP":
            sup_code = supplier.currency.code if supplier.currency_id else "EGP"
            if sup_code.upper() != "EGP":
                return sup_code
        return code

    label_code = _currency_code_from_account_label(account_label)
    if label_code != "EGP":
        return label_code
    if supplier and supplier.currency_id:
        return supplier.currency.code
    return label_code


def _resolve_category_account(supplier: Supplier):
    """Expense/bill line category — never Opening Balance Equity for operational imports."""
    from core.models import BankAccount

    if supplier.default_expense_category_id:
        account = BankAccount.objects.filter(pk=supplier.default_expense_category_id, is_active=True).first()
        if account and "opening balance" not in (account.name or "").lower() and account.code != "30000":
            return account

    for label in ("miscellaneous", "general expenses", "other expenses", "purchases", "cost of sales"):
        account, _ = resolve_split_account(label)
        if account and "opening balance" not in (account.name or "").lower() and account.code != "30000":
            return account

    return (
        BankAccount.objects.filter(is_active=True)
        .exclude(name__icontains="opening balance")
        .exclude(code="30000")
        .order_by("code")
        .first()
    )


def _idempotency_key(
    supplier_name: str,
    tx_type: str,
    number: str,
    txn_date: date,
    amount: Decimal,
    *,
    source_row: int = 0,
    memo: str = "",
) -> str:
    type_code = {
        "bill": "BILL",
        "bill_payment": "PAY",
        "supplier_credit": "CR",
        "expense": "EXP",
        "deposit": "DEP",
    }.get(tx_type, "TX")
    num = re.sub(r"[^a-zA-Z0-9]+", "", number or "") or "NONE"
    memo_part = re.sub(r"\s+", " ", (memo or "").strip())[:40]
    raw = (
        f"{_slug(supplier_name)}-{type_code}-{num}-{txn_date.isoformat()}-"
        f"{amount}-r{source_row}-{memo_part}"
    )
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
    source_row = int(row.get("__source_row__") or 0)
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
    if tx_type == "bill_payment" and not (account_label or "").strip() and (amount is None or amount == 0):
        return {
            "action": "skip",
            "supplier_name": supplier_name,
            "transaction_type": tx_raw,
            "txn_date": txn_date.isoformat() if txn_date else "",
            "amount": "",
            "errors": [],
            "warnings": ["Skipped blank QuickBooks credit-link payment row."],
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

    normalized = normalize_amount_for_tx_type(tx_type, amount)
    if normalized is not None:
        amount = normalized

    supplier = _resolve_supplier(supplier_name)
    if not supplier:
        errors.append(f"Supplier '{supplier_name}' not found. Import suppliers master first.")

    payment_account = _resolve_payment_account(account_label)
    currency_code = _resolve_row_currency_code(supplier, tx_type, account_label, payment_account)
    currency_id, currency_warnings = _resolve_currency_id(currency_code, supplier)
    warnings.extend(currency_warnings)
    if not currency_id:
        errors.append("Could not resolve currency.")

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

    key = (
        _idempotency_key(
            supplier_name,
            tx_type,
            number,
            txn_date,
            amount,
            source_row=source_row,
            memo=memo or "",
        )
        if txn_date and amount is not None
        else ""
    )
    skip_reason: str | None = None
    action = "error" if errors else "create"
    if key and not errors and _already_imported(key, tx_type):
        action = "skip"
        skip_reason = "already_exists"
        warnings.append("Already in database (duplicate idempotency key).")
    elif key and action == "create" and is_cross_import_duplicate(supplier_key=key):
        action = "skip"
        skip_reason = "already_exists"
        warnings.append("Already imported (cross-source idempotency).")

    if (
        tx_type == "bill_payment"
        and supplier
        and action == "create"
        and not Bill.objects.filter(
            supplier_id=supplier.id,
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        ).exists()
    ):
        warnings.append(
            "No open bills in database yet — payment will defer until the next bill from this import is created."
        )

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
        "source_row": source_row,
        "skip_reason": skip_reason,
        "errors": errors,
        "warnings": warnings,
    }


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    create_linked = options.get("create_linked_documents", True) is not False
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
    duplicate_row_count = sum(
        1 for p in preview if p.get("skip_reason") == "already_exists"
    )
    payment_at_risk_count = sum(
        1
        for p in preview
        if p.get("tx_type") == "bill_payment"
        and any(
            "will defer until the next bill" in str(w) or "will apply after bills" in str(w)
            for w in p.get("warnings") or []
        )
    )
    payment_at_risk_note = ""
    if payment_at_risk_count > 0:
        payment_at_risk_note = (
            f"{payment_at_risk_count} payment row(s) will apply after bills from this import are created."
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
        "missing_suppliers": missing_suppliers[:50],
        "supplier_import_health": {
            "duplicate_row_count": duplicate_row_count,
            "payment_at_risk_count": payment_at_risk_count,
            "payment_at_risk_note": payment_at_risk_note,
            "requires_clean_reset": duplicate_row_count > 0,
        },
    }


def _commit_sort_key(row: dict[str, Any]) -> tuple:
    return (
        row.get("supplier_name") or "",
        row.get("txn_date") or "",
        int(row.get("source_row") or 0),
        row.get("number") or "",
        row.get("idempotency_key") or "",
    )


def _commit_bill_row(row: dict[str, Any], user) -> int | None:
    supplier = Supplier.objects.get(pk=row["supplier_id"])
    raw_amount = parse_decimal(str(row.get("amount") or "0")) or Decimal("0")
    tx_type = row.get("tx_type") or _normalize_tx_type(str(row.get("transaction_type") or ""))
    amount = normalize_amount_for_tx_type(tx_type, raw_amount) or Decimal("0")
    txn_date = _parse_date(str(row.get("txn_date") or ""))
    if not txn_date:
        return None
    key = str(row.get("idempotency_key") or "")[:50]
    if Bill.objects.filter(bill_no=key).exists():
        return None
    chart = _resolve_category_account(supplier)
    memo = f"{_QB_MEMO_PREFIX} {row.get('memo') or row.get('transaction_type') or 'Bill'}"
    if tx_type == "deposit":
        memo = f"{_QB_MEMO_PREFIX} Deposit: {row.get('memo') or 'Vendor deposit'}"
    parsed_due = _parse_date(str(row.get("due_date") or ""))
    due = resolve_bill_due_date(txn_date, supplier, explicit_due=parsed_due)
    if amount < 0:
        credit_amount = amount
        credit_amount, credit_currency_id, credit_rate = _foreign_supplier_row_amounts(
            supplier,
            txn_date=txn_date,
            amount=abs(amount),
            tx_type="bill",
            currency_id=row["currency_id"],
        )
        credit_amount = -credit_amount
        credit_bill = create_vendor_credit_bill(
            supplier=supplier,
            bill_date=txn_date,
            amount=credit_amount,
            currency_id=credit_currency_id or row["currency_id"],
            exchange_rate=credit_rate,
            bill_no=key,
            memo=memo,
            chart_account_id=chart.id if chart else None,
            user=user,
            due_date=due,
        )
        return credit_bill.id
    bill_amount, bill_currency_id, bill_rate = _foreign_supplier_row_amounts(
        supplier,
        txn_date=txn_date,
        amount=amount,
        tx_type="bill",
        currency_id=row["currency_id"],
    )
    bill_result = create_bill(
        {
            "supplier_id": supplier.id,
            "currency_id": bill_currency_id or row["currency_id"],
            "exchange_rate": bill_rate,
            "bill_date": txn_date,
            "due_date": due,
            "payment_term_id": supplier.payment_term_id,
            "bill_no": key,
            "memo": memo,
            "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
            "category_lines": [
                {
                    "chart_account_id": chart.id if chart else None,
                    "description": row.get("memo") or "Bill",
                    "amount": bill_amount,
                    "tax_rate_id": None,
                }
            ],
            "item_lines": [],
        },
        user,
    )
    return int(bill_result["id"])


def _commit_expense_row(row: dict[str, Any], user) -> tuple[bool, str]:
    """Create one supplier-linked expense from a parsed import row.

    Returns:
        (True, "") on success; (False, reason) when skipped.
    """
    key = str(row.get("idempotency_key") or "")
    if Expense.objects.filter(memo__startswith=f"[QB:{key}]").exists():
        return False, "Expense already imported (duplicate idempotency key)."
    amount = abs(parse_decimal(str(row.get("amount") or "0")) or Decimal("0"))
    txn_date = _parse_date(str(row.get("txn_date") or ""))
    if not txn_date:
        return False, "Expense skipped (missing or invalid date)."
    if amount <= 0:
        return False, "Expense skipped (zero or blank amount)."
    supplier_id = row.get("supplier_id")
    if not supplier_id:
        return False, "Expense skipped (supplier not resolved)."
    supplier = Supplier.objects.filter(pk=supplier_id).first()
    if not supplier:
        return False, f"Expense skipped (supplier id {supplier_id} not found)."
    if not row.get("payment_account_id"):
        return False, "Expense skipped (payment account not resolved)."
    chart = _resolve_category_account(supplier)
    supplier_name = row.get("supplier_name") or ""
    base_memo = row.get("memo") or "Expense"
    memo = f"[QB:{key}] [Supplier: {supplier_name}] {base_memo}"
    qb_number = (row.get("number") or "").strip()
    expense_amount, expense_currency_id, _expense_rate = _foreign_supplier_row_amounts(
        supplier,
        txn_date=txn_date,
        amount=amount,
        tx_type="expense",
        currency_id=row["currency_id"],
    )
    expense_payload: dict[str, Any] = {
            "payment_account_id": row["payment_account_id"],
            "payment_date": txn_date,
            "currency_id": expense_currency_id or row["currency_id"],
        "supplier_id": row.get("supplier_id"),
            "memo": memo[:5000],
            "lines": [
                {
                    "chart_account_id": chart.id if chart else None,
                    "description": base_memo[:500],
                    "amount": expense_amount,
                    "tax_rate_id": None,
                }
            ],
    }
    if qb_number.isdigit():
        expense_payload["ref_no"] = int(qb_number)
    create_expense(
        expense_payload,
        user,
    )
    return True, ""


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    from core.import_services.qb_ap_purge import purge_qb_supplier_ap

    create_linked = options.get("create_linked_documents", True) is not False
    replace_ap = options.get("replace_qb_supplier_ap", True) is not False
    watermark, freeze_balances = apply_import_balance_policy(options)
    created = skipped = errors = 0
    bills = payments = expenses = credits = 0
    error_rows: list[dict[str, Any]] = []
    supplier_stats: dict[int, dict[str, Any]] = {}
    commit_stats: dict[str, Any] = {
        "payments_skipped_no_bills": 0,
        "payments_skipped_surplus": 0,
        "payments_skipped_blank": 0,
        "bills_skipped_duplicate": 0,
        "credits_applied_amount": "0",
        "credits_applied_count": 0,
        "deposit_credits_closed": 0,
        "purged_register_rows": 0,
        "purged_bills": 0,
        "purged_bill_payments": 0,
        "purged_expenses": 0,
        "unapplied_payments": [],
        "currency_fallback_payments": 0,
        "payments_deferred_applied": 0,
        "fixable_payment_skips": 0,
    }
    if replace_ap:
        purge_stats = purge_qb_supplier_ap()
        commit_stats["purged_register_rows"] = purge_stats["register_rows"]
        commit_stats["purged_bills"] = purge_stats["bills"]
        commit_stats["purged_bill_payments"] = purge_stats["bill_payments"]
        commit_stats["purged_expenses"] = purge_stats["expenses"]
    touched_supplier_ids: set[int] = set()
    pending_payments_by_supplier: dict[int, list[dict[str, Any]]] = {}

    active_rows = [row for row in parsed_rows if row.get("action") != "skip"]
    chronological_rows = sorted(
        active_rows,
        key=lambda row: (
            row.get("supplier_id") or 0,
            int(row.get("source_row") or 0),
        ),
    )
    skip_rows = [row for row in parsed_rows if row.get("action") == "skip"]

    def _append_unapplied_orphan(row: dict[str, Any], supplier: Supplier, amount: str, reason: str) -> None:
        from core.models import Currency

        cur = Currency.objects.filter(pk=row.get("currency_id")).first()
        normalized_amount = str((parse_decimal(amount) or Decimal("0")).quantize(Decimal("0.01")))
        commit_stats["unapplied_payments"].append(
            {
                "supplier_id": supplier.id,
                "supplier_name": row.get("supplier_name") or supplier.display_name,
                "amount": normalized_amount,
                "currency_code": cur.code if cur else "",
                "source_row": row.get("source_row"),
                "reason": reason,
                "orphan": True,
            }
        )

    def _flush_pending_orphans(supplier: Supplier) -> None:
        pending = pending_payments_by_supplier.pop(supplier.id, [])
        for pay_row in pending:
            signed = parse_decimal(str(pay_row.get("amount") or "0")) or Decimal("0")
            pay_amount = abs(signed)
            _append_unapplied_orphan(
                pay_row,
                supplier,
                str(pay_amount),
                "Unapplied orphan payment (no matching bill in CSV order).",
            )

    def _pending_rows_eligible_for_bill(
        pending: list[dict[str, Any]],
        bill_source_row: int,
    ) -> list[dict[str, Any]]:
        target = bill_source_row - 1
        if target <= 0:
            return []
        return [pay_row for pay_row in pending if int(pay_row.get("source_row") or 0) == target]

    def _try_apply_pending_payments(
        supplier: Supplier,
        bill_source_row: int,
        target_bill_id: int | None,
    ) -> None:
        nonlocal created, payments, skipped
        pending = pending_payments_by_supplier.get(supplier.id) or []
        if not pending or target_bill_id is None:
            return
        eligible = _pending_rows_eligible_for_bill(pending, bill_source_row)
        if not eligible:
            return
        target_row = bill_source_row - 1
        still_pending = [pay_row for pay_row in pending if int(pay_row.get("source_row") or 0) != target_row]
        for pay_row in eligible:
            txn_date = _parse_date(str(pay_row.get("txn_date") or ""))
            signed = parse_decimal(str(pay_row.get("amount") or "0")) or Decimal("0")
            if not txn_date or not pay_row.get("payment_account_id"):
                still_pending.append(pay_row)
                continue
            key = str(pay_row.get("idempotency_key") or "")
            if _already_imported(key, "bill_payment"):
                continue
            pay_number = str(pay_row.get("number") or "").strip()
            pay_memo = str(pay_row.get("memo") or "")
            if pay_number:
                pay_memo = f"{pay_memo} (Chq {pay_number})".strip()
            pay_result = apply_deferred_bill_payment_from_qb(
                supplier=supplier,
                payment_date=txn_date,
                signed_amount=signed,
                payment_account_id=pay_row["payment_account_id"],
                currency_id=pay_row["currency_id"],
                bill_no=pay_number,
                memo=pay_memo,
                idempotency_key=key,
                user=user,
                payment_account_label=str(pay_row.get("account_label") or ""),
                target_bill_id=target_bill_id,
            )
            if pay_result.get("currency_fallback_used"):
                commit_stats["currency_fallback_payments"] += 1
            if pay_result.get("payment_created"):
                payments += 1
                created += 1
                commit_stats["payments_deferred_applied"] += 1
                _stat(supplier.id)["created"] += 1
                surplus_amount = pay_result.get("surplus_skipped")
                if surplus_amount:
                    surplus_decimal = parse_decimal(str(surplus_amount)) or Decimal("0")
                    if surplus_decimal > 0:
                        still_pending.append(
                            {
                                **pay_row,
                                "amount": str(-surplus_decimal),
                            }
                        )
            else:
                still_pending.append(pay_row)
        pending_payments_by_supplier[supplier.id] = still_pending

    def _defer_payment_row(row: dict[str, Any], supplier: Supplier) -> None:
        pending_payments_by_supplier.setdefault(supplier.id, []).append(row)

    def _process_bill_payment_row(row: dict[str, Any], supplier: Supplier) -> None:
        nonlocal created, payments, skipped, errors, error_rows
        txn_date = _parse_date(str(row.get("txn_date") or ""))
        signed = parse_decimal(str(row.get("amount") or "0")) or Decimal("0")
        if not txn_date or not row.get("payment_account_id"):
            errors += 1
            error_rows.append(row)
            return
        key = str(row.get("idempotency_key") or "")
        if _already_imported(key, "bill_payment"):
            skipped += 1
            st = _stat(supplier.id)
            st["skipped"] += 1
            st["skipped_reasons"].append("Bill payment already imported.")
            return
        pay_number = str(row.get("number") or "").strip()
        pay_memo = str(row.get("memo") or "")
        if pay_number:
            pay_memo = f"{pay_memo} (Chq {pay_number})".strip()
        pay_result = import_bill_payment_from_qb(
            supplier=supplier,
            payment_date=txn_date,
            signed_amount=signed,
            payment_account_id=row["payment_account_id"],
            currency_id=row["currency_id"],
            bill_no=pay_number,
            memo=pay_memo,
            idempotency_key=key,
            user=user,
            allow_surplus_vendor_credit=False,
            import_mode=True,
            payment_account_label=str(row.get("account_label") or ""),
        )
        if pay_result.get("currency_fallback_used"):
            commit_stats["currency_fallback_payments"] += 1
        if pay_result.get("payment_created"):
            payments += 1
            created += 1
            _stat(supplier.id)["created"] += 1
            surplus_amount = pay_result.get("surplus_skipped")
            if surplus_amount:
                commit_stats["payments_skipped_surplus"] += 1
                from core.models import Currency

                cur = Currency.objects.filter(
                    pk=pay_result.get("currency_id_used") or row.get("currency_id")
                ).first()
                commit_stats["unapplied_payments"].append(
                    {
                        "supplier_id": supplier.id,
                        "supplier_name": row.get("supplier_name") or supplier.display_name,
                        "amount": str(surplus_amount),
                        "currency_code": cur.code if cur else "",
                        "source_row": row.get("source_row"),
                        "reason": "surplus_skipped",
                        "orphan": True,
                    }
                )
            return
        if pay_result.get("reason") == "no_open_bills" and pay_result.get("deferred"):
            _defer_payment_row(row, supplier)
            return
        skipped += 1
        st = _stat(supplier.id)
        st["skipped"] += 1
        reason = pay_result.get("reason") or "Bill payment skipped."
        if pay_result.get("reason") == "no_open_bills":
            commit_stats["payments_skipped_no_bills"] += 1
            commit_stats["fixable_payment_skips"] += 1
        surplus_amount = pay_result.get("surplus_skipped")
        if surplus_amount:
            commit_stats["payments_skipped_surplus"] += 1
            reason = f"{reason} (unapplied {surplus_amount})"
            from core.models import Currency

            cur = Currency.objects.filter(pk=pay_result.get("currency_id_used") or row.get("currency_id")).first()
            commit_stats["unapplied_payments"].append(
                {
                    "supplier_id": supplier.id,
                    "supplier_name": row.get("supplier_name") or supplier.display_name,
                    "amount": str(surplus_amount),
                    "currency_code": cur.code if cur else "",
                    "source_row": row.get("source_row"),
                    "reason": reason,
                    "orphan": True,
                }
            )
        st["skipped_reasons"].append(reason)

    def _stat(supplier_id: int | None) -> dict[str, Any]:
        if not supplier_id:
            return {}
        if supplier_id not in supplier_stats:
            supplier_stats[supplier_id] = {"supplier_id": supplier_id, "created": 0, "skipped": 0, "skipped_reasons": []}
        return supplier_stats[supplier_id]

    def _process_row(row: dict[str, Any]) -> None:
        nonlocal created, skipped, errors, bills, payments, expenses, credits

        if row.get("action") == "skip":
            skipped += 1
            sid = row.get("supplier_id")
            if sid:
                st = _stat(sid)
                st["skipped"] += 1
                reason = "; ".join(row.get("warnings") or []) or "Skipped row."
                if "blank" in reason.lower():
                    commit_stats["payments_skipped_blank"] += 1
                if reason not in st["skipped_reasons"]:
                    st["skipped_reasons"].append(reason)
            return
        if row.get("errors"):
            errors += 1
            error_rows.append(row)
            return

        tx_type = row.get("tx_type") or _normalize_tx_type(str(row.get("transaction_type") or ""))
        supplier = Supplier.objects.filter(pk=row.get("supplier_id")).first()
        if not supplier:
            errors += 1
            error_rows.append(row)
            return

        touched_supplier_ids.add(supplier.id)

        try:
            if tx_type == "bill":
                bill_id = _commit_bill_row(row, user)
                if bill_id:
                    bills += 1
                    created += 1
                    _stat(supplier.id)["created"] += 1
                    _try_apply_pending_payments(
                        supplier,
                        int(row.get("source_row") or 0),
                        bill_id,
                    )
                else:
                    skipped += 1
                    st = _stat(supplier.id)
                    st["skipped"] += 1
                    st["skipped_reasons"].append("Bill already imported or duplicate.")
                    commit_stats["bills_skipped_duplicate"] += 1
            elif tx_type == "supplier_credit":
                credit_row = {
                    **row,
                    "amount": str(
                        normalize_amount_for_tx_type(
                            "supplier_credit",
                            parse_decimal(str(row.get("amount") or "0")) or Decimal("0"),
                        )
                    ),
                }
                if _commit_bill_row(credit_row, user):
                    credits += 1
                    created += 1
                    _stat(supplier.id)["created"] += 1
                else:
                    skipped += 1
                    st = _stat(supplier.id)
                    st["skipped"] += 1
                    st["skipped_reasons"].append("Vendor credit already imported or duplicate.")
            elif tx_type == "deposit":
                credit_row = {
                    **row,
                    "amount": str(
                        normalize_amount_for_tx_type(
                            "deposit", parse_decimal(str(row.get("amount") or "0")) or Decimal("0")
                        )
                    ),
                    "tx_type": "deposit",
                }
                if _commit_bill_row(credit_row, user):
                    credits += 1
                    created += 1
                    _stat(supplier.id)["created"] += 1
                else:
                    skipped += 1
                    st = _stat(supplier.id)
                    st["skipped"] += 1
                    st["skipped_reasons"].append("Deposit/credit already imported or duplicate.")
            elif tx_type == "bill_payment":
                if not create_linked:
                    skipped += 1
                    st = _stat(supplier.id)
                    st["skipped"] += 1
                    st["skipped_reasons"].append("Skipped (create linked documents disabled).")
                    return
                _process_bill_payment_row(row, supplier)
            elif tx_type == "expense":
                if not create_linked:
                    skipped += 1
                    st = _stat(supplier.id)
                    st["skipped"] += 1
                    st["skipped_reasons"].append("Skipped (create linked documents disabled).")
                    return
                expense_ok, expense_reason = _commit_expense_row(row, user)
                if expense_ok:
                    expenses += 1
                    created += 1
                    _stat(supplier.id)["created"] += 1
                else:
                    skipped += 1
                    st = _stat(supplier.id)
                    st["skipped"] += 1
                    st["skipped_reasons"].append(expense_reason or "Expense skipped.")
            else:
                skipped += 1
                st = _stat(supplier.id)
                st["skipped"] += 1
                st["skipped_reasons"].append(f"Unsupported transaction type: {tx_type}.")
        except Exception as exc:
            row = {**row, "errors": [str(exc)]}
            errors += 1
            error_rows.append(row)

    for row in skip_rows:
        _process_row(row)

    last_supplier_id: int | None = None
    for row in chronological_rows:
        supplier_id = row.get("supplier_id")
        if last_supplier_id is not None and supplier_id != last_supplier_id:
            prev_supplier = Supplier.objects.filter(pk=last_supplier_id).first()
            if prev_supplier:
                _flush_pending_orphans(prev_supplier)
        _process_row(row)
        if supplier_id:
            last_supplier_id = supplier_id

    if last_supplier_id is not None:
        last_supplier = Supplier.objects.filter(pk=last_supplier_id).first()
        if last_supplier:
            _flush_pending_orphans(last_supplier)

    credit_apply_total = Decimal("0")
    credit_apply_count = 0
    deposit_closed = 0
    for sid in sorted(touched_supplier_ids):
        result = apply_vendor_credits_fifo(supplier_id=sid)
        credit_apply_total += parse_decimal(result.get("amount_applied") or "0") or Decimal("0")
        credit_apply_count += int(result.get("application_count") or 0)
        deposit_closed += int(result.get("deposit_credits_closed") or 0)
    commit_stats["credits_applied_amount"] = str(credit_apply_total)
    commit_stats["credits_applied_count"] = credit_apply_count
    commit_stats["deposit_credits_closed"] = deposit_closed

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
        "supplier_stats": list(supplier_stats.values()),
        "commit_stats": commit_stats,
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
