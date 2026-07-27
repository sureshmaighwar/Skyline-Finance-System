"""Business logic for QuickBooks-style customer invoices and receive payments."""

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

from core.accounting_docs_services import _compute_due_date, _quantize
from core.audit import write_audit
from core.bank_constants import TRANSACTION_KIND_PAYMENT
from core.expense_services import compute_line_totals
from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransactionType,
    BillPaymentTerm,
    Currency,
    Expense,
    ExpensePaymentMethod,
    ExpenseTaxRate,
    Invoice,
    InvoiceAttachment,
    InvoiceLine,
    InvoicePayment,
    InvoicePaymentAttachment,
    InvoicePaymentLine,
    Room,
    SecurityAuditLog,
)

TWO = Decimal("0.01")
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
ALLOWED_ATTACHMENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/jpg",
}
TX_INVOICE = "Invoice"
TX_INVOICE_PAYMENT = "Invoice Payment"


def _transaction_type(name: str, *, kind: str = TRANSACTION_KIND_PAYMENT) -> BankTransactionType:
    row, _ = BankTransactionType.objects.get_or_create(
        name=name,
        defaults={"kind": kind, "is_active": True},
    )
    return row


def post_invoice_to_register(invoice: Invoice, user) -> None:
    """Post A/R debit and income credit for an invoice."""
    from core.register_posting_services import build_invoice_register_specs, replace_source_register_entries

    specs = build_invoice_register_specs(invoice)
    replace_source_register_entries(
        source_type=BankRegisterEntry.SOURCE_INVOICE,
        source_id=invoice.id,
        specs=specs,
        entry_date=invoice.invoice_date,
        transaction_type=_transaction_type(TX_INVOICE, kind="other"),
        user=user,
        ref_number=invoice.invoice_no or str(invoice.id),
    )


def post_invoice_payment_to_register(payment: InvoicePayment, user) -> None:
    """Post deposit debit and A/R credit for receive payment."""
    from core.register_posting_services import build_invoice_payment_register_specs, replace_source_register_entries

    specs = build_invoice_payment_register_specs(payment)
    replace_source_register_entries(
        source_type=BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
        source_id=payment.id,
        specs=specs,
        entry_date=payment.payment_date,
        transaction_type=_transaction_type(TX_INVOICE_PAYMENT, kind=TRANSACTION_KIND_PAYMENT),
        user=user,
        ref_number=payment.reference_no or "",
        unit_room_id=payment.customer_room_id,
        unit_label=payment.customer_unit_label or "",
    )


def next_invoice_no() -> int:
    """Return the next sequential invoice number."""
    current = Invoice.objects.aggregate(m=Max("invoice_no"))["m"]
    if not current:
        return 1
    try:
        return int(str(current).lstrip("0") or "0") + 1
    except ValueError:
        numeric = Invoice.objects.aggregate(m=Max("id"))["m"] or 0
        return int(numeric) + 1


def _invoice_tax_mode(amounts_are: str) -> str:
    if amounts_are == Invoice.AMOUNTS_INCLUSIVE:
        return Expense.TAX_INCLUSIVE
    if amounts_are == Invoice.AMOUNTS_OUT_OF_SCOPE:
        return Expense.TAX_OUT_OF_SCOPE
    return Expense.TAX_EXCLUSIVE


def _line_tax_amount(amount: Decimal, tax_rate_id: int | None, amounts_are: str) -> Decimal:
    if amounts_are == Invoice.AMOUNTS_OUT_OF_SCOPE or not tax_rate_id:
        return Decimal("0")
    rate_row = ExpenseTaxRate.objects.filter(pk=tax_rate_id).first()
    if not rate_row:
        return Decimal("0")
    tax_mode = _invoice_tax_mode(amounts_are)
    _, tax, _ = compute_line_totals(amount, rate_row.rate_percent, tax_mode)
    return tax


def compute_invoice_totals(
    lines: list[dict[str, Any]],
    *,
    amounts_are: str,
    discount_type: str = Invoice.DISCOUNT_PERCENT,
    discount_value: Decimal | str | float = Decimal("0"),
) -> dict[str, Decimal]:
    """Compute invoice subtotal, tax, discount, and total from line rows."""
    subtotal = Decimal("0")
    tax_total = Decimal("0")
    for row in lines:
        qty = Decimal(str(row.get("qty") or "1"))
        rate = Decimal(str(row.get("rate") or "0"))
        amount = _quantize(Decimal(str(row.get("amount") or "0")) or _quantize(qty * rate))
        tax = _line_tax_amount(amount, row.get("tax_rate_id"), amounts_are)
        if amounts_are == Invoice.AMOUNTS_INCLUSIVE:
            subtotal += _quantize(amount - tax)
        else:
            subtotal += amount
        tax_total += tax
    subtotal = _quantize(subtotal)
    tax_total = _quantize(tax_total)
    pre_discount = _quantize(subtotal + tax_total)
    disc_val = _quantize(Decimal(str(discount_value or "0")))
    if discount_type == Invoice.DISCOUNT_PERCENT:
        discount_amount = _quantize(pre_discount * disc_val / Decimal("100"))
    else:
        discount_amount = min(disc_val, pre_discount)
    discount_amount = _quantize(discount_amount)
    total = _quantize(pre_discount - discount_amount)
    return {
        "subtotal": subtotal,
        "tax_total": tax_total,
        "discount_amount": discount_amount,
        "total": total,
    }


def compute_receive_payment_totals(
    amount_received: Decimal | str,
    line_payments: list[Decimal | str],
) -> dict[str, Decimal]:
    """Compute applied and credit amounts for receive payment."""
    received = _quantize(Decimal(str(amount_received or "0")))
    applied = _quantize(
        sum(
            (_quantize(Decimal(str(v or "0"))) for v in line_payments),
            Decimal("0"),
        )
    )
    if applied > received:
        raise ValueError("Applied amount cannot exceed amount received.")
    credit = _quantize(max(received - applied, Decimal("0")))
    return {"amount_received": received, "amount_applied": applied, "amount_credit": credit}


def _customer_label(room_id: int | None, unit_label: str) -> str:
    unit_label = (unit_label or "").strip()
    if room_id:
        room = Room.objects.filter(pk=room_id).first()
        if room:
            base = f"{room.room_number} · {room.room_name}" if room.room_number else room.room_name
            if unit_label:
                return f"Cash customer EGP:{unit_label}"
            return f"Cash customer EGP:{base}"
    if unit_label:
        return f"Cash customer EGP:{unit_label}"
    return "Cash customer EGP"


def _filter_invoices_by_customer(qs, *, customer_room_id: int | None, customer_unit_label: str | None) -> Any:
    unit_label = (customer_unit_label or "").strip()
    if customer_room_id:
        qs = qs.filter(customer_room_id=customer_room_id)
        if unit_label:
            qs = qs.filter(customer_unit_label=unit_label)
        else:
            qs = qs.filter(Q(customer_unit_label="") | Q(customer_unit_label__isnull=True))
    elif unit_label:
        qs = qs.filter(customer_unit_label=unit_label, customer_room_id__isnull=True)
    return qs


def calc_customer_open_balance(customer_room_id: int | None, customer_unit_label: str | None = None) -> Decimal:
    qs = Invoice.objects.filter(status__in=[Invoice.STATUS_OPEN, Invoice.STATUS_PARTIAL])
    qs = _filter_invoices_by_customer(
        qs,
        customer_room_id=customer_room_id,
        customer_unit_label=customer_unit_label,
    )
    total = qs.aggregate(total=Sum("balance_due"))["total"] or Decimal("0")
    return _quantize(total)


def _serialize_invoice_line(ln: InvoiceLine) -> dict[str, Any]:
    return {
        "id": ln.id,
        "service_date": ln.service_date.isoformat() if ln.service_date else None,
        "product_service_id": ln.product_service_id,
        "product_service_name": ln.product_service.name if ln.product_service_id else "",
        "description": ln.description,
        "qty": str(ln.qty),
        "rate": str(ln.rate),
        "amount": str(ln.amount),
        "tax_rate_id": ln.tax_rate_id,
        "tax_amount": str(ln.tax_amount),
        "sort_order": ln.sort_order,
    }


def serialize_invoice(invoice: Invoice) -> dict[str, Any]:
    lines = [
        _serialize_invoice_line(ln)
        for ln in invoice.lines.select_related("product_service", "tax_rate").all()
    ]
    attachments = [
        {
            "id": att.id,
            "original_name": att.original_name,
            "size_bytes": att.size_bytes,
            "url": att.file.url if att.file else "",
            "uploaded_at": att.uploaded_at.isoformat(),
        }
        for att in invoice.attachments.all()
    ]
    return {
        "id": invoice.id,
        "customer_room_id": invoice.customer_room_id,
        "customer_unit_label": invoice.customer_unit_label or "",
        "customer_label": _customer_label(invoice.customer_room_id, invoice.customer_unit_label),
        "customer_email": invoice.customer_email,
        "bill_to": invoice.bill_to,
        "invoice_no": invoice.invoice_no,
        "invoice_date": invoice.invoice_date.isoformat(),
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "term_id": invoice.term_id,
        "payment_term_id": invoice.term_id,
        "currency_id": invoice.currency_id,
        "currency_code": invoice.currency.code if invoice.currency_id else None,
        "exchange_rate": str(invoice.exchange_rate) if invoice.exchange_rate is not None else None,
        "amounts_are": invoice.amounts_are,
        "discount_type": invoice.discount_type,
        "discount_value": str(invoice.discount_value),
        "discount_amount": str(invoice.discount_amount),
        "deposit_amount": str(invoice.deposit_amount),
        "subtotal": str(invoice.subtotal),
        "tax_total": str(invoice.tax_total),
        "total": str(invoice.total),
        "balance_due": str(invoice.balance_due),
        "note_to_customer": invoice.note_to_customer,
        "statement_memo": invoice.statement_memo,
        "memo": invoice.memo,
        "status": invoice.status,
        "form_settings": invoice.form_settings or {},
        "lines": lines,
        "attachments": attachments,
        "created_at": invoice.created_at.isoformat(),
    }


def serialize_invoice_payment(payment: InvoicePayment) -> dict[str, Any]:
    lines = []
    for ln in payment.lines.select_related("invoice").all():
        lines.append(
            {
                "id": ln.id,
                "invoice_id": ln.invoice_id,
                "invoice_no": ln.invoice.invoice_no if ln.invoice else "",
                "credit_applied": str(ln.credit_applied),
                "payment_amount": str(ln.payment_amount),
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
        for att in payment.attachments.all()
    ]
    return {
        "id": payment.id,
        "customer_room_id": payment.customer_room_id,
        "customer_unit_label": payment.customer_unit_label or "",
        "customer_label": _customer_label(payment.customer_room_id, payment.customer_unit_label),
        "customer_email": payment.customer_email,
        "send_later": payment.send_later,
        "payment_date": payment.payment_date.isoformat(),
        "payment_method_id": payment.payment_method_id,
        "payment_method_name": payment.payment_method.name if payment.payment_method_id else "",
        "reference_no": payment.reference_no,
        "ref_no": payment.reference_no,
        "deposit_account_id": payment.deposit_account_id,
        "deposit_account_label": (
            f"{payment.deposit_account.code} {payment.deposit_account.name}"
            if payment.deposit_account_id
            else ""
        ),
        "amount_received": str(payment.amount_received),
        "amount_applied": str(payment.amount_applied),
        "amount_credit": str(payment.amount_credit),
        "currency_id": payment.currency_id,
        "currency_code": payment.currency.code if payment.currency_id else None,
        "exchange_rate": str(payment.exchange_rate) if payment.exchange_rate is not None else None,
        "memo": payment.memo,
        "lines": lines,
        "attachments": attachments,
        "created_at": payment.created_at.isoformat(),
    }


def _sync_invoice_lines(invoice: Invoice, lines: list[dict[str, Any]], amounts_are: str) -> None:
    invoice.lines.all().delete()
    for index, row in enumerate(lines):
        qty = Decimal(str(row.get("qty") or "1"))
        rate = Decimal(str(row.get("rate") or "0"))
        amount = _quantize(Decimal(str(row.get("amount") or "0")) or _quantize(qty * rate))
        tax = _line_tax_amount(amount, row.get("tax_rate_id"), amounts_are)
        service_date = row.get("service_date") or None
        InvoiceLine.objects.create(
            invoice=invoice,
            service_date=service_date,
            product_service_id=row.get("product_service_id") or None,
            description=(row.get("description") or "")[:500],
            qty=qty,
            rate=rate,
            amount=amount,
            tax_rate_id=row.get("tax_rate_id") or None,
            tax_amount=tax,
            sort_order=row.get("sort_order", index),
        )


@transaction.atomic
def create_invoice(payload: dict[str, Any], user, *, post_to_register: bool = True) -> dict[str, Any]:
    currency = Currency.objects.get(pk=payload["currency_id"])
    lines = payload.get("lines") or []
    if not lines:
        raise ValueError("At least one invoice line is required.")
    amounts_are = payload.get("amounts_are", Invoice.AMOUNTS_EXCLUSIVE)
    discount_type = payload.get("discount_type", Invoice.DISCOUNT_PERCENT)
    discount_value = payload.get("discount_value", Decimal("0"))
    totals = compute_invoice_totals(
        lines,
        amounts_are=amounts_are,
        discount_type=discount_type,
        discount_value=discount_value,
    )
    invoice_date = payload["invoice_date"]
    term_id = payload.get("term_id") or payload.get("payment_term_id")
    invoice_no = (payload.get("invoice_no") or "").strip() or str(next_invoice_no())
    invoice = Invoice.objects.create(
        customer_room_id=payload.get("customer_room_id") or None,
        customer_unit_label=(payload.get("customer_unit_label") or "")[:255],
        customer_email=(payload.get("customer_email") or "")[:254],
        bill_to=(payload.get("bill_to") or "")[:5000],
        invoice_no=invoice_no[:50],
        invoice_date=invoice_date,
        due_date=payload.get("due_date") or _compute_due_date(invoice_date, term_id),
        term_id=term_id,
        currency=currency,
        exchange_rate=payload.get("exchange_rate"),
        amounts_are=amounts_are,
        discount_type=discount_type,
        discount_value=_quantize(Decimal(str(discount_value or "0"))),
        discount_amount=totals["discount_amount"],
        deposit_amount=_quantize(Decimal(str(payload.get("deposit_amount") or "0"))),
        subtotal=totals["subtotal"],
        tax_total=totals["tax_total"],
        total=totals["total"],
        balance_due=totals["total"],
        note_to_customer=(payload.get("note_to_customer") or "")[:5000],
        statement_memo=(payload.get("statement_memo") or "")[:5000],
        memo=(payload.get("memo") or "")[:5000],
        status=Invoice.STATUS_OPEN,
        form_settings=payload.get("form_settings") or {},
        created_by=user,
    )
    _sync_invoice_lines(invoice, lines, amounts_are)
    if post_to_register and not payload.get("skip_register_post"):
        post_invoice_to_register(invoice, user)
    result = serialize_invoice(
        Invoice.objects.select_related("currency", "term", "customer_room")
        .prefetch_related("lines", "attachments")
        .get(pk=invoice.id)
    )
    write_audit(
        action=SecurityAuditLog.ACTION_FINANCIAL,
        user=user,
        resource_type="invoice",
        resource_id=str(invoice.id),
        success=True,
        detail=f"created invoice {invoice.invoice_no}",
    )
    return result


@transaction.atomic
def update_invoice(invoice_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    invoice = Invoice.objects.select_related("currency").get(pk=invoice_id)
    paid = invoice.total - invoice.balance_due
    amounts_are = payload.get("amounts_are", invoice.amounts_are)
    discount_type = payload.get("discount_type", invoice.discount_type)
    discount_value = payload.get("discount_value", invoice.discount_value)
    lines = payload.get("lines")
    if lines is not None:
        if not lines:
            raise ValueError("At least one invoice line is required.")
        _sync_invoice_lines(invoice, lines, amounts_are)
    if lines is not None or "discount_value" in payload or "discount_type" in payload or "amounts_are" in payload:
        line_rows = list(invoice.lines.values("qty", "rate", "amount", "tax_rate_id"))
        totals = compute_invoice_totals(
            line_rows,
            amounts_are=amounts_are,
            discount_type=discount_type,
            discount_value=discount_value,
        )
        invoice.subtotal = totals["subtotal"]
        invoice.tax_total = totals["tax_total"]
        invoice.discount_amount = totals["discount_amount"]
        invoice.total = totals["total"]
        invoice.balance_due = _quantize(max(totals["total"] - paid, Decimal("0")))
        invoice.status = (
            Invoice.STATUS_PAID
            if invoice.balance_due <= 0
            else Invoice.STATUS_PARTIAL
            if paid > 0
            else Invoice.STATUS_OPEN
        )
    if "customer_room_id" in payload:
        invoice.customer_room_id = payload.get("customer_room_id") or None
    if "customer_unit_label" in payload:
        invoice.customer_unit_label = (payload.get("customer_unit_label") or "")[:255]
    if "customer_email" in payload:
        invoice.customer_email = (payload.get("customer_email") or "")[:254]
    if "bill_to" in payload:
        invoice.bill_to = (payload.get("bill_to") or "")[:5000]
    if "invoice_no" in payload:
        invoice.invoice_no = (payload.get("invoice_no") or "")[:50]
    if payload.get("invoice_date"):
        invoice.invoice_date = payload["invoice_date"]
    if "term_id" in payload or "payment_term_id" in payload:
        invoice.term_id = payload.get("term_id") or payload.get("payment_term_id") or None
        invoice.due_date = payload.get("due_date") or _compute_due_date(invoice.invoice_date, invoice.term_id)
    if "due_date" in payload:
        invoice.due_date = payload.get("due_date")
    if payload.get("currency_id"):
        invoice.currency_id = payload["currency_id"]
    if "exchange_rate" in payload:
        invoice.exchange_rate = payload.get("exchange_rate")
    invoice.amounts_are = amounts_are
    invoice.discount_type = discount_type
    if "discount_value" in payload:
        invoice.discount_value = _quantize(Decimal(str(discount_value or "0")))
    if "deposit_amount" in payload:
        invoice.deposit_amount = _quantize(Decimal(str(payload.get("deposit_amount") or "0")))
    if "note_to_customer" in payload:
        invoice.note_to_customer = (payload.get("note_to_customer") or "")[:5000]
    if "statement_memo" in payload:
        invoice.statement_memo = (payload.get("statement_memo") or "")[:5000]
    if "memo" in payload:
        invoice.memo = (payload.get("memo") or "")[:5000]
    if "form_settings" in payload:
        invoice.form_settings = payload.get("form_settings") or {}
    invoice.save()
    if not payload.get("skip_register_post"):
        post_invoice_to_register(invoice, user)
    result = serialize_invoice(
        Invoice.objects.select_related("currency", "term", "customer_room")
        .prefetch_related("lines", "attachments")
        .get(pk=invoice.id)
    )
    write_audit(
        action=SecurityAuditLog.ACTION_FINANCIAL,
        user=user,
        resource_type="invoice",
        resource_id=str(invoice.id),
        success=True,
        detail=f"updated invoice {invoice.invoice_no}",
    )
    return result


def list_invoices(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = Invoice.objects.select_related("currency", "customer_room").order_by("-invoice_date", "-id")
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(invoice_no__icontains=search)
            | Q(customer_email__icontains=search)
            | Q(bill_to__icontains=search)
            | Q(memo__icontains=search)
            | Q(customer_unit_label__icontains=search)
        )
    if filters.get("status"):
        status = filters["status"]
        if status == "overdue":
            qs = qs.filter(due_date__lt=date.today()).exclude(status=Invoice.STATUS_PAID).filter(balance_due__gt=0)
        else:
            qs = qs.filter(status=status)
    if filters.get("customer_room_id") or filters.get("customer_unit_label"):
        qs = _filter_invoices_by_customer(
            qs,
            customer_room_id=filters.get("customer_room_id"),
            customer_unit_label=filters.get("customer_unit_label"),
        )
    if filters.get("date_from"):
        qs = qs.filter(invoice_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(invoice_date__lte=filters["date_to"])
    ordering = filters.get("ordering") or "-invoice_date"
    allowed = {
        "invoice_date",
        "-invoice_date",
        "due_date",
        "-due_date",
        "invoice_no",
        "-invoice_no",
        "total",
        "-total",
        "balance_due",
        "-balance_due",
        "status",
        "-status",
    }
    if ordering in allowed:
        qs = qs.order_by(ordering, "-id")
    total = qs.count()
    start = (page - 1) * limit
    today = date.today()
    results = []
    for row in qs[start : start + limit]:
        status = row.status
        if row.due_date and row.due_date < today and row.balance_due > 0 and status != Invoice.STATUS_PAID:
            status = "overdue"
        results.append(
            {
                "id": row.id,
                "invoice_no": row.invoice_no,
                "customer_room_id": row.customer_room_id,
                "customer_unit_label": row.customer_unit_label or "",
                "customer_label": _customer_label(row.customer_room_id, row.customer_unit_label),
                "customer_email": row.customer_email,
                "invoice_date": row.invoice_date.isoformat(),
                "due_date": row.due_date.isoformat() if row.due_date else None,
                "status": status,
                "total": str(row.total),
                "balance_due": str(row.balance_due),
                "currency_code": row.currency.code if row.currency_id else None,
            }
        )
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": results}


def list_invoice_payments(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    from django.db.models import Q

    qs = (
        InvoicePayment.objects.select_related("currency", "deposit_account", "payment_method", "customer_room")
        .prefetch_related("lines__invoice")
        .order_by("-payment_date", "-id")
    )
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(memo__icontains=search)
            | Q(reference_no__icontains=search)
            | Q(customer_email__icontains=search)
            | Q(customer_unit_label__icontains=search)
            | Q(deposit_account__name__icontains=search)
            | Q(deposit_account__code__icontains=search)
        )
    if filters.get("customer_room_id"):
        qs = qs.filter(customer_room_id=filters["customer_room_id"])
    if filters.get("customer_unit_label"):
        qs = qs.filter(customer_unit_label=filters["customer_unit_label"])
    if filters.get("date_from"):
        qs = qs.filter(payment_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(payment_date__lte=filters["date_to"])
    total = qs.count()
    start = (page - 1) * limit
    rows = []
    for payment in qs[start : start + limit]:
        rows.append(
            {
                "id": payment.id,
                "payment_date": payment.payment_date.isoformat(),
                "reference_no": payment.reference_no,
                "customer_label": _customer_label(payment.customer_room_id, payment.customer_unit_label),
                "deposit_account_label": (
                    f"{payment.deposit_account.code} {payment.deposit_account.name}"
                    if payment.deposit_account_id
                    else ""
                ),
                "amount_received": str(payment.amount_received),
                "currency_code": payment.currency.code if payment.currency_id else None,
                "memo": payment.memo,
            }
        )
    return {"count": total, "page": page, "limit": limit, "total_pages": max((total + limit - 1) // limit, 1), "results": rows}


def get_invoice(invoice_id: int) -> dict[str, Any]:
    invoice = (
        Invoice.objects.select_related("currency", "term", "customer_room")
        .prefetch_related("lines", "attachments")
        .get(pk=invoice_id)
    )
    return serialize_invoice(invoice)


@transaction.atomic
def delete_invoice(invoice_id: int, user=None) -> None:
    from core.models import InvoicePayment, InvoicePaymentLine
    from core.register_posting_services import delete_source_register_entries

    invoice = Invoice.objects.get(pk=invoice_id)
    payment_ids = set(
        InvoicePaymentLine.objects.filter(invoice_id=invoice_id).values_list("invoice_payment_id", flat=True)
    )
    for payment_id in payment_ids:
        delete_invoice_payment(payment_id, user=user)
    delete_source_register_entries(BankRegisterEntry.SOURCE_INVOICE, invoice.id)
    invoice_no = invoice.invoice_no
    invoice.delete()
    write_audit(
        action=SecurityAuditLog.ACTION_FINANCIAL,
        user=user,
        resource_type="invoice",
        resource_id=str(invoice_id),
        success=True,
        detail=f"deleted invoice {invoice_no}",
    )


def export_invoices_csv(*, filters: dict[str, Any]) -> str:
    from core.export_services import build_csv_text

    headers, rows = _invoices_export_rows(filters=filters)
    return build_csv_text(headers, rows)


def export_invoices_xlsx(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_xlsx_bytes

    headers, rows = _invoices_export_rows(filters=filters)
    return build_xlsx_bytes(headers, rows)


def export_invoices_pdf(*, filters: dict[str, Any]) -> bytes:
    from core.export_services import build_tabular_pdf_bytes

    headers, rows = _invoices_export_rows(filters=filters)
    return build_tabular_pdf_bytes(title="Invoices", headers=headers, rows=rows)


def _invoices_export_rows(*, filters: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    rows_data = list_invoices(filters=filters, page=1, limit=10000)["results"]
    headers = ["Invoice No", "Customer", "Date", "Due Date", "Status", "Total", "Balance Due", "Currency"]
    rows = [
        [
            row["invoice_no"],
            row["customer_label"],
            row["invoice_date"],
            row["due_date"] or "",
            row["status"],
            row["total"],
            row["balance_due"],
            row["currency_code"] or "",
        ]
        for row in rows_data
    ]
    return headers, rows


def list_open_invoices(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = Invoice.objects.select_related("currency", "customer_room").filter(
        status__in=[Invoice.STATUS_OPEN, Invoice.STATUS_PARTIAL]
    )
    customer_room_id = filters.get("customer_room_id")
    customer_unit_label = filters.get("customer_unit_label")
    if customer_room_id or customer_unit_label:
        qs = _filter_invoices_by_customer(
            qs,
            customer_room_id=customer_room_id,
            customer_unit_label=customer_unit_label,
        )
    if filters.get("currency_id"):
        qs = qs.filter(currency_id=filters["currency_id"])
    if filters.get("ids") is not None:
        qs = qs.filter(id__in=filters["ids"])
    search = (filters.get("search") or filters.get("invoice_no") or "").strip()
    if search:
        qs = qs.filter(Q(invoice_no__icontains=search) | Q(memo__icontains=search))
    if filters.get("date_from"):
        qs = qs.filter(invoice_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(invoice_date__lte=filters["date_to"])
    if filters.get("due_before"):
        qs = qs.filter(due_date__lte=filters["due_before"])
    if filters.get("overdue_only") in ("true", "1", True):
        qs = qs.filter(due_date__lt=date.today())
    ordering = filters.get("ordering") or "due_date"
    allowed = {
        "due_date",
        "-due_date",
        "invoice_date",
        "-invoice_date",
        "invoice_no",
        "-invoice_no",
        "balance_due",
        "-balance_due",
    }
    if ordering in allowed:
        qs = qs.order_by(ordering, "id")
    else:
        qs = qs.order_by("due_date", "invoice_date", "id")
    total = qs.count()
    start = (page - 1) * limit
    today = date.today()
    results = []
    for row in qs[start : start + limit]:
        balance = _quantize(Decimal(str(row.balance_due or "0")))
        status = row.status
        if row.due_date and row.due_date < today and balance > 0:
            status = "overdue"
        description = f"Invoice {row.invoice_no}" if row.invoice_no else f"Invoice #{row.id}"
        results.append(
            {
                "id": row.id,
                "invoice_no": row.invoice_no,
                "description": description,
                "due_date": row.due_date.isoformat() if row.due_date else None,
                "original_amount": str(row.total),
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


def find_invoice_by_no(*, invoice_no: str, customer_room_id: int | None = None, customer_unit_label: str | None = None) -> dict[str, Any] | None:
    qs = Invoice.objects.filter(invoice_no__iexact=(invoice_no or "").strip())
    if customer_room_id or customer_unit_label:
        qs = _filter_invoices_by_customer(
            qs,
            customer_room_id=customer_room_id,
            customer_unit_label=customer_unit_label,
        )
    row = qs.select_related("currency").first()
    if not row:
        return None
    return {
        "id": row.id,
        "invoice_no": row.invoice_no,
        "status": row.status,
        "balance_due": str(row.balance_due),
        "open_balance": str(row.balance_due),
        "customer_room_id": row.customer_room_id,
        "customer_unit_label": row.customer_unit_label or "",
        "currency_id": row.currency_id,
    }


@transaction.atomic
def create_invoice_payment(payload: dict[str, Any], user, *, post_to_register: bool = True) -> dict[str, Any]:
    deposit_account = BankAccount.objects.get(pk=payload["deposit_account_id"])
    currency = Currency.objects.get(pk=payload["currency_id"])
    amount_received = _quantize(Decimal(str(payload.get("amount_received") or "0")))
    if amount_received <= 0:
        raise ValueError("Amount received must be greater than zero.")
    lines_payload = payload.get("lines") or []
    line_amounts = [row.get("payment_amount") or "0" for row in lines_payload]
    totals = compute_receive_payment_totals(amount_received, line_amounts)
    payment = InvoicePayment.objects.create(
        customer_room_id=payload.get("customer_room_id") or None,
        customer_unit_label=(payload.get("customer_unit_label") or "")[:255],
        customer_email=(payload.get("customer_email") or "")[:254],
        send_later=bool(payload.get("send_later")),
        payment_date=payload["payment_date"],
        payment_method_id=payload.get("payment_method_id") or None,
        reference_no=(payload.get("reference_no") or "")[:100],
        deposit_account=deposit_account,
        amount_received=totals["amount_received"],
        amount_applied=totals["amount_applied"],
        amount_credit=totals["amount_credit"],
        currency=currency,
        exchange_rate=payload.get("exchange_rate"),
        memo=(payload.get("memo") or "")[:5000],
        created_by=user,
    )
    for row in lines_payload:
        pay_amt = _quantize(Decimal(str(row.get("payment_amount") or "0")))
        if pay_amt <= 0:
            continue
        invoice = Invoice.objects.select_for_update().get(pk=row["invoice_id"])
        if pay_amt > invoice.balance_due:
            raise ValueError(f"Payment exceeds balance due on invoice {invoice.invoice_no or invoice.id}.")
        InvoicePaymentLine.objects.create(
            invoice_payment=payment,
            invoice=invoice,
            credit_applied=_quantize(Decimal(str(row.get("credit_applied") or "0"))),
            payment_amount=pay_amt,
        )
        invoice.balance_due = _quantize(invoice.balance_due - pay_amt)
        invoice.status = Invoice.STATUS_PAID if invoice.balance_due <= 0 else Invoice.STATUS_PARTIAL
        invoice.save(update_fields=["balance_due", "status", "updated_at"])
    if post_to_register:
        post_invoice_payment_to_register(payment, user)
    result = serialize_invoice_payment(
        InvoicePayment.objects.select_related(
            "deposit_account", "currency", "payment_method", "customer_room"
        )
        .prefetch_related("lines__invoice", "attachments")
        .get(pk=payment.id)
    )
    write_audit(
        action=SecurityAuditLog.ACTION_FINANCIAL,
        user=user,
        resource_type="invoice_payment",
        resource_id=str(payment.id),
        success=True,
        detail=f"receive payment {amount_received} {currency.code}",
    )
    return result


def get_invoice_payment(payment_id: int) -> dict[str, Any]:
    payment = (
        InvoicePayment.objects.select_related("deposit_account", "currency", "payment_method", "customer_room")
        .prefetch_related("lines__invoice", "attachments")
        .get(pk=payment_id)
    )
    return serialize_invoice_payment(payment)


@transaction.atomic
def delete_invoice_payment(payment_id: int, user=None) -> None:
    """Hard-delete a receive payment, restore invoice balances, and remove register entries."""
    payment = (
        InvoicePayment.objects.select_for_update()
        .prefetch_related("lines__invoice", "attachments")
        .filter(pk=payment_id)
        .first()
    )
    if not payment:
        raise ValueError("Payment not found.")

    from core.register_posting_services import delete_source_register_entries

    delete_source_register_entries(BankRegisterEntry.SOURCE_INVOICE_PAYMENT, payment.id)

    for line in list(payment.lines.all()):
        invoice = Invoice.objects.select_for_update().get(pk=line.invoice_id)
        invoice.balance_due = _quantize(invoice.balance_due + line.payment_amount)
        if invoice.balance_due >= invoice.total:
            invoice.status = Invoice.STATUS_OPEN
        elif invoice.balance_due <= 0:
            invoice.status = Invoice.STATUS_PAID
        else:
            invoice.status = Invoice.STATUS_PARTIAL
        invoice.save(update_fields=["balance_due", "status", "updated_at"])

    for att in list(payment.attachments.all()):
        if att.file:
            att.file.delete(save=False)
        att.delete()

    payment_ref = payment.reference_no or str(payment.id)
    payment.delete()

    write_audit(
        action=SecurityAuditLog.ACTION_FINANCIAL,
        user=user,
        resource_type="invoice_payment",
        resource_id=str(payment_id),
        success=True,
        detail=f"deleted receive payment {payment_ref}",
    )


def _validate_attachment(upload) -> None:
    if upload.size > MAX_ATTACHMENT_BYTES:
        raise ValueError("Attachment exceeds 20 MB limit.")
    content_type = upload.content_type or mimetypes.guess_type(upload.name)[0] or ""
    if content_type not in ALLOWED_ATTACHMENT_TYPES:
        raise ValueError("Unsupported attachment type. Use PDF, JPEG, or PNG.")


def add_invoice_attachment(invoice_id: int, upload, user) -> dict[str, Any]:
    _validate_attachment(upload)
    invoice = Invoice.objects.get(pk=invoice_id)
    att = InvoiceAttachment.objects.create(
        invoice=invoice,
        file=upload,
        original_name=os.path.basename(upload.name)[:255],
        size_bytes=upload.size,
        uploaded_by=user,
    )
    return {
        "id": att.id,
        "original_name": att.original_name,
        "size_bytes": att.size_bytes,
        "url": att.file.url if att.file else "",
        "uploaded_at": att.uploaded_at.isoformat(),
    }


def delete_invoice_attachment(invoice_id: int, attachment_id: int) -> None:
    att = InvoiceAttachment.objects.filter(pk=attachment_id, invoice_id=invoice_id).first()
    if not att:
        raise ValueError("Attachment not found.")
    if att.file:
        att.file.delete(save=False)
    att.delete()


def add_invoice_payment_attachment(payment_id: int, upload, user) -> dict[str, Any]:
    _validate_attachment(upload)
    payment = InvoicePayment.objects.get(pk=payment_id)
    att = InvoicePaymentAttachment.objects.create(
        invoice_payment=payment,
        file=upload,
        original_name=os.path.basename(upload.name)[:255],
        size_bytes=upload.size,
        uploaded_by=user,
    )
    return {
        "id": att.id,
        "original_name": att.original_name,
        "size_bytes": att.size_bytes,
        "url": att.file.url if att.file else "",
        "uploaded_at": att.uploaded_at.isoformat(),
    }


def delete_invoice_payment_attachment(payment_id: int, attachment_id: int) -> None:
    att = InvoicePaymentAttachment.objects.filter(pk=attachment_id, invoice_payment_id=payment_id).first()
    if not att:
        raise ValueError("Attachment not found.")
    if att.file:
        att.file.delete(save=False)
    att.delete()


def generate_invoice_pdf(invoice_id: int) -> bytes:
    """Generate a simple A4 PDF for an invoice."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

    from core.pdf_fonts import pdf_cell_paragraph, pdf_title_paragraph, register_pdf_fonts

    register_pdf_fonts()
    data = get_invoice(invoice_id)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    story = [
        pdf_title_paragraph(f"Invoice {data['invoice_no']}", font_size=14, bold=True),
        pdf_cell_paragraph(f"Customer: {data['customer_label']}", font_size=10),
        pdf_cell_paragraph(f"Date: {data['invoice_date']} · Due: {data['due_date'] or '—'}", font_size=10),
        Spacer(1, 12),
    ]
    table_data = [[pdf_cell_paragraph(h, bold=True) for h in ["Description", "Qty", "Rate", "Amount", "Tax"]]]
    for ln in data["lines"]:
        table_data.append(
            [
                pdf_cell_paragraph(ln.get("description") or ln.get("product_service_name") or ""),
                pdf_cell_paragraph(ln["qty"], align="right"),
                pdf_cell_paragraph(ln["rate"], align="right"),
                pdf_cell_paragraph(ln["amount"], align="right"),
                pdf_cell_paragraph(ln["tax_amount"], align="right"),
            ]
        )
    for label, value in [
        ("Subtotal", data["subtotal"]),
        ("Tax", data["tax_total"]),
        ("Discount", data["discount_amount"]),
        ("Total", data["total"]),
        ("Balance due", data["balance_due"]),
    ]:
        table_data.append(
            [
                pdf_cell_paragraph(""),
                pdf_cell_paragraph(""),
                pdf_cell_paragraph(label, align="right"),
                pdf_cell_paragraph(value, align="right"),
                pdf_cell_paragraph(""),
            ]
        )
    table = Table(table_data, colWidths=[220, 50, 70, 70, 60])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(table)
    if data.get("note_to_customer"):
        story.extend([Spacer(1, 12), pdf_cell_paragraph(data["note_to_customer"], font_size=10)])
    doc.build(story)
    return buffer.getvalue()
