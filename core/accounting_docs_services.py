"""Business logic for QuickBooks-style accounting documents."""

from __future__ import annotations

import csv
import io
import mimetypes
import os
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction
from django.db.models import Max, Q, Sum
from django.utils import timezone

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT, TRANSACTION_KIND_OTHER, TRANSACTION_KIND_PAYMENT
from core.expense_services import compute_line_totals
from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransactionType,
    BankTransfer,
    Bill,
    BillCategoryLine,
    BillItemLine,
    BillPayment,
    BillPaymentLine,
    BillPaymentTerm,
    Currency,
    Customer,
    CustomerProject,
    Expense,
    ExpenseLine,
    ExpenseTaxRate,
    JournalEntry,
    JournalEntryLine,
    Supplier,
    SupplierAttachment,
)

TWO = Decimal("0.01")
JE_TOLERANCE = Decimal("0.01")
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
ALLOWED_ATTACHMENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/jpg",
}

TX_JOURNAL = "Journal Entry"
TX_TRANSFER = "Transfer"
TX_BILL = "Bill"
TX_BILL_PAYMENT = "Bill Payment"


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _user_label(user) -> str:
    if not user:
        return ""
    parts = [getattr(user, "firstname", "") or "", getattr(user, "lastname", "") or ""]
    return " ".join(p for p in parts if p).strip() or getattr(user, "email", "") or ""


def _transaction_type(name: str, *, kind: str = TRANSACTION_KIND_OTHER) -> BankTransactionType:
    row, _ = BankTransactionType.objects.get_or_create(
        name=name,
        defaults={"kind": kind, "is_active": True},
    )
    return row


def next_journal_no() -> int:
    """Return the next sequential journal entry number."""
    current = JournalEntry.objects.aggregate(m=Max("journal_no"))["m"] or 0
    return int(current) + 1


def validate_je_balanced(lines: list[Any]) -> None:
    """Ensure total debits equal total credits within tolerance."""
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for row in lines:
        if hasattr(row, "debit"):
            debit = Decimal(str(row.debit or "0"))
            credit = Decimal(str(row.credit or "0"))
        else:
            debit = Decimal(str(row.get("debit") or "0"))
            credit = Decimal(str(row.get("credit") or "0"))
        total_debit += debit
        total_credit += credit
    if abs(total_debit - total_credit) > JE_TOLERANCE:
        raise ValueError(
            f"Journal entry is not balanced: debits={_quantize(total_debit)}, credits={_quantize(total_credit)}."
        )
    if total_debit <= 0:
        raise ValueError("Journal entry must have a non-zero debit total.")


def _line_tax_amount(amount: Decimal, tax_rate_id: int | None, amounts_are: str) -> Decimal:
    if amounts_are == Bill.AMOUNTS_OUT_OF_SCOPE:
        return Decimal("0")
    if not tax_rate_id:
        return Decimal("0")
    rate_row = ExpenseTaxRate.objects.filter(pk=tax_rate_id).first()
    if not rate_row:
        return Decimal("0")
    tax_mode = Bill.AMOUNTS_EXCLUSIVE if amounts_are == Bill.AMOUNTS_EXCLUSIVE else Bill.AMOUNTS_INCLUSIVE
    _, tax, _ = compute_line_totals(amount, rate_row.rate_percent, tax_mode)
    return tax


def compute_bill_totals(
    category_lines: list[dict[str, Any]],
    item_lines: list[dict[str, Any]],
    *,
    amounts_are: str,
) -> dict[str, Decimal]:
    """Compute bill subtotal, tax, and total from category and item lines."""
    subtotal = Decimal("0")
    tax_total = Decimal("0")
    for row in category_lines:
        amount = _quantize(Decimal(str(row.get("amount") or "0")))
        tax = _line_tax_amount(amount, row.get("tax_rate_id"), amounts_are)
        if amounts_are == Bill.AMOUNTS_INCLUSIVE:
            subtotal += _quantize(amount - tax)
        else:
            subtotal += amount
        tax_total += tax
    for row in item_lines:
        qty = Decimal(str(row.get("qty") or "1"))
        rate = Decimal(str(row.get("rate") or "0"))
        amount = _quantize(Decimal(str(row.get("amount") or "0")) or _quantize(qty * rate))
        tax = _line_tax_amount(amount, row.get("tax_rate_id"), amounts_are)
        if amounts_are == Bill.AMOUNTS_INCLUSIVE:
            subtotal += _quantize(amount - tax)
        else:
            subtotal += amount
        tax_total += tax
    subtotal = _quantize(subtotal)
    tax_total = _quantize(tax_total)
    total = _quantize(subtotal + tax_total)
    return {"subtotal": subtotal, "tax_total": tax_total, "total": total}


def build_supplier_mailing_address(supplier: Supplier) -> str:
    """Build multi-line mailing address from supplier address fields."""
    parts = [
        supplier.street_address_1,
        supplier.street_address_2,
        " ".join(p for p in [supplier.city, supplier.province, supplier.postal_code] if p).strip(),
        supplier.country,
    ]
    return "\n".join(p.strip() for p in parts if p and p.strip())


def _currency_rates_map() -> dict[str, Decimal]:
    """Active currency code → EGP conversion rate."""
    from core.fx_services import HOME_CURRENCY_CODE

    rates: dict[str, Decimal] = {}
    for row in Currency.objects.filter(is_active=True):
        rates[row.code.upper()] = Decimal(str(row.conversion_rate_to_egp))
    rates.setdefault(HOME_CURRENCY_CODE, Decimal("1"))
    return rates


def _bill_balance_in_currency(
    amount: Decimal,
    bill: Bill,
    target_code: str,
    *,
    rates_by_code: dict[str, Decimal] | None = None,
) -> Decimal:
    """Convert a bill amount from bill currency into `target_code`."""
    from core.fx_services import HOME_CURRENCY_CODE, convert_amount, document_rate_to_egp

    bill_code = bill.currency.code if bill.currency_id else HOME_CURRENCY_CODE
    if bill_code.upper() == target_code.upper():
        return _quantize(amount)
    table = rates_by_code or _currency_rates_map()
    rate = document_rate_to_egp(bill_code, bill.exchange_rate, rates_by_code=table)
    return convert_amount(amount, bill_code, target_code, rate, rates_by_code=table)


def _bill_amount_to_egp(amount: Decimal, bill: Bill, *, rates_by_code: dict[str, Decimal] | None = None) -> Decimal:
    """Convert a bill-line amount to EGP using the bill's stored exchange rate when present."""
    from core.fx_services import HOME_CURRENCY_CODE, amount_to_egp, document_rate_to_egp

    code = bill.currency.code if bill.currency_id else HOME_CURRENCY_CODE
    table = rates_by_code or _currency_rates_map()
    rate = document_rate_to_egp(code, bill.exchange_rate, rates_by_code=table)
    return amount_to_egp(amount, code, rate)


def calc_supplier_open_balance(supplier_id: int) -> Decimal:
    """Sum net AP for a supplier: open bills owed minus vendor credits (negative balances)."""
    supplier = Supplier.objects.select_related("currency").get(pk=supplier_id)
    target_code = supplier.currency.code if supplier.currency_id else "EGP"
    rates = _currency_rates_map()
    total = Decimal("0")
    for bill in Bill.objects.filter(
        supplier_id=supplier_id,
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
    ).exclude(balance_due=0).select_related("currency"):
        balance = _quantize(Decimal(str(bill.balance_due or "0")))
        total += _bill_balance_in_currency(balance, bill, target_code, rates_by_code=rates)
    return _quantize(total)


def supplier_display_open_balance(supplier: Supplier) -> Decimal:
    """Live AP net from imported bills and vendor credits (transaction-driven)."""
    return calc_supplier_open_balance(supplier.id)


def calc_supplier_overdue_balance(supplier_id: int) -> Decimal:
    """Sum positive bill balances past due date in supplier currency."""
    supplier = Supplier.objects.select_related("currency").get(pk=supplier_id)
    target_code = supplier.currency.code if supplier.currency_id else "EGP"
    rates = _currency_rates_map()
    today = date.today()
    total = Decimal("0")
    for bill in Bill.objects.filter(
        supplier_id=supplier_id,
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
    ).select_related("currency"):
        balance = _quantize(Decimal(str(bill.balance_due or "0")))
        if balance <= 0:
            continue
        if bill.due_date and bill.due_date < today:
            total += _bill_balance_in_currency(balance, bill, target_code, rates_by_code=rates)
    return _quantize(total)


def serialize_supplier(row: Supplier, *, include_balance: bool = True) -> dict[str, Any]:
    data = {
        "id": row.id,
        "currency_id": row.currency_id,
        "currency_code": row.currency.code if row.currency_id else None,
        "currency_locked": row.currency_locked,
        "title": row.title,
        "first_name": row.first_name,
        "middle_name": row.middle_name,
        "last_name": row.last_name,
        "suffix": row.suffix,
        "display_name": row.display_name,
        "company_name": row.company_name,
        "email": row.email,
        "phone": row.phone,
        "mobile": row.mobile,
        "fax": row.fax,
        "other": row.other,
        "website": row.website,
        "email_cc": row.email_cc,
        "email_bcc": row.email_bcc,
        "street_address_1": row.street_address_1,
        "street_address_2": row.street_address_2,
        "city": row.city,
        "province": row.province,
        "postal_code": row.postal_code,
        "country": row.country,
        "mailing_address": build_supplier_mailing_address(row),
        "notes": row.notes,
        "business_id_no": row.business_id_no,
        "cost_rate_per_hr": str(row.cost_rate_per_hr) if row.cost_rate_per_hr is not None else None,
        "billing_rate_per_hr": str(row.billing_rate_per_hr) if row.billing_rate_per_hr is not None else None,
        "payment_term_id": row.payment_term_id,
        "account_no": row.account_no,
        "default_expense_category_id": row.default_expense_category_id,
        "is_active": row.is_active,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "updated_by_name": _user_label(row.updated_by),
    }
    if include_balance:
        display_balance = supplier_display_open_balance(row)
        data["open_balance"] = str(display_balance)
        data["open_balance_source"] = "open_bills"
    return data


def serialize_customer(row: Customer, *, include_projects: bool = True) -> dict[str, Any]:
    display = (row.display_name or row.name or "").strip()
    projects: list[dict[str, Any]] = []
    if include_projects:
        projects_qs = getattr(row, "projects", None)
        if projects_qs is not None and hasattr(projects_qs, "all"):
            projects = [{"id": p.id, "name": p.name} for p in projects_qs.all() if p.is_active]
        else:
            projects = [
                {
                    "id": p.id,
                    "name": p.name,
                    "external_ref": p.external_ref or "",
                    "status": p.status,
                }
                for p in CustomerProject.objects.filter(customer_id=row.id, is_active=True).order_by("name")
            ]
    return {
        "id": row.id,
        "name": display,
        "display_name": display,
        "currency_id": row.currency_id,
        "currency_code": row.currency.code if row.currency_id else None,
        "title": row.title or "",
        "first_name": row.first_name or "",
        "middle_name": row.middle_name or "",
        "last_name": row.last_name or "",
        "suffix": row.suffix or "",
        "company_name": row.company_name or "",
        "email": row.email or "",
        "phone": row.phone or "",
        "mobile": row.mobile or "",
        "fax": row.fax or "",
        "email_cc": row.email_cc or "",
        "email_bcc": row.email_bcc or "",
        "other": row.other or "",
        "website": row.website or "",
        "is_sub_customer": row.is_sub_customer,
        "parent_customer_id": row.parent_customer_id,
        "billing_address_line_1": row.billing_address_line_1 or "",
        "billing_address_line_2": row.billing_address_line_2 or "",
        "billing_city": row.billing_city or "",
        "billing_province": row.billing_province or "",
        "billing_postal_code": row.billing_postal_code or "",
        "billing_country": row.billing_country or "",
        "shipping_same_as_billing": row.shipping_same_as_billing,
        "shipping_address_line_1": row.shipping_address_line_1 or "",
        "shipping_address_line_2": row.shipping_address_line_2 or "",
        "shipping_city": row.shipping_city or "",
        "shipping_province": row.shipping_province or "",
        "shipping_postal_code": row.shipping_postal_code or "",
        "shipping_country": row.shipping_country or "",
        "payment_term_id": row.payment_term_id,
        "primary_payment_method_id": row.primary_payment_method_id,
        "sales_form_delivery": row.sales_form_delivery or "",
        "invoice_language": row.invoice_language or "en",
        "sales_tax_registration": row.sales_tax_registration or "",
        "opening_balance": str(row.opening_balance) if row.opening_balance is not None else None,
        "opening_balance_as_of": row.opening_balance_as_of.isoformat() if row.opening_balance_as_of else None,
        "notes": row.notes or "",
        "is_active": row.is_active,
        "projects": projects,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def _customer_write_fields() -> list[str]:
    return [
        "display_name",
        "currency_id",
        "title",
        "first_name",
        "middle_name",
        "last_name",
        "suffix",
        "company_name",
        "email",
        "phone",
        "mobile",
        "fax",
        "email_cc",
        "email_bcc",
        "other",
        "website",
        "is_sub_customer",
        "parent_customer_id",
        "billing_address_line_1",
        "billing_address_line_2",
        "billing_city",
        "billing_province",
        "billing_postal_code",
        "billing_country",
        "shipping_same_as_billing",
        "shipping_address_line_1",
        "shipping_address_line_2",
        "shipping_city",
        "shipping_province",
        "shipping_postal_code",
        "shipping_country",
        "payment_term_id",
        "primary_payment_method_id",
        "sales_form_delivery",
        "invoice_language",
        "sales_tax_registration",
        "opening_balance",
        "opening_balance_as_of",
        "notes",
        "is_active",
    ]


def _apply_customer_payload(row: Customer, payload: dict[str, Any], *, user=None) -> None:
    if "display_name" in payload and payload["display_name"]:
        row.display_name = str(payload["display_name"])[:255]
        row.name = row.display_name
    elif "name" in payload and payload["name"]:
        row.name = str(payload["name"])[:255]
        if not row.display_name:
            row.display_name = row.name
    for key in _customer_write_fields():
        if key in payload and key != "display_name":
            setattr(row, key, payload[key])
    if payload.get("shipping_same_as_billing"):
        row.shipping_address_line_1 = row.billing_address_line_1
        row.shipping_address_line_2 = row.billing_address_line_2
        row.shipping_city = row.billing_city
        row.shipping_province = row.billing_province
        row.shipping_postal_code = row.billing_postal_code
        row.shipping_country = row.billing_country
    if user is not None:
        row.updated_by = user


def list_customers(*, filters: dict[str, Any] | None = None, page: int = 1, limit: int = 50) -> dict[str, Any]:
    filters = filters or {}
    qs = Customer.objects.select_related("currency", "payment_term", "primary_payment_method").order_by("display_name")
    search = (filters.get("search") or filters.get("q") or "").strip()
    if search:
        qs = qs.filter(
            Q(display_name__icontains=search)
            | Q(name__icontains=search)
            | Q(company_name__icontains=search)
            | Q(email__icontains=search)
            | Q(phone__icontains=search)
        )
    if filters.get("is_active") in ("true", "false"):
        qs = qs.filter(is_active=(filters["is_active"] == "true"))
    if filters.get("currency_id"):
        try:
            qs = qs.filter(currency_id=int(filters["currency_id"]))
        except (TypeError, ValueError):
            pass
    ordering = filters.get("ordering") or "display_name"
    allowed = {"display_name", "-display_name", "company_name", "-company_name", "email", "-email", "name", "-name"}
    if ordering in allowed:
        qs = qs.order_by(ordering, "id")
    total = qs.count()
    start = (page - 1) * limit
    rows = [serialize_customer(row, include_projects=False) for row in qs[start : start + limit]]
    return {
        "count": total,
        "page": page,
        "limit": limit,
        "total_pages": max((total + limit - 1) // limit, 1),
        "results": rows,
    }


def list_customers_legacy(*, search: str = "", is_active: str | None = None) -> list[dict[str, Any]]:
    """Backward-compatible flat list for callers expecting all rows."""
    data = list_customers(
        filters={"search": search, "is_active": is_active},
        page=1,
        limit=10000,
    )
    return data["results"]


def list_customers_dropdown(*, search: str = "", limit: int = 25) -> list[dict[str, Any]]:
    qs = Customer.objects.select_related("currency").filter(is_active=True).order_by("display_name", "name")
    if search.strip():
        term = search.strip()
        qs = qs.filter(
            Q(display_name__icontains=term)
            | Q(name__icontains=term)
            | Q(company_name__icontains=term)
        )
    results: list[dict[str, Any]] = []
    for row in qs[: max(1, min(limit, 100))]:
        display = (row.display_name or row.name or "").strip()
        results.append(
            {
                "id": row.id,
                "display_name": display,
                "name": display,
                "company_name": row.company_name or "",
                "currency_code": row.currency.code if row.currency_id else None,
                "is_active": row.is_active,
            }
        )
    return results


def get_customer(customer_id: int) -> dict[str, Any]:
    row = Customer.objects.select_related("currency", "payment_term", "primary_payment_method").get(pk=customer_id)
    return serialize_customer(row)


@transaction.atomic
def create_customer(payload: dict[str, Any], user=None) -> dict[str, Any]:
    display = (payload.get("display_name") or payload.get("name") or "").strip()
    if not display:
        raise ValueError("Customer display name is required.")
    row = Customer(display_name=display, name=display)
    _apply_customer_payload(row, payload, user=user)
    if user is not None:
        row.created_by = user
    row.save()
    return get_customer(row.id)


@transaction.atomic
def update_customer(customer_id: int, payload: dict[str, Any], user=None) -> dict[str, Any]:
    row = Customer.objects.get(pk=customer_id)
    _apply_customer_payload(row, payload, user=user)
    row.save()
    return get_customer(row.id)


def delete_customer(customer_id: int) -> None:
    row = Customer.objects.filter(pk=customer_id).first()
    if not row:
        raise ValueError("Customer not found.")
    in_use = (
        CustomerProject.objects.filter(customer_id=customer_id, is_active=True).exists()
        or JournalEntryLine.objects.filter(customer_id=customer_id).exists()
        or BillCategoryLine.objects.filter(customer_id=customer_id).exists()
        or BillItemLine.objects.filter(customer_id=customer_id).exists()
        or ExpenseLine.objects.filter(customer_id=customer_id).exists()
        or Bill.objects.filter(customer_id=customer_id).exists()
    )
    if in_use:
        row.is_active = False
        row.save(update_fields=["is_active", "updated_at"])
        raise ValueError("Customer is in use and was deactivated instead of deleted.")
    deleted, _ = Customer.objects.filter(pk=customer_id).delete()
    if not deleted:
        raise ValueError("Customer not found.")


def serialize_payment_term(row: BillPaymentTerm) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "days": row.days,
        "is_active": row.is_active,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def serialize_journal_entry_list(je: JournalEntry) -> dict[str, Any]:
    totals = je.lines.aggregate(
        total_debit=Sum("debit"),
        total_credit=Sum("credit"),
    )
    total_debit = _quantize(Decimal(str(totals["total_debit"] or "0")))
    total_credit = _quantize(Decimal(str(totals["total_credit"] or "0")))
    return {
        "id": je.id,
        "journal_no": je.journal_no,
        "journal_date": je.journal_date.isoformat(),
        "currency_id": je.currency_id,
        "currency_code": je.currency.code if je.currency_id else None,
        "exchange_rate": str(je.exchange_rate) if je.exchange_rate is not None else None,
        "memo": je.memo,
        "is_posted": je.is_posted,
        "is_voided": je.voided_at is not None,
        "voided_at": je.voided_at.isoformat() if je.voided_at else None,
        "total_debit": str(total_debit),
        "total_credit": str(total_credit),
        "created_at": je.created_at.isoformat(),
        "updated_at": je.updated_at.isoformat(),
    }


def serialize_journal_entry(je: JournalEntry) -> dict[str, Any]:
    lines = []
    for ln in je.lines.select_related("bank_account", "customer", "project", "tax_rate").all():
        lines.append(
            {
                "id": ln.id,
                "line_no": ln.line_no,
                "bank_account_id": ln.bank_account_id,
                "bank_account_label": f"{ln.bank_account.code} {ln.bank_account.name}" if ln.bank_account else "",
                "debit": str(ln.debit),
                "credit": str(ln.credit),
                "description": ln.description,
                "customer_id": ln.customer_id,
                "project_id": ln.project_id,
                "tax_rate_id": ln.tax_rate_id,
            }
        )
    return {
        "id": je.id,
        "journal_no": je.journal_no,
        "journal_date": je.journal_date.isoformat(),
        "currency_id": je.currency_id,
        "currency_code": je.currency.code if je.currency_id else None,
        "exchange_rate": str(je.exchange_rate) if je.exchange_rate is not None else None,
        "memo": je.memo,
        "is_posted": je.is_posted,
        "is_voided": je.voided_at is not None,
        "voided_at": je.voided_at.isoformat() if je.voided_at else None,
        "lines": lines,
        "created_at": je.created_at.isoformat(),
        "updated_at": je.updated_at.isoformat(),
    }


def serialize_transfer(row: BankTransfer) -> dict[str, Any]:
    return {
        "id": row.id,
        "from_account_id": row.from_account_id,
        "from_account_label": f"{row.from_account.code} {row.from_account.name}" if row.from_account else "",
        "to_account_id": row.to_account_id,
        "to_account_label": f"{row.to_account.code} {row.to_account.name}" if row.to_account else "",
        "amount": str(row.amount),
        "currency_id": row.currency_id,
        "currency_code": row.currency.code if row.currency_id else None,
        "exchange_rate": str(row.exchange_rate) if row.exchange_rate is not None else None,
        "transfer_date": row.transfer_date.isoformat(),
        "memo": row.memo,
        "created_at": row.created_at.isoformat(),
        "created_by_name": _user_label(row.created_by),
    }


def serialize_bill(bill: Bill) -> dict[str, Any]:
    category_lines = []
    for ln in bill.category_lines.select_related("category", "chart_account", "customer", "project", "tax_rate").all():
        category_lines.append(
            {
                "id": ln.id,
                "category_id": ln.category_id,
                "chart_account_id": ln.chart_account_id,
                "description": ln.description,
                "amount": str(ln.amount),
                "tax_rate_id": ln.tax_rate_id,
                "tax_amount": str(ln.tax_amount),
                "billable": ln.billable,
                "customer_id": ln.customer_id,
                "project_id": ln.project_id,
                "line_memo": ln.line_memo or "",
                "sort_order": ln.sort_order,
            }
        )
    item_lines = []
    for ln in bill.item_lines.select_related("product_service", "customer", "project", "tax_rate").all():
        item_lines.append(
            {
                "id": ln.id,
                "product_service_id": ln.product_service_id,
                "description": ln.description,
                "qty": str(ln.qty),
                "rate": str(ln.rate),
                "amount": str(ln.amount),
                "tax_rate_id": ln.tax_rate_id,
                "tax_amount": str(ln.tax_amount),
                "billable": ln.billable,
                "customer_id": ln.customer_id,
                "project_id": ln.project_id,
                "line_memo": ln.line_memo or "",
                "sort_order": ln.sort_order,
            }
        )
    attachments = [
        {
            "id": att.id,
            "original_name": att.original_name,
            "size_bytes": att.size_bytes,
            "url": att.file.url if att.file else "",
            "uploaded_at": att.uploaded_at.isoformat(),
        }
        for att in bill.attachments.all()
    ]
    return {
        "id": bill.id,
        "supplier_id": bill.supplier_id,
        "supplier_name": bill.supplier.display_name if bill.supplier_id else "",
        "supplier_label": bill.supplier.display_name if bill.supplier_id else "",
        "customer_id": bill.customer_id,
        "bill_no": bill.bill_no,
        "bill_date": bill.bill_date.isoformat(),
        "due_date": bill.due_date.isoformat() if bill.due_date else None,
        "term_id": bill.term_id,
        "payment_term_id": bill.term_id,
        "mailing_address": bill.mailing_address,
        "currency_id": bill.currency_id,
        "currency_code": bill.currency.code if bill.currency_id else None,
        "exchange_rate": str(bill.exchange_rate) if bill.exchange_rate is not None else None,
        "amounts_are": bill.amounts_are,
        "memo": bill.memo,
        "status": bill.status,
        "subtotal": str(bill.subtotal),
        "tax_total": str(bill.tax_total),
        "total": str(bill.total),
        "balance_due": str(bill.balance_due),
        "category_lines": category_lines,
        "item_lines": item_lines,
        "attachments": attachments,
        "created_at": bill.created_at.isoformat(),
    }


def serialize_bill_payment(payment: BillPayment) -> dict[str, Any]:
    lines = []
    for ln in payment.lines.select_related("bill").all():
        lines.append(
            {
                "id": ln.id,
                "bill_id": ln.bill_id,
                "bill_no": ln.bill.bill_no if ln.bill else "",
                "credit_applied": str(ln.credit_applied),
                "payment_amount": str(ln.payment_amount),
            }
        )
    return {
        "id": payment.id,
        "payment_account_id": payment.payment_account_id,
        "payment_account_label": (
            f"{payment.payment_account.code} {payment.payment_account.name}"
            if payment.payment_account_id
            else ""
        ),
        "payment_date": payment.payment_date.isoformat(),
        "currency_id": payment.currency_id,
        "currency_code": payment.currency.code if payment.currency_id else None,
        "exchange_rate": str(payment.exchange_rate) if payment.exchange_rate is not None else None,
        "total_amount": str(payment.total_amount),
        "memo": payment.memo,
        "lines": lines,
        "created_at": payment.created_at.isoformat(),
    }


def list_bill_payments(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    from django.db.models import Q

    qs = (
        BillPayment.objects.select_related("payment_account", "payment_account__currency", "currency")
        .prefetch_related("lines__bill__supplier")
        .order_by("-payment_date", "-id")
    )
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(memo__icontains=search)
            | Q(payment_account__name__icontains=search)
            | Q(payment_account__code__icontains=search)
            | Q(lines__bill__supplier__display_name__icontains=search)
        ).distinct()
    if filters.get("supplier_id"):
        qs = qs.filter(lines__bill__supplier_id=filters["supplier_id"]).distinct()
    if filters.get("date_from"):
        qs = qs.filter(payment_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(payment_date__lte=filters["date_to"])
    total = qs.count()
    start = (page - 1) * limit
    rows = []
    for payment in qs[start : start + limit]:
        supplier_names = sorted(
            {
                ln.bill.supplier.display_name
                for ln in payment.lines.all()
                if ln.bill_id and ln.bill.supplier_id
            }
        )
        rows.append(
            {
                "id": payment.id,
                "payment_date": payment.payment_date.isoformat(),
                "payment_account_label": (
                    f"{payment.payment_account.code} {payment.payment_account.name}"
                    if payment.payment_account_id
                    else ""
                ),
                "supplier_label": ", ".join(supplier_names),
                "total_amount": str(payment.total_amount),
                "currency_code": payment.currency.code if payment.currency_id else None,
                "memo": payment.memo,
            }
        )
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": rows}


@transaction.atomic
def post_journal_entry(je: JournalEntry, user, *, post_to_register: bool = True) -> None:
    """Post journal entry and create bank register rows per line."""
    if je.voided_at:
        raise ValueError("Voided journal entries cannot be posted.")
    if je.is_posted:
        raise ValueError("Journal entry is already posted.")
    lines = list(je.lines.select_related("bank_account", "bank_account__currency", "journal_entry__currency").all())
    validate_je_balanced(lines)
    if post_to_register:
        tx_type = _transaction_type(TX_JOURNAL)
        BankRegisterEntry.objects.filter(
            source_type=BankRegisterEntry.SOURCE_JOURNAL,
            source_id=je.id,
        ).delete()
        memo = je.memo or f"Journal #{je.journal_no}"
        journal_currency_code = je.currency.code if je.currency_id else HOME_CURRENCY_CODE
        exchange_rate = Decimal(str(je.exchange_rate)) if je.exchange_rate else None

        from core.fx_services import HOME_CURRENCY_CODE, append_fx_rounding_spec_if_needed, build_journal_register_specs

        specs = build_journal_register_specs(
            journal_currency_code=journal_currency_code,
            exchange_rate=exchange_rate,
            lines=lines,
            base_memo=memo,
        )
        specs = append_fx_rounding_spec_if_needed(specs, base_memo=memo)

        for spec in specs:
            side = SIDE_DEBIT if spec.side == "debit" else SIDE_CREDIT
            BankRegisterEntry.objects.create(
                bank_account=spec.bank_account,
                entry_date=je.journal_date,
                transaction_type=tx_type,
                memo=spec.memo,
                entry_name=f"Journal #{je.journal_no}",
                side=side,
                amount=_quantize(spec.amount),
                source_type=BankRegisterEntry.SOURCE_JOURNAL,
                source_id=je.id,
                created_by=user,
            )
    je.is_posted = True
    je.updated_by = user
    je.save(update_fields=["is_posted", "updated_by", "updated_at"])


def _sync_journal_lines(je: JournalEntry, lines_payload: list[dict[str, Any]]) -> None:
    je.lines.all().delete()
    for index, row in enumerate(lines_payload):
        debit = _quantize(Decimal(str(row.get("debit") or "0")))
        credit = _quantize(Decimal(str(row.get("credit") or "0")))
        if debit <= 0 and credit <= 0:
            raise ValueError("Each journal line must have a debit or credit amount.")
        if debit > 0 and credit > 0:
            raise ValueError("A journal line cannot have both debit and credit.")
        JournalEntryLine.objects.create(
            journal_entry=je,
            line_no=row.get("line_no", index + 1),
            bank_account_id=row["bank_account_id"],
            debit=debit,
            credit=credit,
            description=(row.get("description") or "")[:500],
            customer_id=row.get("customer_id") or None,
            project_id=row.get("project_id") or None,
            tax_rate_id=row.get("tax_rate_id") or None,
        )


def _serialize_journal_import_stub(je: JournalEntry) -> dict[str, Any]:
    """Minimal journal payload for bulk import."""
    return {
        "id": je.id,
        "journal_no": je.journal_no,
        "journal_date": je.journal_date.isoformat(),
        "is_posted": je.is_posted,
    }


@transaction.atomic
def create_journal_entry(
    payload: dict[str, Any],
    user,
    *,
    import_mode: bool = False,
    post_to_register: bool = True,
) -> dict[str, Any]:
    lines = payload.get("lines") or []
    validate_je_balanced(lines)
    currency = Currency.objects.get(pk=payload["currency_id"])
    je = JournalEntry.objects.create(
        journal_no=payload.get("journal_no") or next_journal_no(),
        journal_date=payload["journal_date"],
        currency=currency,
        exchange_rate=payload.get("exchange_rate"),
        memo=(payload.get("memo") or "")[:5000],
        created_by=user,
        updated_by=user,
    )
    _sync_journal_lines(je, lines)
    if payload.get("post", True):
        post_journal_entry(je, user, post_to_register=post_to_register)
    if import_mode or payload.get("import_mode"):
        return _serialize_journal_import_stub(je)
    return serialize_journal_entry(
        JournalEntry.objects.select_related("currency").prefetch_related("lines__bank_account").get(pk=je.id)
    )


@transaction.atomic
def update_journal_entry(je_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    je = JournalEntry.objects.get(pk=je_id)
    if je.voided_at:
        raise ValueError("Voided journal entries cannot be edited. Unvoid or delete first.")
    was_posted = je.is_posted
    if was_posted:
        BankRegisterEntry.objects.filter(
            source_type=BankRegisterEntry.SOURCE_JOURNAL,
            source_id=je.id,
        ).delete()
        je.is_posted = False
        je.save(update_fields=["is_posted", "updated_at"])
    if payload.get("journal_no") is not None:
        je.journal_no = payload["journal_no"]
    je.journal_date = payload.get("journal_date", je.journal_date)
    if payload.get("currency_id"):
        je.currency = Currency.objects.get(pk=payload["currency_id"])
    if "exchange_rate" in payload:
        je.exchange_rate = payload.get("exchange_rate")
    if "memo" in payload:
        je.memo = (payload.get("memo") or "")[:5000]
    je.updated_by = user
    je.save()
    if "lines" in payload:
        _sync_journal_lines(je, payload["lines"])
        validate_je_balanced(je.lines.all())
    if payload.get("post", False) or was_posted:
        post_journal_entry(je, user)
    return serialize_journal_entry(
        JournalEntry.objects.select_related("currency").prefetch_related("lines__bank_account").get(pk=je.id)
    )


@transaction.atomic
def delete_journal_entry(je_id: int, user=None) -> None:
    je = JournalEntry.objects.get(pk=je_id)
    BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_JOURNAL,
        source_id=je.id,
    ).delete()
    je.delete()


@transaction.atomic
def void_journal_entry(je_id: int, user) -> dict[str, Any]:
    """Void a posted journal entry by posting reversing register rows."""
    je = JournalEntry.objects.select_related("currency").get(pk=je_id)
    if je.voided_at:
        raise ValueError("Journal entry is already voided.")
    if not je.is_posted:
        raise ValueError("Only posted journal entries can be voided.")

    tx_type = _transaction_type(TX_JOURNAL)
    for entry in BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_JOURNAL,
        source_id=je.id,
    ).select_related("bank_account"):
        reverse_side = SIDE_CREDIT if entry.side == SIDE_DEBIT else SIDE_DEBIT
        BankRegisterEntry.objects.create(
            bank_account=entry.bank_account,
            entry_date=timezone.now().date(),
            transaction_type=tx_type,
            memo=f"Void: {entry.memo or je.memo or f'Journal #{je.journal_no}'}",
            entry_name=f"Void JE #{je.journal_no}",
            side=reverse_side,
            amount=_quantize(entry.amount),
            source_type=BankRegisterEntry.SOURCE_JOURNAL,
            source_id=je.id,
            created_by=user,
        )

    je.is_posted = False
    je.voided_at = timezone.now()
    je.voided_by = user
    je.updated_by = user
    je.save(update_fields=["is_posted", "voided_at", "voided_by", "updated_by", "updated_at"])
    return serialize_journal_entry(
        JournalEntry.objects.select_related("currency").prefetch_related("lines__bank_account").get(pk=je.id)
    )


@transaction.atomic
def unvoid_journal_entry(je_id: int, user) -> dict[str, Any]:
    """Restore a voided journal entry by removing void reversal register rows."""
    je = JournalEntry.objects.select_related("currency").get(pk=je_id)
    if not je.voided_at:
        raise ValueError("Only voided journal entries can be unvoided.")
    if je.is_posted:
        raise ValueError("Journal entry is already posted.")

    BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_JOURNAL,
        source_id=je.id,
        entry_name__startswith="Void JE #",
    ).delete()

    je.is_posted = True
    je.voided_at = None
    je.voided_by = None
    je.updated_by = user
    je.save(update_fields=["is_posted", "voided_at", "voided_by", "updated_by", "updated_at"])
    return serialize_journal_entry(
        JournalEntry.objects.select_related("currency").prefetch_related("lines__bank_account").get(pk=je.id)
    )


def list_journal_entries(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = JournalEntry.objects.select_related("currency").prefetch_related("lines").order_by("-journal_date", "-journal_no")
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(journal_no__icontains=search) | Q(memo__icontains=search))
    if filters.get("date_from"):
        qs = qs.filter(journal_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(journal_date__lte=filters["date_to"])
    status = (filters.get("status") or "").strip().lower()
    if status == "draft":
        qs = qs.filter(is_posted=False, voided_at__isnull=True)
    elif status == "posted":
        qs = qs.filter(is_posted=True, voided_at__isnull=True)
    elif status == "voided":
        qs = qs.filter(voided_at__isnull=False)
    elif filters.get("is_posted") in ("true", "false"):
        qs = qs.filter(is_posted=(filters["is_posted"] == "true"))
    ordering = filters.get("ordering") or "-journal_date"
    allowed = {"journal_no", "-journal_no", "journal_date", "-journal_date", "memo", "-memo"}
    if ordering in allowed:
        qs = qs.order_by(ordering, "-id")
    total = qs.count()
    start = (page - 1) * limit
    rows = [serialize_journal_entry_list(row) for row in qs[start : start + limit]]
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": rows}


def get_journal_entry(je_id: int) -> dict[str, Any]:
    je = (
        JournalEntry.objects.select_related("currency")
        .prefetch_related("lines__bank_account", "lines__customer", "lines__project", "lines__tax_rate")
        .get(pk=je_id)
    )
    return serialize_journal_entry(je)


@transaction.atomic
def create_transfer(payload: dict[str, Any], user, *, post_to_register: bool = True) -> dict[str, Any]:
    from core.fx_services import convert_amount, document_rate_to_egp

    amount = _quantize(Decimal(str(payload["amount"])))
    if amount <= 0:
        raise ValueError("Transfer amount must be greater than zero.")
    from_account = BankAccount.objects.select_related("currency").get(pk=payload["from_account_id"])
    to_account = BankAccount.objects.select_related("currency").get(pk=payload["to_account_id"])
    currency = Currency.objects.get(pk=payload["currency_id"])
    if from_account.currency_id != currency.id and to_account.currency_id != currency.id:
        raise ValueError("At least one transfer account must use the transfer currency.")
    exchange_rate = Decimal(str(payload["exchange_rate"])) if payload.get("exchange_rate") else None
    if currency.code.upper() != "EGP" and (exchange_rate is None or exchange_rate <= 0):
        exchange_rate = Decimal(str(currency.conversion_rate_to_egp or "0"))
    if currency.code.upper() != "EGP" and exchange_rate <= 0:
        raise ValueError(f"Exchange rate is required for {currency.code} transfers.")
    doc_rate = document_rate_to_egp(currency.code, exchange_rate)
    from_code = from_account.currency.code if from_account.currency_id else "EGP"
    to_code = to_account.currency.code if to_account.currency_id else "EGP"
    from_amount = convert_amount(amount, currency.code, from_code, doc_rate)
    to_amount = convert_amount(amount, currency.code, to_code, doc_rate)
    transfer = BankTransfer.objects.create(
        from_account=from_account,
        to_account=to_account,
        amount=amount,
        currency=currency,
        exchange_rate=exchange_rate,
        transfer_date=payload["transfer_date"],
        memo=(payload.get("memo") or "")[:5000],
        created_by=user,
    )
    if post_to_register:
        from core.register_posting_services import _currency_id_by_code, transfer_register_fx_fields

        tx_type = _transaction_type(TX_TRANSFER)
        memo = transfer.memo or f"Transfer to {to_account.name}"
        currency_by_code = _currency_id_by_code()
        from_fx_cur, from_fx_rate = transfer_register_fx_fields(
            leg_account=from_account,
            counter_account=to_account,
            transfer_currency_code=currency.code,
            exchange_rate=exchange_rate,
            currency_by_code=currency_by_code,
        )
        to_fx_cur, to_fx_rate = transfer_register_fx_fields(
            leg_account=to_account,
            counter_account=from_account,
            transfer_currency_code=currency.code,
            exchange_rate=exchange_rate,
            currency_by_code=currency_by_code,
        )
        BankRegisterEntry.objects.create(
            bank_account=from_account,
            entry_date=transfer.transfer_date,
            transaction_type=tx_type,
            memo=memo,
            entry_name=f"Transfer to {to_account.code}",
            side=SIDE_CREDIT,
            amount=from_amount,
            entry_currency_id=from_fx_cur,
            exchange_rate=from_fx_rate,
            source_type=BankRegisterEntry.SOURCE_TRANSFER,
            source_id=transfer.id,
            created_by=user,
        )
        BankRegisterEntry.objects.create(
            bank_account=to_account,
            entry_date=transfer.transfer_date,
            transaction_type=tx_type,
            memo=memo,
            entry_name=f"Transfer from {from_account.code}",
            side=SIDE_DEBIT,
            amount=to_amount,
            entry_currency_id=to_fx_cur,
            exchange_rate=to_fx_rate,
            source_type=BankRegisterEntry.SOURCE_TRANSFER,
            source_id=transfer.id,
            created_by=user,
        )
    return serialize_transfer(
        BankTransfer.objects.select_related("from_account", "to_account", "currency", "created_by").get(pk=transfer.id)
    )


def list_transfers(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = BankTransfer.objects.select_related("from_account", "to_account", "currency", "created_by").order_by(
        "-transfer_date", "-id"
    )
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(memo__icontains=search)
            | Q(from_account__code__icontains=search)
            | Q(from_account__name__icontains=search)
            | Q(to_account__code__icontains=search)
            | Q(to_account__name__icontains=search)
        )
    if filters.get("date_from"):
        qs = qs.filter(transfer_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(transfer_date__lte=filters["date_to"])
    if filters.get("from_account_id"):
        qs = qs.filter(from_account_id=filters["from_account_id"])
    if filters.get("to_account_id"):
        qs = qs.filter(to_account_id=filters["to_account_id"])
    ordering = filters.get("ordering") or "-transfer_date"
    allowed = {"transfer_date", "-transfer_date", "amount", "-amount", "memo", "-memo"}
    if ordering in allowed:
        qs = qs.order_by(ordering, "-id")
    total = qs.count()
    start = (page - 1) * limit
    rows = [serialize_transfer(row) for row in qs[start : start + limit]]
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": rows}


def get_transfer(transfer_id: int) -> dict[str, Any]:
    row = BankTransfer.objects.select_related("from_account", "to_account", "currency", "created_by").get(
        pk=transfer_id
    )
    return serialize_transfer(row)


@transaction.atomic
def delete_transfer(transfer_id: int) -> None:
    BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_TRANSFER,
        source_id=transfer_id,
    ).delete()
    deleted, _ = BankTransfer.objects.filter(pk=transfer_id).delete()
    if not deleted:
        raise ValueError("Transfer not found.")


@transaction.atomic
def update_transfer(transfer_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    from core.fx_services import convert_amount, document_rate_to_egp
    from core.register_posting_services import _currency_id_by_code, transfer_register_fx_fields

    transfer = BankTransfer.objects.select_related(
        "from_account",
        "from_account__currency",
        "to_account",
        "to_account__currency",
        "currency",
    ).get(pk=transfer_id)
    BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_TRANSFER,
        source_id=transfer_id,
    ).delete()

    amount = _quantize(Decimal(str(payload.get("amount", transfer.amount))))
    if amount <= 0:
        raise ValueError("Transfer amount must be greater than zero.")
    from_account = BankAccount.objects.select_related("currency").get(
        pk=payload.get("from_account_id", transfer.from_account_id)
    )
    to_account = BankAccount.objects.select_related("currency").get(
        pk=payload.get("to_account_id", transfer.to_account_id)
    )
    currency = Currency.objects.get(pk=payload.get("currency_id", transfer.currency_id))
    if from_account.currency_id != currency.id and to_account.currency_id != currency.id:
        raise ValueError("At least one transfer account must use the transfer currency.")
    exchange_rate = (
        Decimal(str(payload["exchange_rate"]))
        if payload.get("exchange_rate") is not None
        else (Decimal(str(transfer.exchange_rate)) if transfer.exchange_rate else None)
    )
    if currency.code.upper() != "EGP" and (exchange_rate is None or exchange_rate <= 0):
        exchange_rate = Decimal(str(currency.conversion_rate_to_egp or "0"))
    if currency.code.upper() != "EGP" and exchange_rate <= 0:
        raise ValueError(f"Exchange rate is required for {currency.code} transfers.")
    doc_rate = document_rate_to_egp(currency.code, exchange_rate)
    from_code = from_account.currency.code if from_account.currency_id else "EGP"
    to_code = to_account.currency.code if to_account.currency_id else "EGP"
    from_amount = convert_amount(amount, currency.code, from_code, doc_rate)
    to_amount = convert_amount(amount, currency.code, to_code, doc_rate)

    transfer.from_account = from_account
    transfer.to_account = to_account
    transfer.amount = amount
    transfer.currency = currency
    transfer.exchange_rate = exchange_rate
    transfer.transfer_date = payload.get("transfer_date", transfer.transfer_date)
    transfer.memo = (payload.get("memo") or transfer.memo or "")[:5000]
    transfer.save()

    tx_type = _transaction_type(TX_TRANSFER)
    memo = transfer.memo or f"Transfer to {to_account.name}"
    currency_by_code = _currency_id_by_code()
    from_fx_cur, from_fx_rate = transfer_register_fx_fields(
        leg_account=from_account,
        counter_account=to_account,
        transfer_currency_code=currency.code,
        exchange_rate=exchange_rate,
        currency_by_code=currency_by_code,
    )
    to_fx_cur, to_fx_rate = transfer_register_fx_fields(
        leg_account=to_account,
        counter_account=from_account,
        transfer_currency_code=currency.code,
        exchange_rate=exchange_rate,
        currency_by_code=currency_by_code,
    )
    BankRegisterEntry.objects.create(
        bank_account=from_account,
        entry_date=transfer.transfer_date,
        transaction_type=tx_type,
        memo=memo,
        entry_name=f"Transfer to {to_account.code}",
        side=SIDE_CREDIT,
        amount=from_amount,
        entry_currency_id=from_fx_cur,
        exchange_rate=from_fx_rate,
        source_type=BankRegisterEntry.SOURCE_TRANSFER,
        source_id=transfer.id,
        created_by=user,
    )
    BankRegisterEntry.objects.create(
        bank_account=to_account,
        entry_date=transfer.transfer_date,
        transaction_type=tx_type,
        memo=memo,
        entry_name=f"Transfer from {from_account.code}",
        side=SIDE_DEBIT,
        amount=to_amount,
        entry_currency_id=to_fx_cur,
        exchange_rate=to_fx_rate,
        source_type=BankRegisterEntry.SOURCE_TRANSFER,
        source_id=transfer.id,
        created_by=user,
    )
    return serialize_transfer(
        BankTransfer.objects.select_related("from_account", "to_account", "currency", "created_by").get(
            pk=transfer.id
        )
    )


def _compute_due_date(bill_date: date, term_id: int | None) -> date | None:
    if not term_id:
        return None
    term = BillPaymentTerm.objects.filter(pk=term_id).first()
    if not term:
        return None
    return bill_date + timedelta(days=term.days)


def resolve_bill_due_date(
    bill_date: date,
    supplier: Supplier,
    *,
    explicit_due: date | None = None,
) -> date:
    """Due date from explicit value, supplier payment term, or Net 30 fallback."""
    if explicit_due:
        return explicit_due
    computed = _compute_due_date(bill_date, supplier.payment_term_id)
    if computed:
        return computed
    return bill_date + timedelta(days=30)


def _sync_bill_category_lines(bill: Bill, lines: list[dict[str, Any]], amounts_are: str) -> None:
    bill.category_lines.all().delete()
    for index, row in enumerate(lines):
        amount = _quantize(Decimal(str(row.get("amount") or "0")))
        tax = _line_tax_amount(amount, row.get("tax_rate_id"), amounts_are)
        chart_account_id = row.get("chart_account_id") or None
        category_id = None if chart_account_id else (row.get("category_id") or None)
        BillCategoryLine.objects.create(
            bill=bill,
            category_id=category_id,
            chart_account_id=chart_account_id,
            description=(row.get("description") or "")[:500],
            amount=amount,
            tax_rate_id=row.get("tax_rate_id") or None,
            tax_amount=tax,
            billable=bool(row.get("billable")),
            customer_id=row.get("customer_id") or None,
            project_id=row.get("project_id") or None,
            line_memo=(row.get("line_memo") or "")[:500],
            sort_order=row.get("sort_order", index),
        )


def _sync_bill_item_lines(bill: Bill, lines: list[dict[str, Any]], amounts_are: str) -> None:
    bill.item_lines.all().delete()
    for index, row in enumerate(lines):
        qty = Decimal(str(row.get("qty") or "1"))
        rate = Decimal(str(row.get("rate") or "0"))
        amount = _quantize(Decimal(str(row.get("amount") or "0")) or _quantize(qty * rate))
        tax = _line_tax_amount(amount, row.get("tax_rate_id"), amounts_are)
        BillItemLine.objects.create(
            bill=bill,
            product_service_id=row.get("product_service_id") or None,
            description=(row.get("description") or "")[:500],
            qty=qty,
            rate=rate,
            amount=amount,
            tax_rate_id=row.get("tax_rate_id") or None,
            tax_amount=tax,
            billable=bool(row.get("billable")),
            customer_id=row.get("customer_id") or None,
            project_id=row.get("project_id") or None,
            line_memo=(row.get("line_memo") or "")[:500],
            sort_order=row.get("sort_order", index),
        )


def _serialize_bill_import_stub(bill: Bill) -> dict[str, Any]:
    """Minimal bill payload for bulk import (avoids heavy prefetch detail)."""
    return {
        "id": bill.id,
        "bill_no": bill.bill_no,
        "total": str(bill.total),
        "balance_due": str(bill.balance_due),
        "bill_date": bill.bill_date.isoformat(),
    }


def post_bill_to_register(bill: Bill, user) -> None:
    """Post bill debits (category lines) and A/P credit to account registers."""
    from core.register_posting_services import build_bill_register_specs, replace_source_register_entries

    specs = build_bill_register_specs(bill)
    replace_source_register_entries(
        source_type=BankRegisterEntry.SOURCE_BILL,
        source_id=bill.id,
        specs=specs,
        entry_date=bill.bill_date,
        transaction_type=_transaction_type(TX_BILL),
        user=user,
        ref_number=bill.bill_no or str(bill.id),
    )


def post_bill_payment_to_register(payment: BillPayment, user) -> None:
    """Post A/P debit and payment account credit for a bill payment."""
    from core.register_posting_services import build_bill_payment_register_specs, replace_source_register_entries

    specs = build_bill_payment_register_specs(payment)
    replace_source_register_entries(
        source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT,
        source_id=payment.id,
        specs=specs,
        entry_date=payment.payment_date,
        transaction_type=_transaction_type(TX_BILL_PAYMENT, kind=TRANSACTION_KIND_PAYMENT),
        user=user,
    )


@transaction.atomic
def create_bill(
    payload: dict[str, Any],
    user,
    *,
    import_mode: bool = False,
    post_to_register: bool = True,
) -> dict[str, Any]:
    supplier = Supplier.objects.select_related("currency").get(pk=payload["supplier_id"])
    currency = Currency.objects.get(pk=payload["currency_id"])
    if (
        supplier.currency_id
        and supplier.currency.code.upper() != "EGP"
        and currency.code.upper() == "EGP"
        and not import_mode
    ):
        raise ValueError(
            f"Bill currency ({currency.code}) cannot be EGP for foreign supplier "
            f"({supplier.currency.code}). Use supplier currency and foreign amount."
        )
    amounts_are = payload.get("amounts_are", Bill.AMOUNTS_EXCLUSIVE)
    cat_lines = payload.get("category_lines") or []
    item_lines = payload.get("item_lines") or []
    totals = compute_bill_totals(cat_lines, item_lines, amounts_are=amounts_are)
    bill_date = payload["bill_date"]
    term_id = payload.get("term_id") or payload.get("payment_term_id")
    mailing = (payload.get("mailing_address") or "").strip() or build_supplier_mailing_address(supplier)
    bill = Bill.objects.create(
        supplier=supplier,
        customer_id=payload.get("customer_id") or None,
        bill_no=(payload.get("bill_no") or "")[:50],
        bill_date=bill_date,
        due_date=payload.get("due_date") or _compute_due_date(bill_date, term_id),
        term_id=term_id,
        mailing_address=mailing,
        currency=currency,
        exchange_rate=payload.get("exchange_rate"),
        amounts_are=amounts_are,
        memo=(payload.get("memo") or "")[:5000],
        status=Bill.STATUS_OPEN,
        subtotal=totals["subtotal"],
        tax_total=totals["tax_total"],
        total=totals["total"],
        balance_due=totals["total"],
        created_by=user,
    )
    _sync_bill_category_lines(bill, cat_lines, amounts_are)
    _sync_bill_item_lines(bill, item_lines, amounts_are)
    if post_to_register and not payload.get("skip_register_post"):
        post_bill_to_register(bill, user)
    if import_mode or payload.get("import_mode"):
        return _serialize_bill_import_stub(bill)
    return serialize_bill(
        Bill.objects.select_related("supplier", "customer", "currency", "term")
        .prefetch_related("category_lines", "item_lines", "attachments")
        .get(pk=bill.id)
    )


@transaction.atomic
def update_bill(bill_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    bill = Bill.objects.select_related("supplier").get(pk=bill_id)
    paid = bill.total - bill.balance_due
    amounts_are = payload.get("amounts_are", bill.amounts_are)
    cat_lines = payload.get("category_lines")
    item_lines = payload.get("item_lines")
    if cat_lines is not None:
        _sync_bill_category_lines(bill, cat_lines, amounts_are)
    if item_lines is not None:
        _sync_bill_item_lines(bill, item_lines, amounts_are)
    if cat_lines is not None or item_lines is not None:
        totals = compute_bill_totals(
            list(bill.category_lines.values()),
            list(bill.item_lines.values()),
            amounts_are=amounts_are,
        )
        bill.subtotal = totals["subtotal"]
        bill.tax_total = totals["tax_total"]
        bill.total = totals["total"]
        bill.balance_due = _quantize(max(totals["total"] - paid, Decimal("0")))
        bill.status = (
            Bill.STATUS_PAID
            if bill.balance_due <= 0
            else Bill.STATUS_PARTIAL
            if paid > 0
            else Bill.STATUS_OPEN
        )
    if payload.get("supplier_id"):
        bill.supplier_id = payload["supplier_id"]
    if "customer_id" in payload:
        bill.customer_id = payload.get("customer_id") or None
    if "bill_no" in payload:
        bill.bill_no = (payload.get("bill_no") or "")[:50]
    if payload.get("bill_date"):
        bill.bill_date = payload["bill_date"]
    if "term_id" in payload or "payment_term_id" in payload:
        bill.term_id = payload.get("term_id") or payload.get("payment_term_id") or None
        if payload.get("bill_date") or bill.bill_date:
            bill.due_date = payload.get("due_date") or _compute_due_date(bill.bill_date, bill.term_id)
    if "due_date" in payload:
        bill.due_date = payload.get("due_date")
    if "mailing_address" in payload:
        bill.mailing_address = payload.get("mailing_address") or ""
    if payload.get("currency_id"):
        bill.currency_id = payload["currency_id"]
    if "exchange_rate" in payload:
        bill.exchange_rate = payload.get("exchange_rate")
    bill.amounts_are = amounts_are
    if "memo" in payload:
        bill.memo = (payload.get("memo") or "")[:5000]
    bill.save()
    if not payload.get("skip_register_post"):
        post_bill_to_register(bill, user)
    return serialize_bill(
        Bill.objects.select_related("supplier", "customer", "currency", "term")
        .prefetch_related("category_lines", "item_lines", "attachments")
        .get(pk=bill.id)
    )


def list_bills(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = Bill.objects.select_related("supplier", "currency").order_by("-bill_date", "-id")
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(bill_no__icontains=search) | Q(supplier__display_name__icontains=search) | Q(memo__icontains=search))
    if filters.get("supplier_id"):
        qs = qs.filter(supplier_id=filters["supplier_id"])
    if filters.get("status"):
        status_filter = str(filters["status"]).strip().lower()
        if status_filter == "unpaid":
            qs = qs.filter(
                status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                balance_due__gt=0,
            )
        elif status_filter == "paid":
            qs = qs.filter(status=Bill.STATUS_PAID)
        else:
            qs = qs.filter(status=filters["status"])
    if filters.get("date_from"):
        qs = qs.filter(bill_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(bill_date__lte=filters["date_to"])
    ordering = filters.get("ordering") or "-bill_date"
    allowed = {"bill_date", "-bill_date", "due_date", "-due_date", "bill_no", "-bill_no", "total", "-total", "balance_due", "-balance_due"}
    if ordering in allowed:
        qs = qs.order_by(ordering, "-id")
    total = qs.count()
    start = (page - 1) * limit
    results = []
    for row in qs[start : start + limit]:
        results.append(
            {
                "id": row.id,
                "bill_no": row.bill_no,
                "supplier_id": row.supplier_id,
                "supplier_name": row.supplier.display_name if row.supplier else "",
                "bill_date": row.bill_date.isoformat(),
                "due_date": row.due_date.isoformat() if row.due_date else None,
                "status": row.status,
                "total": str(row.total),
                "balance_due": str(row.balance_due),
                "currency_code": row.currency.code if row.currency_id else None,
            }
        )
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": results}


def get_bill(bill_id: int) -> dict[str, Any]:
    bill = (
        Bill.objects.select_related("supplier", "customer", "currency", "term")
        .prefetch_related("category_lines", "item_lines", "attachments")
        .get(pk=bill_id)
    )
    return serialize_bill(bill)


def get_bill_payment(payment_id: int) -> dict[str, Any]:
    payment = (
        BillPayment.objects.select_related("payment_account", "currency")
        .prefetch_related("lines__bill")
        .get(pk=payment_id)
    )
    return serialize_bill_payment(payment)


@transaction.atomic
def delete_bill(bill_id: int) -> None:
    from core.gl_backfill_repair_services import _delete_bill_payment_and_register
    from core.models import BillPayment, BillPaymentLine
    from core.register_posting_services import delete_source_register_entries

    bill = Bill.objects.get(pk=bill_id)
    payment_ids = set(
        BillPaymentLine.objects.filter(bill_id=bill_id).values_list("bill_payment_id", flat=True)
    )
    for payment_id in payment_ids:
        payment = BillPayment.objects.filter(pk=payment_id).first()
        if payment:
            _delete_bill_payment_and_register(payment)
    delete_source_register_entries(BankRegisterEntry.SOURCE_BILL, bill.id)
    bill.delete()


def list_open_bills(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = Bill.objects.select_related("supplier", "currency").filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL]
    )
    if filters.get("currency_id"):
        qs = qs.filter(currency_id=filters["currency_id"])
    if filters.get("supplier_id"):
        qs = qs.filter(supplier_id=filters["supplier_id"])
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(bill_no__icontains=search) | Q(supplier__display_name__icontains=search))
    if filters.get("date_from"):
        qs = qs.filter(bill_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(bill_date__lte=filters["date_to"])
    if filters.get("due_before"):
        qs = qs.filter(due_date__lte=filters["due_before"])
    ordering = filters.get("ordering") or "due_date"
    allowed = {"due_date", "-due_date", "bill_date", "-bill_date", "bill_no", "-bill_no", "balance_due", "-balance_due"}
    if ordering in allowed:
        qs = qs.order_by(ordering, "id")
    else:
        qs = qs.order_by("due_date", "bill_date", "id")
    total = qs.count()
    start = (page - 1) * limit
    today = date.today()
    results = []
    for row in qs[start : start + limit]:
        balance = _quantize(Decimal(str(row.balance_due or "0")))
        status = row.status
        if row.due_date and row.due_date < today and balance > 0:
            status = "overdue"
        results.append(
            {
                "id": row.id,
                "bill_no": row.bill_no,
                "ref_no": row.bill_no or "",
                "supplier_id": row.supplier_id,
                "supplier_name": row.supplier.display_name if row.supplier else "",
                "supplier_label": row.supplier.display_name if row.supplier else "",
                "bill_date": row.bill_date.isoformat(),
                "due_date": row.due_date.isoformat() if row.due_date else None,
                "balance_due": str(balance),
                "open_balance": str(balance),
                "payment": str(balance),
                "credit_applied": "0",
                "total_amount": str(row.total),
                "currency_code": row.currency.code if row.currency_id else None,
                "currency_id": row.currency_id,
                "status": status,
            }
        )
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": results}


def _bill_tx_type(bill: Bill, balance: Decimal) -> str:
    if balance < 0 or bill.total < 0:
        return "Vendor Credit"
    return "Bill"


def _signed_bill_amount(bill: Bill) -> Decimal:
    total = _quantize(Decimal(str(bill.total or "0")))
    balance = _quantize(Decimal(str(bill.balance_due or "0")))
    if balance < 0 or total < 0:
        return -abs(total)
    return total


def _bill_category_label(bill: Bill) -> str:
    """First category/chart line label for supplier register display."""
    for line in bill.category_lines.all():
        if line.chart_account_id and line.chart_account:
            acc = line.chart_account
            return f"{acc.code} {acc.name}".strip()
        if line.category_id and line.category:
            return str(line.category.name or "").strip()
    return ""


def _expense_category_label(expense: Expense) -> str:
    for line in expense.lines.all():
        if line.chart_account_id and line.chart_account:
            acc = line.chart_account
            return f"{acc.code} {acc.name}".strip()
    return ""


def supplier_import_coverage(supplier_id: int) -> dict[str, Any]:
    """Count QuickBooks-imported documents linked to a supplier."""
    qb_bills = Bill.objects.filter(supplier_id=supplier_id, bill_no__startswith="QB-").count()
    qb_expenses = Expense.objects.filter(supplier_id=supplier_id, memo__startswith="[QB:").count()
    payment_ids = (
        BillPaymentLine.objects.filter(bill__supplier_id=supplier_id, bill_payment__memo__icontains="QuickBooks import")
        .values_list("bill_payment_id", flat=True)
        .distinct()
    )
    qb_payments = len(payment_ids)
    return {
        "qb_bills": qb_bills,
        "qb_payments": qb_payments,
        "qb_expenses": qb_expenses,
        "qb_total": qb_bills + qb_payments + qb_expenses,
    }


_GL_FINGERPRINT_RE = re.compile(r"\[QB:GL:([^\]]+)\]")


def _extract_gl_fingerprint(memo: str) -> str:
    match = _GL_FINGERPRINT_RE.search(memo or "")
    return match.group(1) if match else ""


def _row_transaction_identity_key(row: dict[str, Any]) -> str:
    """Stable display dedup key: ISO date + absolute amount (supplier scope is implicit)."""
    date_val = str(row.get("date") or "").strip()
    if not date_val:
        return ""
    try:
        amount = abs(Decimal(str(row.get("amount") or "0"))).quantize(Decimal("0.01"))
    except Exception:
        return ""
    if amount <= 0:
        return ""
    return f"{date_val}|{amount}"


def _dedupe_supplier_transaction_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Display-only dedup: GL fingerprint, then date+amount (drop Expense when Bill exists)."""
    priority = {"Bill": 3, "Vendor Credit": 3, "Bill Payment": 2, "Expense": 1}
    best: dict[str, dict[str, Any]] = {}
    passthrough: list[dict[str, Any]] = []

    for row in rows:
        fp = _extract_gl_fingerprint(str(row.get("memo") or ""))
        if not fp:
            passthrough.append(row)
            continue
        existing = best.get(fp)
        if existing is None:
            best[fp] = row
            continue
        new_pri = priority.get(str(row.get("type") or ""), 0)
        old_pri = priority.get(str(existing.get("type") or ""), 0)
        if new_pri > old_pri or (new_pri == old_pri and row.get("_sort_id", 0) > existing.get("_sort_id", 0)):
            best[fp] = row

    after_fp = passthrough + list(best.values())

    non_expenses: list[dict[str, Any]] = []
    expenses_by_identity: dict[str, list[dict[str, Any]]] = {}
    for row in after_fp:
        if str(row.get("type") or "") != "Expense":
            non_expenses.append(row)
            continue
        ident = _row_transaction_identity_key(row)
        if not ident:
            non_expenses.append(row)
            continue
        expenses_by_identity.setdefault(ident, []).append(row)

    bill_payment_identities = {
        _row_transaction_identity_key(row)
        for row in non_expenses
        if _row_transaction_identity_key(row) and str(row.get("type") or "") in {"Bill", "Vendor Credit"}
    }

    deduped_expenses: list[dict[str, Any]] = []
    for ident, group in expenses_by_identity.items():
        if ident in bill_payment_identities:
            continue
        if len(group) == 1:
            deduped_expenses.append(group[0])
            continue
        deduped_expenses.append(max(group, key=lambda item: item.get("_sort_id", 0)))

    return non_expenses + deduped_expenses


def list_supplier_transactions(
    supplier_id: int,
    *,
    page: int = 1,
    limit: int = 50,
    search: str = "",
    date_from: date | None = None,
    date_to: date | None = None,
    tx_type: str | None = None,
) -> dict[str, Any]:
    """Return bills, bill payments, and supplier-linked expenses for one vendor."""
    supplier = Supplier.objects.select_related("currency").get(pk=supplier_id)
    supplier_code = supplier.currency.code if supplier.currency_id else "EGP"
    rates = _currency_rates_map()
    today = date.today()
    rows: list[dict[str, Any]] = []
    search_text = (search or "").strip().lower()
    type_filter = (tx_type or "").strip()

    for bill in Bill.objects.filter(supplier_id=supplier_id).select_related("currency").prefetch_related(
        "category_lines__chart_account",
        "category_lines__category",
    ):
        balance = _quantize(Decimal(str(bill.balance_due or "0")))
        tx_label = _bill_tx_type(bill, balance)
        if type_filter and tx_label != type_filter:
            continue
        if date_from and bill.bill_date < date_from:
            continue
        if date_to and bill.bill_date > date_to:
            continue
        ref = bill.bill_no or str(bill.id)
        memo = bill.memo or ""
        if search_text and search_text not in ref.lower() and search_text not in memo.lower() and search_text not in tx_label.lower():
            continue
        status = bill.status
        if bill.due_date and bill.due_date < today and balance > 0:
            status = "overdue"
        signed = _signed_bill_amount(bill)
        rows.append(
            {
                "date": bill.bill_date.isoformat(),
                "type": tx_label,
                "ref": ref,
                "category_label": _bill_category_label(bill),
                "memo": memo,
                "amount": str(signed),
                "balance": str(balance),
                "status": status,
                "source_id": bill.id,
                "edit_path": f"/dashboard/accounting-team/bills/{bill.id}",
                "currency_code": bill.currency.code if bill.currency_id else "EGP",
                "currency_mismatch": bool(
                    supplier.currency_id
                    and bill.currency_id
                    and bill.currency_id != supplier.currency_id
                ),
                "running_balance_currency_code": supplier_code,
                "_sort_date": bill.bill_date,
                "_sort_id": bill.id,
                "_signed_supplier": _bill_balance_in_currency(signed, bill, supplier_code, rates_by_code=rates),
            }
        )

    payment_ids = (
        BillPaymentLine.objects.filter(bill__supplier_id=supplier_id)
        .values_list("bill_payment_id", flat=True)
        .distinct()
    )
    for payment in (
        BillPayment.objects.filter(pk__in=payment_ids)
        .select_related("currency")
        .prefetch_related("lines__bill")
    ):
        supplier_lines = [ln for ln in payment.lines.all() if ln.bill.supplier_id == supplier_id]
        if not supplier_lines:
            continue
        if type_filter and type_filter != "Bill Payment":
            continue
        if date_from and payment.payment_date < date_from:
            continue
        if date_to and payment.payment_date > date_to:
            continue
        pay_sum = Decimal("0")
        for line in supplier_lines:
            pay_sum += _quantize(Decimal(str(line.payment_amount or "0")))
        pay_sum = _quantize(pay_sum)
        ref = str(payment.id)
        memo = payment.memo or ""
        if search_text and search_text not in ref.lower() and search_text not in memo.lower() and "bill payment" not in search_text:
            continue
        pay_code = payment.currency.code if payment.currency_id else "EGP"
        from core.fx_services import convert_amount, document_rate_to_egp

        pay_rate = document_rate_to_egp(pay_code, payment.exchange_rate, rates_by_code=rates)
        signed_supplier = -convert_amount(pay_sum, pay_code, supplier_code, pay_rate, rates_by_code=rates)
        rows.append(
            {
                "date": payment.payment_date.isoformat(),
                "type": "Bill Payment",
                "ref": ref,
                "category_label": "",
                "memo": memo,
                "amount": str(-pay_sum),
                "balance": "",
                "status": "paid",
                "source_id": payment.id,
                "edit_path": "/dashboard/accounting-team/pay-bills",
                "currency_code": pay_code,
                "currency_mismatch": bool(
                    supplier.currency_id
                    and payment.currency_id
                    and payment.currency_id != supplier.currency_id
                ),
                "running_balance_currency_code": supplier_code,
                "_sort_date": payment.payment_date,
                "_sort_id": payment.id,
                "_signed_supplier": signed_supplier,
            }
        )

    for expense in Expense.objects.filter(supplier_id=supplier_id).select_related("currency").prefetch_related(
        "lines__chart_account",
    ):
        if type_filter and type_filter != "Expense":
            continue
        if date_from and expense.payment_date < date_from:
            continue
        if date_to and expense.payment_date > date_to:
            continue
        total = _quantize(Decimal(str(expense.total or "0")))
        ref = str(expense.ref_no)
        memo = expense.memo or ""
        if search_text and search_text not in ref.lower() and search_text not in memo.lower() and "expense" not in search_text:
            continue
        exp_code = expense.currency.code if expense.currency_id else "EGP"
        from core.fx_services import convert_amount, document_rate_to_egp

        exp_rate = document_rate_to_egp(exp_code, None, rates_by_code=rates)
        signed_supplier = convert_amount(total, exp_code, supplier_code, exp_rate, rates_by_code=rates)
        rows.append(
            {
                "date": expense.payment_date.isoformat(),
                "type": "Expense",
                "ref": ref,
                "category_label": _expense_category_label(expense),
                "memo": memo,
                "amount": str(total),
                "balance": "",
                "status": "recorded",
                "source_id": expense.id,
                "edit_path": f"/dashboard/accounting-team/expenses/{expense.id}",
                "currency_code": exp_code,
                "currency_mismatch": bool(
                    supplier.currency_id
                    and expense.currency_id
                    and expense.currency_id != supplier.currency_id
                ),
                "running_balance_currency_code": supplier_code,
                "_sort_date": expense.payment_date,
                "_sort_id": expense.id,
                "_signed_supplier": signed_supplier,
            }
        )

    raw_total = len(rows)
    rows = _dedupe_supplier_transaction_rows(rows)
    rows.sort(key=lambda row: (row["_sort_date"], row["_sort_id"]))
    running = Decimal("0")
    for row in rows:
        running += _quantize(Decimal(str(row.pop("_signed_supplier", "0"))))
        row["running_balance"] = str(_quantize(running))

    rows.reverse()
    for row in rows:
        row.pop("_sort_date", None)
        row.pop("_sort_id", None)

    total = len(rows)
    start = (page - 1) * limit
    page_rows = rows[start : start + limit]
    coverage = supplier_import_coverage(supplier_id)
    currency_mismatch_count = sum(1 for row in rows if row.get("currency_mismatch"))
    return {
        "supplier": {
            "id": supplier.id,
            "display_name": supplier.display_name,
            "company_name": supplier.company_name or "",
            "email": supplier.email or "",
            "phone": supplier.phone or supplier.mobile or "",
            "currency_code": supplier_code,
            "open_balance": str(calc_supplier_open_balance(supplier.id)),
            "overdue_balance": str(calc_supplier_overdue_balance(supplier.id)),
        },
        "import_coverage": coverage,
        "currency_mismatch_count": currency_mismatch_count,
        "import_hint": (
            "Fewer transactions than your QuickBooks export? Re-import the Transaction List "
            "with linked documents enabled, or check supplier name matches display name."
            if total < 15 and coverage["qb_total"] > 0
            else (
                f"{currency_mismatch_count} transaction(s) use a different currency than supplier "
                f"({supplier_code}). Run repair_supplier_foreign_documents."
                if currency_mismatch_count
                else ""
            )
        ),
        "count": total,
        "raw_count": raw_total,
        "page": page,
        "limit": limit,
        "total_pages": max((total + limit - 1) // limit, 1),
        "results": page_rows,
    }


def pay_bills_summary(*, supplier_id: int | None = None) -> dict[str, Any]:
    qs = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL])
    if supplier_id:
        qs = qs.filter(supplier_id=supplier_id)
    agg = qs.aggregate(total_due=Sum("balance_due"))
    return {
        "open_bill_count": qs.count(),
        "total_due": str(_quantize(Decimal(str(agg["total_due"] or "0")))),
    }


def _rollup_amounts_to_egp(totals: dict[str, Decimal]) -> Decimal:
    """Convert per-currency totals to EGP using configured rates."""
    rolled = Decimal("0")
    for code, amount in totals.items():
        cur = Currency.objects.filter(code__iexact=code, is_active=True).first()
        rate = Decimal(str(cur.conversion_rate_to_egp)) if cur else Decimal("1")
        rolled += _quantize(amount * rate)
    return _quantize(rolled)


def _aggregate_bills_by_currency_egp(qs) -> dict[str, Any]:
    """Aggregate bill queryset totals by native currency and EGP using per-bill exchange rates."""
    by_currency: dict[str, Decimal] = {}
    egp_total = Decimal("0")
    count = 0
    rates = _currency_rates_map()
    for bill in qs.select_related("currency"):
        count += 1
        code = bill.currency.code if bill.currency_id else "EGP"
        value = _quantize(Decimal(str(bill.balance_due or "0")))
        by_currency[code] = by_currency.get(code, Decimal("0")) + value
        egp_total += _bill_amount_to_egp(value, bill, rates_by_code=rates)
    return {
        "by_currency": {code: str(amt) for code, amt in sorted(by_currency.items())},
        "count": count,
        "egp_total": str(_quantize(egp_total)),
    }


def _bill_payment_to_egp_for_banner(
    payment: BillPayment,
    *,
    rates_by_code: dict[str, Decimal],
) -> Decimal:
    """Convert a bill payment total to EGP for the supplier paid banner."""
    from core.fx_services import amount_to_egp, document_rate_to_egp
    from core.supplier_foreign_document_services import (
        is_foreign_currency_supplier,
        resolve_foreign_document_amount,
    )

    value = _quantize(Decimal(str(payment.total_amount or "0")))
    pay_code = payment.currency.code if payment.currency_id else "EGP"
    first_line = payment.lines.select_related("bill__supplier").first()
    supplier = first_line.bill.supplier if first_line and first_line.bill_id else None
    supplier_code = supplier.currency.code if supplier and supplier.currency_id else "EGP"
    if (
        supplier
        and is_foreign_currency_supplier(supplier)
        and pay_code.upper() == supplier_code.upper()
    ):
        rate = document_rate_to_egp(pay_code, payment.exchange_rate, rates_by_code=rates_by_code)
        return amount_to_egp(value, pay_code, rate)
    if (
        supplier
        and is_foreign_currency_supplier(supplier)
        and pay_code.upper() != supplier_code.upper()
    ):
        lookup = resolve_foreign_document_amount(
            supplier,
            entry_date=payment.payment_date,
            ledger_amount_egp=value,
            tx_type="Bill Payment",
        )
        if lookup and lookup.foreign_amount is not None and lookup.exchange_rate:
            if pay_code.upper() != (supplier.currency.code or "").upper():
                return _quantize(abs(lookup.foreign_amount) * lookup.exchange_rate)
            rate = document_rate_to_egp(lookup.currency_code, lookup.exchange_rate, rates_by_code=rates_by_code)
            return amount_to_egp(lookup.foreign_amount, lookup.currency_code, rate)
    rate = document_rate_to_egp(pay_code, payment.exchange_rate, rates_by_code=rates_by_code)
    return amount_to_egp(value, pay_code, rate)


def _aggregate_bill_payments_to_egp(qs) -> dict[str, Any]:
    """Aggregate supplier bill payments by payment document (QB counts cheques, not FIFO lines)."""
    by_currency: dict[str, Decimal] = {}
    egp_total = Decimal("0")
    count = 0
    rates = _currency_rates_map()
    seen_fingerprints: set[str] = set()
    for payment in qs.select_related("currency").prefetch_related("lines__bill__supplier"):
        if not payment.lines.exists():
            continue
        memo = payment.memo or ""
        fingerprint = ""
        if "[QB:GL:" in memo:
            start = memo.find("[QB:GL:")
            end = memo.find("]", start)
            if end > start:
                fingerprint = memo[start : end + 1]
        if fingerprint and fingerprint in seen_fingerprints:
            continue
        if fingerprint:
            seen_fingerprints.add(fingerprint)
        count += 1
        value = _quantize(Decimal(str(payment.total_amount or "0")))
        code = payment.currency.code if payment.currency_id else "EGP"
        by_currency[code] = by_currency.get(code, Decimal("0")) + value
        egp_total += _bill_payment_to_egp_for_banner(payment, rates_by_code=rates)
    return {
        "by_currency": {code: str(amt) for code, amt in sorted(by_currency.items())},
        "count": count,
        "egp_total": str(_quantize(egp_total)),
    }


def _aggregate_payment_lines_to_egp(qs, *, count_lines: bool = False) -> dict[str, Any]:
    """Aggregate bill payment line amounts by payment currency and EGP."""
    from core.fx_services import amount_to_egp, document_rate_to_egp

    by_currency: dict[str, Decimal] = {}
    egp_total = Decimal("0")
    line_count = 0
    rates = _currency_rates_map()
    paid_payment_ids: set[int] = set()
    for line in qs.select_related("bill_payment__currency", "bill__supplier"):
        payment = line.bill_payment
        paid_payment_ids.add(payment.id)
        line_count += 1
        value = _quantize(Decimal(str(line.payment_amount or "0")))
        egp_value = _bill_payment_line_to_egp_for_banner(line, payment, value, rates_by_code=rates)
        code = payment.currency.code if payment.currency_id else "EGP"
        by_currency[code] = by_currency.get(code, Decimal("0")) + value
        egp_total += egp_value
    return {
        "by_currency": {code: str(amt) for code, amt in sorted(by_currency.items())},
        "count": line_count if count_lines else len(paid_payment_ids),
        "egp_total": str(_quantize(egp_total)),
    }


def _bill_payment_line_to_egp_for_banner(
    line: BillPaymentLine,
    payment: BillPayment,
    value: Decimal,
    *,
    rates_by_code: dict[str, Decimal],
) -> Decimal:
    """Convert a payment line to EGP for the supplier banner (FX-aware for foreign vendors)."""
    from core.fx_services import amount_to_egp, document_rate_to_egp
    from core.supplier_foreign_document_services import (
        is_foreign_currency_supplier,
        resolve_foreign_document_amount,
    )

    supplier = line.bill.supplier if line.bill_id else None
    pay_code = payment.currency.code if payment.currency_id else "EGP"
    supplier_code = supplier.currency.code if supplier and supplier.currency_id else "EGP"
    if (
        supplier
        and is_foreign_currency_supplier(supplier)
        and pay_code.upper() != supplier_code.upper()
    ):
        lookup = resolve_foreign_document_amount(
            supplier,
            entry_date=payment.payment_date,
            ledger_amount_egp=value,
            tx_type="Bill Payment",
        )
        if lookup and lookup.foreign_amount is not None and lookup.exchange_rate:
            if pay_code.upper() != (supplier.currency.code or "").upper():
                return _quantize(abs(lookup.foreign_amount) * lookup.exchange_rate)
            rate = document_rate_to_egp(lookup.currency_code, lookup.exchange_rate, rates_by_code=rates_by_code)
            return amount_to_egp(lookup.foreign_amount, lookup.currency_code, rate)
    rate = document_rate_to_egp(pay_code, payment.exchange_rate, rates_by_code=rates_by_code)
    return amount_to_egp(value, pay_code, rate)


def _aggregate_supplier_expenses_paid_to_egp(qs) -> dict[str, Any]:
    """Aggregate supplier-linked expenses paid in the banner window."""
    from core.fx_services import amount_to_egp, document_rate_to_egp
    from core.supplier_foreign_document_services import (
        is_foreign_currency_supplier,
        resolve_foreign_document_amount,
    )

    by_currency: dict[str, Decimal] = {}
    egp_total = Decimal("0")
    count = 0
    rates = _currency_rates_map()
    for expense in qs.select_related("currency", "supplier"):
        if not expense.supplier_id:
            continue
        count += 1
        supplier = expense.supplier
        value = _quantize(Decimal(str(expense.total or "0")))
        exp_code = expense.currency.code if expense.currency_id else "EGP"
        supplier_code = supplier.currency.code if supplier.currency_id else "EGP"
        egp_value = value
        if (
            is_foreign_currency_supplier(supplier)
            and exp_code.upper() != supplier_code.upper()
        ):
            lookup = resolve_foreign_document_amount(
                supplier,
                entry_date=expense.payment_date,
                ledger_amount_egp=value,
                tx_type="Expense",
            )
            if lookup and lookup.foreign_amount is not None:
                home_rate = Decimal(str(supplier.currency.conversion_rate_to_egp or "1"))
                egp_value = _quantize(abs(lookup.foreign_amount) * home_rate)
                exp_code = lookup.currency_code
            else:
                rate = document_rate_to_egp(exp_code, None, rates_by_code=rates)
                egp_value = amount_to_egp(value, exp_code, rate)
        else:
            rate = document_rate_to_egp(exp_code, None, rates_by_code=rates)
            egp_value = amount_to_egp(value, exp_code, rate)
        by_currency[exp_code] = by_currency.get(exp_code, Decimal("0")) + value
        egp_total += egp_value
    return {
        "by_currency": {code: str(amt) for code, amt in sorted(by_currency.items())},
        "count": count,
        "egp_total": str(_quantize(egp_total)),
    }


def _merge_paid_banner_blocks(*blocks: dict[str, Any]) -> dict[str, Any]:
    """Merge bill-payment and expense paid buckets for the supplier hub banner."""
    by_currency: dict[str, Decimal] = {}
    egp_total = Decimal("0")
    count = 0
    for block in blocks:
        count += int(block.get("count") or 0)
        egp_total += Decimal(str(block.get("egp_total") or "0"))
        for code, raw in (block.get("by_currency") or {}).items():
            by_currency[code] = by_currency.get(code, Decimal("0")) + Decimal(str(raw or "0"))
    return {
        "by_currency": {code: str(_quantize(amt)) for code, amt in sorted(by_currency.items())},
        "count": count,
        "egp_total": str(_quantize(egp_total)),
    }


def _aggregate_paid_last_30_to_egp(*, cutoff: date) -> dict[str, Any]:
    """QuickBooks-style paid bucket: distinct supplier bill payments in last 30 days (no expenses)."""
    payment_ids = (
        BillPaymentLine.objects.filter(bill_payment__payment_date__gte=cutoff)
        .values_list("bill_payment_id", flat=True)
        .distinct()
    )
    payments_qs = BillPayment.objects.filter(pk__in=payment_ids, payment_date__gte=cutoff)
    return _aggregate_bill_payments_to_egp(payments_qs)


def _supplier_open_balances_reconciliation_egp(*, rates: dict[str, Decimal]) -> Decimal:
    """Sum active supplier open balances converted to EGP for banner reconciliation."""
    from core.fx_services import amount_to_egp, document_rate_to_egp

    total = Decimal("0")
    for supplier in Supplier.objects.filter(is_active=True).select_related("currency"):
        balance = calc_supplier_open_balance(supplier.id)
        code = supplier.currency.code if supplier.currency_id else "EGP"
        rate = document_rate_to_egp(code, None, rates_by_code=rates)
        total += amount_to_egp(balance, code, rate)
    return _quantize(total)


def _rollup_supplier_ap_summary(*, rates: dict[str, Decimal], today: date) -> dict[str, Any]:
    """Roll up AP buckets per supplier (same FX path as list open balances) then to EGP."""
    from core.fx_services import amount_to_egp, document_rate_to_egp

    overdue_by: dict[str, Decimal] = {}
    open_by: dict[str, Decimal] = {}
    credits_by: dict[str, Decimal] = {}
    overdue_egp = open_egp = credits_egp = net_egp = Decimal("0")
    overdue_egp_native = open_egp_native = Decimal("0")
    overdue_count = open_count = credit_count = 0

    for supplier in Supplier.objects.filter(is_active=True).select_related("currency"):
        supplier_code = supplier.currency.code if supplier.currency_id else "EGP"
        supplier_rate = document_rate_to_egp(supplier_code, None, rates_by_code=rates)
        supplier_net = Decimal("0")

        for bill in Bill.objects.filter(
            supplier_id=supplier.id,
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        ).exclude(balance_due=0).select_related("currency"):
            balance = _quantize(Decimal(str(bill.balance_due or "0")))
            in_supplier = _bill_balance_in_currency(balance, bill, supplier_code, rates_by_code=rates)
            supplier_net += in_supplier

            bill_egp = _bill_amount_to_egp(balance, bill, rates_by_code=rates)
            bill_code = bill.currency.code if bill.currency_id else "EGP"

            if balance > 0:
                open_by[bill_code] = open_by.get(bill_code, Decimal("0")) + balance
                open_egp += bill_egp
                if bill_code == "EGP":
                    open_egp_native += bill_egp
                open_count += 1
                if bill.due_date and bill.due_date < today:
                    overdue_by[bill_code] = overdue_by.get(bill_code, Decimal("0")) + balance
                    overdue_egp += bill_egp
                    if bill_code == "EGP":
                        overdue_egp_native += bill_egp
                    overdue_count += 1
            elif balance < 0:
                credits_by[bill_code] = credits_by.get(bill_code, Decimal("0")) + balance
                credits_egp += bill_egp
                credit_count += 1

        net_egp += amount_to_egp(_quantize(supplier_net), supplier_code, supplier_rate)

    bills_owed_egp = _quantize(overdue_egp + open_egp)
    bills_owed_egp_native = _quantize(overdue_egp_native + open_egp_native)

    def _block(by_currency: dict[str, Decimal], count: int, egp_total: Decimal) -> dict[str, Any]:
        return {
            "by_currency": {code: str(amt) for code, amt in sorted(by_currency.items())},
            "count": count,
            "egp_total": str(_quantize(egp_total)),
        }

    return {
        "overdue": _block(overdue_by, overdue_count, overdue_egp),
        "open_bills": _block(open_by, open_count, open_egp),
        "vendor_credits": _block(credits_by, credit_count, credits_egp),
        "bills_owed_egp": bills_owed_egp,
        "bills_owed_egp_native": bills_owed_egp_native,
        "net_ap_egp": _quantize(net_egp),
        "vendor_credits_egp": str(_quantize(credits_egp)),
    }


def suppliers_dashboard_summary() -> dict[str, Any]:
    """QuickBooks-style supplier hub totals (amounts owed, credits separate, 30-day paid)."""
    today = date.today()
    cutoff_30 = today - timedelta(days=30)
    rates = _currency_rates_map()

    ap_rollup = _rollup_supplier_ap_summary(rates=rates, today=today)
    overdue_block = ap_rollup["overdue"]
    open_bills_block = ap_rollup["open_bills"]
    vendor_credits_block = ap_rollup["vendor_credits"]
    bills_owed_egp = ap_rollup["bills_owed_egp"]
    bills_owed_egp_native = ap_rollup.get("bills_owed_egp_native", bills_owed_egp)
    egp_native_qs = Bill.objects.filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
        currency__code="EGP",
    )
    egp_native_direct = _quantize(Decimal(str(egp_native_qs.aggregate(total=Sum("balance_due"))["total"] or "0")))
    bills_owed_egp_native = egp_native_direct
    net_ap_egp = _supplier_open_balances_reconciliation_egp(rates=rates)
    combined_unpaid_count = overdue_block["count"] + open_bills_block["count"]
    egp_open_bill_count = Bill.objects.filter(
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
        currency__code="EGP",
    ).count()

    paid_block = _aggregate_paid_last_30_to_egp(cutoff=cutoff_30)

    import_surplus_warning = vendor_credits_block["count"] > 50 and bills_owed_egp == 0
    vendors_with_open_balance = (
        Bill.objects.filter(
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        )
        .values("supplier_id")
        .distinct()
        .count()
    )

    return {
        "display_currency": "EGP",
        "open_balance_total": {
            "by_currency": {},
            "count": combined_unpaid_count,
            "egp_total": str(bills_owed_egp_native),
            "egp_all_currencies_total": str(bills_owed_egp),
        },
        "vendor_credits": vendor_credits_block,
        "import_surplus_warning": import_surplus_warning,
        "reconciliation": {
            "supplier_open_balances_egp": str(net_ap_egp),
            "bills_owed_egp": str(bills_owed_egp),
            "vendor_credits_egp": ap_rollup["vendor_credits_egp"],
        },
        "unbilled": {
            "by_currency": {},
            "count": 0,
            "egp_total": "0.00",
            "label": "0 purchase orders",
        },
        "unpaid": {
            "overdue": overdue_block,
            "open_bills": open_bills_block,
            "combined_egp_total": str(bills_owed_egp_native),
            "combined_egp_all_currencies": str(bills_owed_egp),
            "combined_count": combined_unpaid_count,
            "egp_open_bill_count": egp_open_bill_count,
        },
        "paid_last_30": paid_block,
        "vendors_with_open_balance": vendors_with_open_balance,
    }


@transaction.atomic
def create_bill_payment(payload: dict[str, Any], user, *, post_to_register: bool = True) -> dict[str, Any]:
    payment_account = BankAccount.objects.select_related("currency").get(pk=payload["payment_account_id"])
    currency = Currency.objects.get(pk=payload["currency_id"])
    if payment_account.currency_id != currency.id:
        raise ValueError(
            f"Payment account currency ({payment_account.currency.code}) "
            f"must match payment currency ({currency.code})."
        )
    lines_payload = payload.get("lines") or []
    total_amount = Decimal("0")
    for row in lines_payload:
        total_amount += _quantize(Decimal(str(row.get("payment_amount") or "0")))
    if total_amount <= 0:
        raise ValueError("Total payment amount must be greater than zero.")
    payment = BillPayment.objects.create(
        payment_account=payment_account,
        payment_date=payload["payment_date"],
        currency=currency,
        exchange_rate=payload.get("exchange_rate"),
        total_amount=total_amount,
        memo=(payload.get("memo") or "")[:5000],
        created_by=user,
    )
    for row in lines_payload:
        bill = Bill.objects.select_for_update().select_related("currency").get(pk=row["bill_id"])
        if bill.currency_id != currency.id:
            raise ValueError(
                f"Bill {bill.bill_no or bill.id} currency ({bill.currency.code}) "
                f"must match payment currency ({currency.code})."
            )
        if bill.status == Bill.STATUS_PAID:
            raise ValueError(f"Bill {bill.bill_no or bill.id} is already paid.")
        credit = _quantize(Decimal(str(row.get("credit_applied") or "0")))
        pay_amt = _quantize(Decimal(str(row.get("payment_amount") or "0")))
        applied = _quantize(credit + pay_amt)
        if applied <= 0:
            raise ValueError("Each payment line must apply a positive amount.")
        if applied > bill.balance_due:
            raise ValueError(f"Payment exceeds balance due on bill {bill.bill_no or bill.id}.")
        BillPaymentLine.objects.create(
            bill_payment=payment,
            bill=bill,
            credit_applied=credit,
            payment_amount=pay_amt,
        )
        bill.balance_due = _quantize(bill.balance_due - applied)
        if bill.balance_due <= JE_TOLERANCE:
            bill.balance_due = Decimal("0")
            bill.status = Bill.STATUS_PAID
        else:
            bill.status = Bill.STATUS_PARTIAL
        bill.save(update_fields=["balance_due", "status", "updated_at"])
    if post_to_register:
        post_bill_payment_to_register(payment, user)
    return serialize_bill_payment(
        BillPayment.objects.select_related("payment_account", "currency").prefetch_related("lines__bill").get(
            pk=payment.id
        )
    )


@transaction.atomic
def void_bill_payment(payment_id: int, user) -> dict[str, Any]:
    """Remove a bill payment, its register rows, and recalculate affected bill balances."""
    del user
    from core.gl_backfill_repair_services import _delete_bill_payment_and_register

    payment = BillPayment.objects.select_for_update().get(pk=payment_id)
    _delete_bill_payment_and_register(payment)
    return {"voided": True, "payment_id": payment_id}


@transaction.atomic
def void_register_bill_payments(bill_id: int, user) -> dict[str, Any]:
    """Void all payments linked to a register-origin bill (RM- / Register Manual supplier)."""
    del user
    from core.gl_backfill_repair_services import _delete_bill_payment_and_register
    from core.register_manual_services import REGISTER_MISC_SUPPLIER_NAME

    bill = Bill.objects.select_for_update().select_related("supplier").get(pk=bill_id)
    bill_no = (bill.bill_no or "").strip()
    supplier_name = (bill.supplier.display_name or "").strip() if bill.supplier_id else ""
    if supplier_name != REGISTER_MISC_SUPPLIER_NAME and not bill_no.startswith("RM-"):
        raise ValueError("Only register manual bills can be voided via this action.")
    payment_ids = list(
        BillPaymentLine.objects.filter(bill_id=bill.id)
        .values_list("bill_payment_id", flat=True)
        .distinct()
    )
    payments = list(BillPayment.objects.filter(pk__in=payment_ids).select_for_update().order_by("id"))
    if not payments:
        raise ValueError("No payments to void on this bill.")
    for payment in payments:
        _delete_bill_payment_and_register(payment)
    bill.refresh_from_db()
    return serialize_bill(bill)


def create_vendor_credit_bill(
    *,
    supplier: Supplier,
    bill_date: date,
    amount: Decimal,
    currency_id: int,
    bill_no: str,
    memo: str,
    chart_account_id: int | None,
    user,
    due_date: date | None = None,
    exchange_rate: Decimal | None = None,
) -> Bill:
    """Create an open vendor credit bill (negative balance_due)."""
    credit_total = _quantize(amount)
    if credit_total >= 0:
        raise ValueError("Vendor credit amount must be negative.")
    line_amount = credit_total
    cat_lines = [
        {
            "chart_account_id": chart_account_id,
            "description": memo or "Vendor credit",
            "amount": line_amount,
            "tax_rate_id": None,
        }
    ]
    totals = compute_bill_totals(cat_lines, [], amounts_are=Bill.AMOUNTS_EXCLUSIVE)
    bill = Bill.objects.create(
        supplier=supplier,
        bill_no=bill_no[:50],
        bill_date=bill_date,
        due_date=due_date or bill_date,
        mailing_address=build_supplier_mailing_address(supplier),
        currency_id=currency_id,
        exchange_rate=exchange_rate,
        memo=(memo or "")[:5000],
        status=Bill.STATUS_OPEN,
        subtotal=totals["subtotal"],
        tax_total=totals["tax_total"],
        total=totals["total"],
        balance_due=totals["total"],
        created_by=user,
    )
    _sync_bill_category_lines(bill, cat_lines, Bill.AMOUNTS_EXCLUSIVE)
    return bill


def _is_deposit_import_bill(bill: Bill) -> bool:
    """True when bill was created from a QuickBooks Transaction List Deposit row."""
    bill_no = bill.bill_no or ""
    if "-DEP-" in bill_no:
        return True
    return "deposit:" in (bill.memo or "").lower()


@transaction.atomic
def apply_vendor_credits_fifo(*, supplier_id: int | None = None) -> dict[str, Any]:
    """Net vendor credits against open bills FIFO; close orphan deposit credits like QuickBooks."""
    applied = Decimal("0")
    application_count = 0
    deposit_credits_closed = 0

    base_qs = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL])
    if supplier_id:
        base_qs = base_qs.filter(supplier_id=supplier_id)

    supplier_ids = list(base_qs.values_list("supplier_id", flat=True).distinct())

    for sid in supplier_ids:
        if not sid:
            continue
        currency_ids = list(
            base_qs.filter(supplier_id=sid).values_list("currency_id", flat=True).distinct()
        )
        for cid in currency_ids:
            positive = list(
                Bill.objects.filter(
                    supplier_id=sid,
                    currency_id=cid,
                    status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                    balance_due__gt=0,
                )
                .select_for_update()
                .order_by("bill_date", "id")
            )
            credits = list(
                Bill.objects.filter(
                    supplier_id=sid,
                    currency_id=cid,
                    status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                    balance_due__lt=0,
                )
                .select_for_update()
                .order_by("bill_date", "id")
            )

            for credit in credits:
                credit_remaining = abs(_quantize(credit.balance_due))
                for bill in positive:
                    if credit_remaining <= 0:
                        break
                    bill.refresh_from_db()
                    if bill.balance_due <= 0:
                        continue
                    apply_amt = min(credit_remaining, bill.balance_due)
                    if apply_amt <= 0:
                        continue
                    bill.balance_due = _quantize(bill.balance_due - apply_amt)
                    bill.status = Bill.STATUS_PAID if bill.balance_due <= 0 else Bill.STATUS_PARTIAL
                    bill.save(update_fields=["balance_due", "status", "updated_at"])
                    credit.balance_due = _quantize(credit.balance_due + apply_amt)
                    credit_remaining -= apply_amt
                    applied += apply_amt
                    application_count += 1

                credit.refresh_from_db()
                if credit.balance_due >= 0:
                    credit.status = Bill.STATUS_PAID
                    credit.balance_due = Decimal("0")
                    credit.save(update_fields=["balance_due", "status", "updated_at"])
                    continue

                if _is_deposit_import_bill(credit):
                    has_positive = Bill.objects.filter(
                        supplier_id=sid,
                        currency_id=cid,
                        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                        balance_due__gt=0,
                    ).exists()
                    if not has_positive:
                        credit.status = Bill.STATUS_PAID
                        credit.balance_due = Decimal("0")
                        credit.save(update_fields=["balance_due", "status", "updated_at"])
                        deposit_credits_closed += 1

    return {
        "amount_applied": str(_quantize(applied)),
        "application_count": application_count,
        "deposit_credits_closed": deposit_credits_closed,
    }


def _resolve_open_bill_for_payment(
    *,
    supplier_id: int,
    currency_id: int,
    bill_ref: str,
) -> Bill | None:
    """Try to match an open bill by QuickBooks payment number before FIFO."""
    ref = re.sub(r"[^a-zA-Z0-9]+", "", (bill_ref or "").strip())
    if not ref:
        return None
    base_qs = Bill.objects.filter(
        supplier_id=supplier_id,
        currency_id=currency_id,
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
    )
    exact = base_qs.filter(bill_no__icontains=ref).order_by("bill_date", "id").first()
    if exact:
        return exact
    return base_qs.filter(bill_no__icontains=ref[:8]).order_by("bill_date", "id").first()


def _score_bill_for_deferred_payment(
    bill: Bill,
    *,
    pay_amount: Decimal,
    memo: str,
    bill_ref: str,
) -> tuple[int, date, int]:
    """Lower score = higher priority: exact amount, memo, ref, then FIFO."""
    if bill.balance_due == pay_amount:
        return (0, bill.bill_date or date.min, bill.id)
    memo_l = (memo or "").strip().lower()
    if memo_l and memo_l in (bill.memo or "").lower():
        return (1, bill.bill_date or date.min, bill.id)
    ref = (bill_ref or "").strip()
    if ref and ref in (bill.bill_no or ""):
        return (2, bill.bill_date or date.min, bill.id)
    return (3, bill.bill_date or date.min, bill.id)


def _open_bills_for_payment(
    *,
    supplier_id: int,
    currency_id: int,
    bill_ref: str,
    pay_amount: Decimal | None = None,
    memo: str = "",
    deferred_match: bool = False,
    target_bill_id: int | None = None,
    payment_date: date | None = None,
) -> list[Bill]:
    """Load open bills for payment allocation; deferred adjacent-pair uses target_bill_id only."""
    if target_bill_id is not None:
        bill = (
            Bill.objects.filter(
                pk=target_bill_id,
                supplier_id=supplier_id,
                status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
                balance_due__gt=0,
            )
            .select_for_update()
            .first()
        )
        return [bill] if bill else []

    open_bills_qs = Bill.objects.filter(
        supplier_id=supplier_id,
        currency_id=currency_id,
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
        balance_due__gt=0,
    ).order_by("bill_date", "id")
    open_bills = list(open_bills_qs.select_for_update())
    if payment_date is not None:
        open_bills = [
            bill
            for bill in open_bills
            if not getattr(bill, "bill_date", None) or getattr(bill, "bill_date", None) <= payment_date
        ]
    if deferred_match and pay_amount is not None:
        exact = [bill for bill in open_bills if bill.balance_due == pay_amount]
        if exact:
            return exact
        memo_l = (memo or "").strip().lower()
        if memo_l:
            memo_matches = [bill for bill in open_bills if memo_l in (bill.memo or "").lower()]
            if memo_matches:
                return memo_matches
        ref = (bill_ref or "").strip()
        if ref:
            ref_matches = [bill for bill in open_bills if ref in (bill.bill_no or "")]
            if ref_matches:
                return ref_matches
        return []
    targeted = _resolve_open_bill_for_payment(
        supplier_id=supplier_id,
        currency_id=currency_id,
        bill_ref=bill_ref,
    )
    if targeted and targeted.id not in {bill.id for bill in open_bills}:
        targeted = None
    if targeted:
        open_bills = [targeted] + [bill for bill in open_bills if bill.id != targeted.id]
    return open_bills


def import_bill_payment_from_qb(
    *,
    supplier: Supplier,
    payment_date: date,
    signed_amount: Decimal,
    payment_account_id: int,
    currency_id: int,
    bill_no: str,
    memo: str,
    idempotency_key: str,
    user,
    allow_surplus_vendor_credit: bool = True,
    import_mode: bool = False,
    payment_account_label: str = "",
    deferred_match: bool = False,
    target_bill_id: int | None = None,
    post_to_register: bool = True,
) -> dict[str, Any]:
    """Apply QuickBooks bill payment with FIFO allocation; optional surplus vendor credit."""
    pay_amount = _quantize(abs(signed_amount))
    if pay_amount <= 0:
        return {"payment_created": False, "reason": "zero_amount"}

    marker = f"QuickBooks import: {idempotency_key}"
    if BillPayment.objects.filter(memo__icontains=idempotency_key).exists():
        return {"payment_created": False, "reason": "duplicate"}

    currency_id_used = currency_id
    payment_account_id_used = payment_account_id
    currency_fallback_used = False

    open_bills = _open_bills_for_payment(
        supplier_id=supplier.id,
        currency_id=currency_id_used,
        bill_ref=bill_no,
        pay_amount=pay_amount,
        memo=memo,
        deferred_match=deferred_match,
        target_bill_id=target_bill_id,
        payment_date=payment_date,
    )

    if (
        not open_bills
        and import_mode
        and not deferred_match
        and supplier.currency_id
        and supplier.currency_id != currency_id
    ):
        has_supplier_currency_bills = Bill.objects.filter(
            supplier_id=supplier.id,
            currency_id=supplier.currency_id,
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        ).exists()
        if has_supplier_currency_bills:
            from core.import_services.account_resolve import resolve_bank_in_supplier_currency

            fallback_bank = resolve_bank_in_supplier_currency(supplier.currency_id, payment_account_label)
            if fallback_bank:
                currency_id_used = supplier.currency_id
                payment_account_id_used = fallback_bank.id
                currency_fallback_used = True
                open_bills = _open_bills_for_payment(
                    supplier_id=supplier.id,
                    currency_id=currency_id_used,
                    bill_ref=bill_no,
                    pay_amount=pay_amount,
                    memo=memo,
                    deferred_match=deferred_match,
                    target_bill_id=target_bill_id,
                    payment_date=payment_date,
                )

    if not open_bills:
        return {
            "payment_created": False,
            "reason": "no_open_bills",
            "surplus_skipped": str(pay_amount),
            "payment": None,
            "currency_fallback_used": currency_fallback_used,
            "deferred": import_mode and not deferred_match,
        }

    lines: list[dict[str, Any]] = []
    remaining = pay_amount
    for bill in open_bills:
        if remaining <= 0:
            break
        if bill.currency_id != currency_id_used:
            continue
        apply_amt = min(remaining, bill.balance_due)
        if apply_amt <= 0:
            continue
        lines.append({"bill_id": bill.id, "payment_amount": str(apply_amt), "credit_applied": "0"})
        remaining = _quantize(remaining - apply_amt)
        if deferred_match or target_bill_id is not None:
            break

    result = None
    payment_created = False
    if lines:
        result = create_bill_payment(
            {
                "payment_account_id": payment_account_id_used,
                "payment_date": payment_date,
                "currency_id": currency_id_used,
                "memo": marker,
                "lines": lines,
            },
            user,
            post_to_register=post_to_register,
        )
        payment_created = True

    surplus_skipped = Decimal("0")
    if remaining > 0:
        if allow_surplus_vendor_credit:
            from core.import_services.account_resolve import resolve_split_account

            equity_account, _ = resolve_split_account("Opening balance equity")
            credit_key = f"{idempotency_key}-CR"
            if not Bill.objects.filter(bill_no=credit_key[:50]).exists():
                create_vendor_credit_bill(
                    supplier=supplier,
                    bill_date=payment_date,
                    amount=-remaining,
                    currency_id=currency_id_used,
                    bill_no=credit_key[:50],
                    memo=f"{marker} (vendor credit)",
                    chart_account_id=equity_account.id if equity_account else None,
                    user=user,
                )
        else:
            surplus_skipped = remaining
            if not payment_created:
                return {
                    "payment_created": False,
                    "reason": "no_open_bills",
                    "surplus_skipped": str(surplus_skipped),
                    "payment": None,
                    "currency_fallback_used": currency_fallback_used,
                }

    return {
        "payment_created": payment_created,
        "payment": result,
        "surplus_skipped": str(surplus_skipped) if surplus_skipped > 0 else None,
        "reason": "surplus_skipped" if surplus_skipped > 0 and payment_created else None,
        "currency_fallback_used": currency_fallback_used,
        "currency_id_used": currency_id_used,
        "payment_account_id_used": payment_account_id_used,
    }


def apply_deferred_bill_payment_from_qb(
    *,
    supplier: Supplier,
    payment_date: date,
    signed_amount: Decimal,
    payment_account_id: int,
    currency_id: int,
    bill_no: str,
    memo: str,
    idempotency_key: str,
    user,
    payment_account_label: str = "",
    target_bill_id: int | None = None,
) -> dict[str, Any]:
    """Apply a deferred QuickBooks payment to the adjacent paired bill only."""
    return import_bill_payment_from_qb(
        supplier=supplier,
        payment_date=payment_date,
        signed_amount=signed_amount,
        payment_account_id=payment_account_id,
        currency_id=currency_id,
        bill_no=bill_no,
        memo=memo,
        idempotency_key=idempotency_key,
        user=user,
        allow_surplus_vendor_credit=False,
        import_mode=True,
        payment_account_label=payment_account_label,
        deferred_match=True,
        target_bill_id=target_bill_id,
    )


def list_suppliers(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = Supplier.objects.select_related("currency", "payment_term", "updated_by").order_by("display_name")
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(display_name__icontains=search)
            | Q(company_name__icontains=search)
            | Q(email__icontains=search)
            | Q(phone__icontains=search)
        )
    if filters.get("is_active") in ("true", "false"):
        qs = qs.filter(is_active=(filters["is_active"] == "true"))
    ordering = filters.get("ordering") or "display_name"
    allowed = {
        "display_name",
        "-display_name",
        "company_name",
        "-company_name",
        "email",
        "-email",
        "open_balance",
        "-open_balance",
    }
    if ordering in allowed and ordering not in {"open_balance", "-open_balance"}:
        qs = qs.order_by(ordering, "id")
        total = qs.count()
        start = (page - 1) * limit
        rows = [serialize_supplier(row) for row in qs[start : start + limit]]
    elif ordering in {"open_balance", "-open_balance"}:
        all_rows = list(qs)
        reverse = ordering.startswith("-")
        scored = [(row, supplier_display_open_balance(row)) for row in all_rows]
        scored.sort(key=lambda item: (item[1], item[0].display_name), reverse=reverse)
        total = len(scored)
        start = (page - 1) * limit
        page_rows = scored[start : start + limit]
        rows = [serialize_supplier(row, include_balance=True) for row, _balance in page_rows]
    else:
        total = qs.count()
        start = (page - 1) * limit
        rows = [serialize_supplier(row) for row in qs[start : start + limit]]
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": rows}


def get_supplier(supplier_id: int) -> dict[str, Any]:
    row = Supplier.objects.select_related("currency", "payment_term", "updated_by").get(pk=supplier_id)
    data = serialize_supplier(row)
    data["attachments"] = [
        {
            "id": att.id,
            "original_name": att.original_name,
            "size_bytes": att.size_bytes,
            "url": att.file.url if att.file else "",
            "uploaded_at": att.uploaded_at.isoformat(),
        }
        for att in row.attachments.all()
    ]
    return data


@transaction.atomic
def create_supplier(payload: dict[str, Any], user) -> dict[str, Any]:
    row = Supplier.objects.create(
        currency_id=payload["currency_id"],
        currency_locked=payload.get("currency_locked", False),
        title=(payload.get("title") or "")[:50],
        first_name=(payload.get("first_name") or "")[:100],
        middle_name=(payload.get("middle_name") or "")[:100],
        last_name=(payload.get("last_name") or "")[:100],
        suffix=(payload.get("suffix") or "")[:50],
        display_name=payload["display_name"][:255],
        company_name=(payload.get("company_name") or "")[:255],
        email=(payload.get("email") or "")[:254],
        phone=(payload.get("phone") or "")[:50],
        mobile=(payload.get("mobile") or "")[:50],
        fax=(payload.get("fax") or "")[:50],
        other=(payload.get("other") or "")[:100],
        website=(payload.get("website") or "")[:200],
        email_cc=(payload.get("email_cc") or "")[:254],
        email_bcc=(payload.get("email_bcc") or "")[:254],
        street_address_1=(payload.get("street_address_1") or "")[:255],
        street_address_2=(payload.get("street_address_2") or "")[:255],
        city=(payload.get("city") or "")[:100],
        province=(payload.get("province") or "")[:100],
        postal_code=(payload.get("postal_code") or "")[:20],
        country=(payload.get("country") or "")[:100],
        notes=(payload.get("notes") or "")[:5000],
        business_id_no=(payload.get("business_id_no") or "")[:100],
        cost_rate_per_hr=payload.get("cost_rate_per_hr"),
        billing_rate_per_hr=payload.get("billing_rate_per_hr"),
        payment_term_id=payload.get("payment_term_id") or None,
        account_no=(payload.get("account_no") or "")[:100],
        default_expense_category_id=payload.get("default_expense_category_id") or None,
        is_active=payload.get("is_active", True),
        created_by=user,
        updated_by=user,
    )
    return serialize_supplier(Supplier.objects.select_related("currency", "updated_by").get(pk=row.id))


@transaction.atomic
def update_supplier(supplier_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    row = Supplier.objects.get(pk=supplier_id)
    if row.currency_locked and payload.get("currency_id") and payload["currency_id"] != row.currency_id:
        raise ValueError("Supplier currency is locked and cannot be changed.")
    field_map = [
        "currency_id", "currency_locked", "title", "first_name", "middle_name", "last_name", "suffix",
        "display_name", "company_name", "email", "phone", "mobile", "fax", "other", "website",
        "email_cc", "email_bcc", "street_address_1", "street_address_2", "city", "province",
        "postal_code", "country", "notes", "business_id_no", "cost_rate_per_hr", "billing_rate_per_hr",
        "payment_term_id", "account_no", "default_expense_category_id", "is_active",
    ]
    for key in field_map:
        if key in payload:
            setattr(row, key, payload[key])
    row.updated_by = user
    row.save()
    return serialize_supplier(Supplier.objects.select_related("currency", "updated_by").get(pk=row.id))


def delete_supplier(supplier_id: int) -> None:
    if Bill.objects.filter(supplier_id=supplier_id).exists():
        raise ValueError("Supplier has bills and cannot be deleted.")
    deleted, _ = Supplier.objects.filter(pk=supplier_id).delete()
    if not deleted:
        raise ValueError("Supplier not found.")


def list_suppliers_dropdown(*, search: str = "") -> list[dict[str, Any]]:
    qs = Supplier.objects.select_related("currency").filter(is_active=True).order_by("display_name")
    if search.strip():
        qs = qs.filter(display_name__icontains=search.strip())
    results: list[dict[str, Any]] = []
    for row in qs[:100]:
        code = row.currency.code if row.currency_id else "EGP"
        open_balance = supplier_display_open_balance(row)
        results.append(
            {
                "id": row.id,
                "display_name": row.display_name,
                "label": row.display_name,
                "currency_code": code,
                "currency_id": row.currency_id,
                "open_balance": str(open_balance),
            }
        )
    return results


def _suppliers_export_rows(*, filters: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    headers = ["ID", "Display Name", "Company", "Email", "Phone", "Currency", "Open Balance", "Active"]
    data = list_suppliers(filters=filters, page=1, limit=10000)
    rows = [
        [
            row["id"],
            row["display_name"],
            row["company_name"],
            row["email"],
            row["phone"],
            row["currency_code"],
            row.get("open_balance", "0.00"),
            row["is_active"],
        ]
        for row in data["results"]
    ]
    return headers, rows


def export_suppliers_csv(*, filters: dict[str, Any]) -> str:
    from core.export_services import build_csv_text

    headers, rows = _suppliers_export_rows(filters=filters)
    return build_csv_text(headers, rows)


def export_suppliers_xlsx(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_xlsx_bytes

    headers, rows = _suppliers_export_rows(filters=filters)
    return build_xlsx_bytes(headers, rows)


def export_suppliers_pdf(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_tabular_pdf_bytes

    headers, rows = _suppliers_export_rows(filters=filters)
    return build_tabular_pdf_bytes(title="Suppliers", headers=headers, rows=rows)


def _bills_export_rows(*, filters: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    headers = ["Bill No", "Supplier", "Date", "Due Date", "Status", "Total", "Balance Due", "Currency"]
    data = list_bills(filters=filters, page=1, limit=10000)
    rows = [
        [
            row["bill_no"],
            row["supplier_name"],
            row["bill_date"],
            row["due_date"] or "",
            row["status"],
            row["total"],
            row["balance_due"],
            row["currency_code"] or "",
        ]
        for row in data["results"]
    ]
    return headers, rows


def export_bills_csv(*, filters: dict[str, Any]) -> str:
    from core.export_services import build_csv_text

    headers, rows = _bills_export_rows(filters=filters)
    return build_csv_text(headers, rows)


def export_bills_xlsx(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_xlsx_bytes

    headers, rows = _bills_export_rows(filters=filters)
    return build_xlsx_bytes(headers, rows)


def export_bills_pdf(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_tabular_pdf_bytes

    headers, rows = _bills_export_rows(filters=filters)
    return build_tabular_pdf_bytes(title="Bills", headers=headers, rows=rows)


def save_supplier_attachment(supplier_id: int, uploaded, user) -> dict[str, Any]:
    if uploaded.size > MAX_ATTACHMENT_BYTES:
        raise ValueError("File exceeds 20 MB limit.")
    content_type = uploaded.content_type or mimetypes.guess_type(uploaded.name)[0] or ""
    if content_type not in ALLOWED_ATTACHMENT_TYPES:
        raise ValueError("Only PDF, JPEG, and PNG files are allowed.")
    supplier = Supplier.objects.get(pk=supplier_id)
    att = SupplierAttachment.objects.create(
        supplier=supplier,
        file=uploaded,
        original_name=os.path.basename(uploaded.name)[:255],
        size_bytes=uploaded.size,
        uploaded_by=user,
    )
    return {
        "id": att.id,
        "original_name": att.original_name,
        "size_bytes": att.size_bytes,
        "url": att.file.url if att.file else "",
        "uploaded_at": att.uploaded_at.isoformat(),
    }


def delete_supplier_attachment(attachment_id: int) -> None:
    deleted, _ = SupplierAttachment.objects.filter(pk=attachment_id).delete()
    if not deleted:
        raise ValueError("Attachment not found.")


def list_payment_terms(*, search: str = "", is_active: str | None = None) -> list[dict[str, Any]]:
    qs = BillPaymentTerm.objects.order_by("days", "name")
    if search.strip():
        qs = qs.filter(name__icontains=search.strip())
    if is_active in ("true", "false"):
        qs = qs.filter(is_active=(is_active == "true"))
    return [serialize_payment_term(row) for row in qs]


@transaction.atomic
def create_payment_term(payload: dict[str, Any]) -> dict[str, Any]:
    row = BillPaymentTerm.objects.create(
        name=payload["name"][:100],
        days=payload.get("days", 0),
        is_active=payload.get("is_active", True),
    )
    return serialize_payment_term(row)


@transaction.atomic
def update_payment_term(term_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    row = BillPaymentTerm.objects.get(pk=term_id)
    if "name" in payload:
        row.name = payload["name"][:100]
    if "days" in payload:
        row.days = payload["days"]
    if "is_active" in payload:
        row.is_active = payload["is_active"]
    row.save()
    return serialize_payment_term(row)


def delete_payment_term(term_id: int) -> None:
    if Supplier.objects.filter(payment_term_id=term_id).exists() or Bill.objects.filter(term_id=term_id).exists():
        raise ValueError("Payment term is in use and cannot be deleted.")
    deleted, _ = BillPaymentTerm.objects.filter(pk=term_id).delete()
    if not deleted:
        raise ValueError("Payment term not found.")


def parse_journal_import_csv(text: str) -> list[dict[str, Any]]:
    """Parse CSV rows into journal entry payloads grouped by journal_no."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("CSV must include a header row.")
    normalized = {h.strip().lower().replace(" ", "_"): h for h in reader.fieldnames}
    required = {"journal_no", "journal_date", "account_code", "debit", "credit"}
    missing = required - set(normalized)
    if missing:
        raise ValueError(f"CSV missing required columns: {', '.join(sorted(missing))}")
    grouped: dict[str, dict[str, Any]] = {}
    for raw in reader:
        journal_no = (raw.get(normalized["journal_no"]) or "").strip()
        journal_date = (raw.get(normalized["journal_date"]) or "").strip()
        account_code = (raw.get(normalized["account_code"]) or "").strip()
        if not journal_no or not journal_date or not account_code:
            continue
        account = BankAccount.objects.filter(code=account_code).first()
        if not account:
            raise ValueError(f"Unknown account code: {account_code}")
        key = journal_no
        if key not in grouped:
            memo_col = normalized.get("memo")
            currency_col = normalized.get("currency_code")
            grouped[key] = {
                "journal_no": int(journal_no),
                "journal_date": date.fromisoformat(journal_date),
                "memo": (raw.get(memo_col) or "").strip() if memo_col else "",
                "currency_id": account.currency_id,
                "lines": [],
            }
            if currency_col:
                code = (raw.get(currency_col) or "").strip()
                if code:
                    cur = Currency.objects.filter(code__iexact=code).first()
                    if cur:
                        grouped[key]["currency_id"] = cur.id
        desc_col = normalized.get("description")
        grouped[key]["lines"].append(
            {
                "bank_account_id": account.id,
                "debit": Decimal(str(raw.get(normalized["debit"]) or "0")),
                "credit": Decimal(str(raw.get(normalized["credit"]) or "0")),
                "description": (raw.get(desc_col) or "").strip() if desc_col else "",
                "line_no": len(grouped[key]["lines"]) + 1,
            }
        )
    if not grouped:
        raise ValueError("No valid journal rows found in CSV.")
    return list(grouped.values())


@transaction.atomic
def import_journal_entries_from_csv(text: str, user) -> dict[str, Any]:
    """Import journal entries from CSV text; posts each entry."""
    payloads = parse_journal_import_csv(text)
    created = []
    for payload in payloads:
        validate_je_balanced(payload["lines"])
        payload["post"] = True
        created.append(create_journal_entry(payload, user))
    return {"imported": len(created), "entries": created}


def _journal_entries_export_rows(*, filters: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    headers = ["Journal No", "Date", "Currency", "Total Debit", "Total Credit", "Memo", "Posted"]
    data = list_journal_entries(filters=filters, page=1, limit=10000)
    rows = [
        [
            row.get("journal_no"),
            row.get("journal_date"),
            row.get("currency_code"),
            row.get("total_debit"),
            row.get("total_credit"),
            row.get("memo"),
            "Yes" if row.get("is_posted") else "No",
        ]
        for row in data["results"]
    ]
    return headers, rows


def export_journal_entries_csv(*, filters: dict[str, Any]) -> str:
    from core.export_services import build_csv_text

    headers, rows = _journal_entries_export_rows(filters=filters)
    return build_csv_text(headers, rows)


def export_journal_entries_xlsx(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_xlsx_bytes

    headers, rows = _journal_entries_export_rows(filters=filters)
    return build_xlsx_bytes(headers, rows)


def export_journal_entries_pdf(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_tabular_pdf_bytes

    headers, rows = _journal_entries_export_rows(filters=filters)
    return build_tabular_pdf_bytes(title="Journal Entries", headers=headers, rows=rows)
