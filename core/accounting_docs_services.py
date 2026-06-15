"""Business logic for QuickBooks-style accounting documents."""

from __future__ import annotations

import csv
import io
import mimetypes
import os
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction
from django.db.models import Max, Q, Sum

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


def calc_supplier_open_balance(supplier_id: int) -> Decimal:
    """Sum open bill balances for a supplier."""
    agg = Bill.objects.filter(
        supplier_id=supplier_id,
        status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
    ).aggregate(total=Sum("balance_due"))
    return _quantize(Decimal(str(agg["total"] or "0")))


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
        data["open_balance"] = str(calc_supplier_open_balance(row.id))
    return data


def serialize_customer(row: Customer) -> dict[str, Any]:
    projects_qs = getattr(row, "projects", None)
    if projects_qs is not None and hasattr(projects_qs, "all"):
        projects = [{"id": p.id, "name": p.name} for p in projects_qs.all() if p.is_active]
    else:
        projects = [
            {"id": p.id, "name": p.name}
            for p in CustomerProject.objects.filter(customer_id=row.id, is_active=True).order_by("name")
        ]
    return {
        "id": row.id,
        "name": row.name,
        "currency_id": row.currency_id,
        "currency_code": row.currency.code if row.currency_id else None,
        "is_active": row.is_active,
        "projects": projects,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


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
        "payment_date": payment.payment_date.isoformat(),
        "currency_id": payment.currency_id,
        "currency_code": payment.currency.code if payment.currency_id else None,
        "exchange_rate": str(payment.exchange_rate) if payment.exchange_rate is not None else None,
        "total_amount": str(payment.total_amount),
        "memo": payment.memo,
        "lines": lines,
        "created_at": payment.created_at.isoformat(),
    }


@transaction.atomic
def post_journal_entry(je: JournalEntry, user) -> None:
    """Post journal entry and create bank register rows per line."""
    if je.is_posted:
        raise ValueError("Journal entry is already posted.")
    lines = list(je.lines.select_related("bank_account").all())
    validate_je_balanced(lines)
    tx_type = _transaction_type(TX_JOURNAL)
    BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_JOURNAL,
        source_id=je.id,
    ).delete()
    memo = je.memo or f"Journal #{je.journal_no}"
    for line in lines:
        if line.debit > 0:
            BankRegisterEntry.objects.create(
                bank_account=line.bank_account,
                entry_date=je.journal_date,
                transaction_type=tx_type,
                memo=line.description or memo,
                entry_name=f"Journal #{je.journal_no}",
                side=SIDE_DEBIT,
                amount=_quantize(line.debit),
                source_type=BankRegisterEntry.SOURCE_JOURNAL,
                source_id=je.id,
                created_by=user,
            )
        if line.credit > 0:
            BankRegisterEntry.objects.create(
                bank_account=line.bank_account,
                entry_date=je.journal_date,
                transaction_type=tx_type,
                memo=line.description or memo,
                entry_name=f"Journal #{je.journal_no}",
                side=SIDE_CREDIT,
                amount=_quantize(line.credit),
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


@transaction.atomic
def create_journal_entry(payload: dict[str, Any], user) -> dict[str, Any]:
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
        post_journal_entry(je, user)
    return serialize_journal_entry(
        JournalEntry.objects.select_related("currency").prefetch_related("lines__bank_account").get(pk=je.id)
    )


@transaction.atomic
def update_journal_entry(je_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    je = JournalEntry.objects.get(pk=je_id)
    if je.is_posted:
        raise ValueError("Posted journal entries cannot be edited.")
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
    if payload.get("post", False):
        post_journal_entry(je, user)
    return serialize_journal_entry(
        JournalEntry.objects.select_related("currency").prefetch_related("lines__bank_account").get(pk=je.id)
    )


def delete_journal_entry(je_id: int) -> None:
    je = JournalEntry.objects.get(pk=je_id)
    if je.is_posted:
        raise ValueError("Posted journal entries cannot be deleted.")
    je.delete()


def list_journal_entries(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = JournalEntry.objects.select_related("currency").prefetch_related("lines").order_by("-journal_date", "-journal_no")
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(Q(journal_no__icontains=search) | Q(memo__icontains=search))
    if filters.get("date_from"):
        qs = qs.filter(journal_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(journal_date__lte=filters["date_to"])
    if filters.get("is_posted") in ("true", "false"):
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
def create_transfer(payload: dict[str, Any], user) -> dict[str, Any]:
    amount = _quantize(Decimal(str(payload["amount"])))
    if amount <= 0:
        raise ValueError("Transfer amount must be greater than zero.")
    from_account = BankAccount.objects.get(pk=payload["from_account_id"])
    to_account = BankAccount.objects.get(pk=payload["to_account_id"])
    currency = Currency.objects.get(pk=payload["currency_id"])
    transfer = BankTransfer.objects.create(
        from_account=from_account,
        to_account=to_account,
        amount=amount,
        currency=currency,
        exchange_rate=payload.get("exchange_rate"),
        transfer_date=payload["transfer_date"],
        memo=(payload.get("memo") or "")[:5000],
        created_by=user,
    )
    tx_type = _transaction_type(TX_TRANSFER)
    memo = transfer.memo or f"Transfer to {to_account.name}"
    BankRegisterEntry.objects.create(
        bank_account=from_account,
        entry_date=transfer.transfer_date,
        transaction_type=tx_type,
        memo=memo,
        entry_name=f"Transfer to {to_account.code}",
        side=SIDE_CREDIT,
        amount=amount,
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
        amount=amount,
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


def _compute_due_date(bill_date: date, term_id: int | None) -> date | None:
    if not term_id:
        return None
    term = BillPaymentTerm.objects.filter(pk=term_id).first()
    if not term:
        return None
    return bill_date + timedelta(days=term.days)


def _sync_bill_category_lines(bill: Bill, lines: list[dict[str, Any]], amounts_are: str) -> None:
    bill.category_lines.all().delete()
    for index, row in enumerate(lines):
        amount = _quantize(Decimal(str(row.get("amount") or "0")))
        tax = _line_tax_amount(amount, row.get("tax_rate_id"), amounts_are)
        BillCategoryLine.objects.create(
            bill=bill,
            category_id=row.get("category_id") or None,
            chart_account_id=row.get("chart_account_id") or None,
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


@transaction.atomic
def create_bill(payload: dict[str, Any], user) -> dict[str, Any]:
    supplier = Supplier.objects.select_related("currency").get(pk=payload["supplier_id"])
    currency = Currency.objects.get(pk=payload["currency_id"])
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
    return serialize_bill(
        Bill.objects.select_related("supplier", "customer", "currency", "term")
        .prefetch_related("category_lines", "item_lines", "attachments")
        .get(pk=bill.id)
    )


@transaction.atomic
def update_bill(bill_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    bill = Bill.objects.select_related("supplier").get(pk=bill_id)
    if bill.status == Bill.STATUS_PAID:
        raise ValueError("Paid bills cannot be edited.")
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


def delete_bill(bill_id: int) -> None:
    bill = Bill.objects.get(pk=bill_id)
    if bill.status != Bill.STATUS_OPEN:
        raise ValueError("Only open bills with no payments can be deleted.")
    if bill.payment_lines.exists():
        raise ValueError("Bills with payments cannot be deleted.")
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


def _aggregate_money_by_currency(qs, *, amount_field: str = "balance_due") -> dict[str, Any]:
    totals: dict[str, Decimal] = {}
    count = 0
    for row in qs.select_related("currency"):
        count += 1
        code = row.currency.code if row.currency_id else "EGP"
        value = _quantize(Decimal(str(getattr(row, amount_field) or "0")))
        totals[code] = totals.get(code, Decimal("0")) + value
    return {
        "by_currency": {code: str(amt) for code, amt in sorted(totals.items())},
        "count": count,
        "egp_total": str(_rollup_amounts_to_egp(totals)),
    }


def suppliers_dashboard_summary() -> dict[str, Any]:
    """QuickBooks-style supplier hub totals (365-day unpaid, 30-day paid)."""
    today = date.today()
    cutoff_365 = today - timedelta(days=365)
    cutoff_30 = today - timedelta(days=30)

    all_open = Bill.objects.filter(status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL]).exclude(balance_due=0)
    open_base = all_open.filter(bill_date__gte=cutoff_365)
    overdue_qs = open_base.filter(balance_due__gt=0, due_date__lt=today)
    open_bills_qs = open_base.exclude(balance_due=0).exclude(
        pk__in=overdue_qs.values("pk"),
    )

    open_balance_totals: dict[str, Decimal] = {}
    for row in all_open.select_related("currency"):
        code = row.currency.code if row.currency_id else "EGP"
        value = _quantize(Decimal(str(row.balance_due or "0")))
        open_balance_totals[code] = open_balance_totals.get(code, Decimal("0")) + value

    paid_qs = BillPayment.objects.filter(payment_date__gte=cutoff_30).select_related("currency")
    paid_totals: dict[str, Decimal] = {}
    paid_count = 0
    for payment in paid_qs:
        paid_count += 1
        code = payment.currency.code if payment.currency_id else "EGP"
        amt = _quantize(Decimal(str(payment.total_amount or "0")))
        paid_totals[code] = paid_totals.get(code, Decimal("0")) + amt

    return {
        "open_balance_total": {
            "by_currency": {code: str(amt) for code, amt in sorted(open_balance_totals.items())},
            "count": all_open.count(),
            "egp_total": str(_rollup_amounts_to_egp(open_balance_totals)),
        },
        "unbilled": {
            "by_currency": {},
            "count": 0,
            "egp_total": "0.00",
            "label": "0 purchase orders",
        },
        "unpaid": {
            "overdue": _aggregate_money_by_currency(overdue_qs),
            "open_bills": _aggregate_money_by_currency(open_bills_qs),
        },
        "paid_last_30": {
            "by_currency": {code: str(amt) for code, amt in sorted(paid_totals.items())},
            "count": paid_count,
            "egp_total": str(_rollup_amounts_to_egp(paid_totals)),
        },
    }


@transaction.atomic
def create_bill_payment(payload: dict[str, Any], user) -> dict[str, Any]:
    payment_account = BankAccount.objects.get(pk=payload["payment_account_id"])
    currency = Currency.objects.get(pk=payload["currency_id"])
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
        bill = Bill.objects.select_for_update().get(pk=row["bill_id"])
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
        bill.status = Bill.STATUS_PAID if bill.balance_due <= 0 else Bill.STATUS_PARTIAL
        bill.save(update_fields=["balance_due", "status", "updated_at"])
    tx_type = _transaction_type(TX_BILL_PAYMENT, kind=TRANSACTION_KIND_PAYMENT)
    BankRegisterEntry.objects.create(
        bank_account=payment_account,
        entry_date=payment.payment_date,
        transaction_type=tx_type,
        memo=payment.memo or "Bill payment",
        entry_name="Bill payment",
        side=SIDE_CREDIT,
        amount=total_amount,
        source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT,
        source_id=payment.id,
        created_by=user,
    )
    return serialize_bill_payment(
        BillPayment.objects.select_related("payment_account", "currency").prefetch_related("lines__bill").get(
            pk=payment.id
        )
    )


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
) -> dict[str, Any] | None:
    """Apply QuickBooks bill payment with FIFO allocation; surplus becomes vendor credit."""
    pay_amount = _quantize(abs(signed_amount))
    if pay_amount <= 0:
        return None

    marker = f"QuickBooks import: {idempotency_key}"
    if BillPayment.objects.filter(memo__icontains=idempotency_key).exists():
        return None

    open_bills = list(
        Bill.objects.filter(
            supplier_id=supplier.id,
            status__in=[Bill.STATUS_OPEN, Bill.STATUS_PARTIAL],
            balance_due__gt=0,
        )
        .order_by("bill_date", "id")
        .select_for_update()
    )
    lines: list[dict[str, Any]] = []
    remaining = pay_amount
    for bill in open_bills:
        if remaining <= 0:
            break
        apply_amt = min(remaining, bill.balance_due)
        if apply_amt <= 0:
            continue
        lines.append({"bill_id": bill.id, "payment_amount": str(apply_amt), "credit_applied": "0"})
        remaining = _quantize(remaining - apply_amt)

    result = None
    if lines:
        result = create_bill_payment(
            {
                "payment_account_id": payment_account_id,
                "payment_date": payment_date,
                "currency_id": currency_id,
                "memo": marker,
                "lines": lines,
            },
            user,
        )

    if remaining > 0:
        from core.import_services.account_resolve import resolve_split_account

        equity_account, _ = resolve_split_account("Opening balance equity")
        credit_key = f"{idempotency_key}-CR"
        if not Bill.objects.filter(bill_no=credit_key[:50]).exists():
            create_vendor_credit_bill(
                supplier=supplier,
                bill_date=payment_date,
                amount=-remaining,
                currency_id=currency_id,
                bill_no=credit_key[:50],
                memo=f"{marker} (vendor credit)",
                chart_account_id=equity_account.id if equity_account else None,
                user=user,
            )

    return result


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
    allowed = {"display_name", "-display_name", "company_name", "-company_name", "email", "-email"}
    if ordering in allowed:
        qs = qs.order_by(ordering, "id")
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
    return [{"id": row.id, "display_name": row.display_name, "label": row.display_name, "currency_code": row.currency.code if row.currency_id else "", "currency_id": row.currency_id} for row in qs[:100]]


def export_suppliers_csv(*, filters: dict[str, Any]) -> str:
    data = list_suppliers(filters=filters, page=1, limit=10000)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "ID",
            "Display Name",
            "Company",
            "Email",
            "Phone",
            "Currency",
            "Open Balance",
            "Active",
        ]
    )
    for row in data["results"]:
        writer.writerow(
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
        )
    return output.getvalue()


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


def list_customers(*, search: str = "", is_active: str | None = None) -> list[dict[str, Any]]:
    qs = Customer.objects.select_related("currency").prefetch_related("projects").order_by("name")
    if search.strip():
        qs = qs.filter(name__icontains=search.strip())
    if is_active in ("true", "false"):
        qs = qs.filter(is_active=(is_active == "true"))
    return [serialize_customer(row) for row in qs]


@transaction.atomic
def create_customer(payload: dict[str, Any]) -> dict[str, Any]:
    row = Customer.objects.create(
        name=payload["name"][:255],
        currency_id=payload.get("currency_id") or None,
        is_active=payload.get("is_active", True),
    )
    return serialize_customer(Customer.objects.select_related("currency").get(pk=row.id))


@transaction.atomic
def update_customer(customer_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    row = Customer.objects.get(pk=customer_id)
    if "name" in payload:
        row.name = payload["name"][:255]
    if "currency_id" in payload:
        row.currency_id = payload.get("currency_id") or None
    if "is_active" in payload:
        row.is_active = payload["is_active"]
    row.save()
    return serialize_customer(Customer.objects.select_related("currency").get(pk=row.id))


def delete_customer(customer_id: int) -> None:
    deleted, _ = Customer.objects.filter(pk=customer_id).delete()
    if not deleted:
        raise ValueError("Customer not found.")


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


def export_journal_entries_csv(*, filters: dict[str, Any]) -> str:
    data = list_journal_entries(filters=filters, page=1, limit=10000)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Journal No", "Date", "Currency", "Total Debit", "Total Credit", "Memo", "Posted"])
    for row in data["results"]:
        writer.writerow(
            [
                row.get("journal_no"),
                row.get("journal_date"),
                row.get("currency_code"),
                row.get("total_debit"),
                row.get("total_credit"),
                row.get("memo"),
                "Yes" if row.get("is_posted") else "No",
            ]
        )
    return output.getvalue()
