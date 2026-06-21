"""Business logic for accounting-team expenses module."""

from __future__ import annotations

import csv
import io
import mimetypes
import os
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from core import bank_services
from core.audit import write_audit
from core.models import (
    BankRegisterEntry,
    BankTransactionType,
    Currency,
    Expense,
    ExpenseAttachment,
    ExpenseCategory,
    ExpenseLine,
    ExpensePaymentAccount,
    ExpensePaymentMethod,
    ExpenseTaxRate,
    Room,
)
from core.reception_services import format_room_label

FOUR_PLACES = Decimal("0.0001")
TWO_PLACES = Decimal("0.01")
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
ALLOWED_ATTACHMENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/jpg",
}


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _next_ref_no() -> int:
    current = Expense.objects.aggregate(m=Max("ref_no"))["m"] or 0
    return int(current) + 1


def _room_label(room: Room | None) -> str:
    if room is None:
        return ""
    return format_room_label(room_number=room.room_number, room_name=room.room_name, room_id=room.id)


def _category_summary(lines: list[ExpenseLine]) -> str:
    labels: list[str] = []
    for ln in lines:
        if ln.chart_account_id and ln.chart_account:
            labels.append(f"{ln.chart_account.code} {ln.chart_account.name}")
        elif ln.category_id and ln.category:
            labels.append(f"{ln.category.code} {ln.category.name}")
    if not labels:
        return ""
    if len(labels) == 1:
        return labels[0]
    return "Split"


def _expense_tx_type() -> BankTransactionType:
    row, _ = BankTransactionType.objects.get_or_create(
        name="Expense",
        defaults={"kind": "expense", "is_active": True},
    )
    return row


def post_expense_to_register(expense: Expense, user) -> None:
    from core.register_posting_services import build_expense_register_specs, replace_source_register_entries

    specs = build_expense_register_specs(expense)
    replace_source_register_entries(
        source_type=BankRegisterEntry.SOURCE_EXPENSE,
        source_id=expense.id,
        specs=specs,
        entry_date=expense.payment_date,
        transaction_type=_expense_tx_type(),
        user=user,
        ref_number=str(expense.ref_no or ""),
    )


def _line_tax(amount: Decimal, rate_percent: Decimal, tax_mode: str) -> Decimal:
    if tax_mode == Expense.TAX_OUT_OF_SCOPE or rate_percent <= 0:
        return Decimal("0")
    if tax_mode == Expense.TAX_INCLUSIVE:
        return _quantize_money(amount * rate_percent / (Decimal("100") + rate_percent))
    return _quantize_money(amount * rate_percent / Decimal("100"))


def compute_line_totals(amount: Decimal, rate_percent: Decimal, tax_mode: str) -> tuple[Decimal, Decimal, Decimal]:
    """Return (line_subtotal_before_tax, tax_amount, line_total)."""
    amount = _quantize_money(Decimal(str(amount)))
    rate = Decimal(str(rate_percent or 0))
    if tax_mode == Expense.TAX_OUT_OF_SCOPE or rate <= 0:
        return amount, Decimal("0"), amount
    if tax_mode == Expense.TAX_INCLUSIVE:
        tax = _line_tax(amount, rate, tax_mode)
        subtotal = _quantize_money(amount - tax)
        return subtotal, tax, amount
    tax = _line_tax(amount, rate, tax_mode)
    return amount, tax, _quantize_money(amount + tax)


def compute_expense_totals(
    lines: list[dict[str, Any]],
    *,
    tax_mode: str,
    currency: Currency,
) -> dict[str, Decimal]:
    subtotal = Decimal("0")
    tax_total = Decimal("0")
    total = Decimal("0")
    for row in lines:
        amount = Decimal(str(row.get("amount") or 0))
        rate = Decimal("0")
        tax_rate_id = row.get("tax_rate_id")
        if tax_rate_id:
            try:
                rate = ExpenseTaxRate.objects.get(pk=tax_rate_id).rate_percent
            except ExpenseTaxRate.DoesNotExist:
                rate = Decimal("0")
        line_sub, line_tax, line_total = compute_line_totals(amount, rate, tax_mode)
        subtotal += line_sub
        tax_total += line_tax
        total += line_total
    subtotal = _quantize_money(subtotal)
    tax_total = _quantize_money(tax_total)
    total = _quantize_money(total)
    rate_to_egp = Decimal(str(currency.conversion_rate_to_egp))
    total_egp = _quantize_money(total * rate_to_egp) if currency.code != "EGP" else total
    return {
        "subtotal": subtotal,
        "tax_total": tax_total,
        "total": total,
        "total_egp": total_egp,
    }


def _apply_expense_filters(qs, filters: dict[str, Any]):
    search = (filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(ref_no__icontains=search)
            | Q(memo__icontains=search)
            | Q(lines__description__icontains=search)
            | Q(lines__category__name__icontains=search)
            | Q(lines__category__code__icontains=search)
            | Q(payee_room__room_number__icontains=search)
            | Q(payee_room__room_name__icontains=search)
        ).distinct()
    if filters.get("date_from"):
        qs = qs.filter(payment_date__gte=filters["date_from"])
    if filters.get("date_to"):
        qs = qs.filter(payment_date__lte=filters["date_to"])
    if filters.get("payee_room_id"):
        qs = qs.filter(payee_room_id=filters["payee_room_id"])
    if filters.get("category_id"):
        qs = qs.filter(lines__category_id=filters["category_id"]).distinct()
    if filters.get("payment_account_id"):
        qs = qs.filter(payment_account_id=filters["payment_account_id"])
    if filters.get("payment_method_id"):
        qs = qs.filter(payment_method_id=filters["payment_method_id"])
    if filters.get("currency"):
        qs = qs.filter(currency__code__iexact=str(filters["currency"]))
    if filters.get("billable") in ("true", "1", True):
        qs = qs.filter(lines__billable=True).distinct()
    if filters.get("amount_min") is not None:
        qs = qs.filter(total__gte=filters["amount_min"])
    if filters.get("amount_max") is not None:
        qs = qs.filter(total__lte=filters["amount_max"])
    ordering = filters.get("ordering") or "-payment_date"
    allowed = {
        "payment_date",
        "-payment_date",
        "ref_no",
        "-ref_no",
        "total",
        "-total",
        "created_at",
        "-created_at",
        "payee_room__room_number",
        "-payee_room__room_number",
    }
    if ordering not in allowed:
        ordering = "-payment_date"
    return qs.order_by(ordering, "-id")


def serialize_expense_list_row(expense: Expense) -> dict[str, Any]:
    lines = list(expense.lines.select_related("category", "chart_account").all())
    first_line = lines[0] if len(lines) == 1 else None
    return {
        "id": expense.id,
        "ref_no": expense.ref_no,
        "payment_date": expense.payment_date.isoformat(),
        "type": "Expense",
        "payee_room_id": expense.payee_room_id,
        "payee_label": _room_label(expense.payee_room),
        "supplier_id": expense.supplier_id,
        "supplier_label": expense.supplier.display_name if expense.supplier_id and expense.supplier else "",
        "category_summary": _category_summary(lines),
        "category_id": first_line.category_id if first_line else None,
        "chart_account_id": first_line.chart_account_id if first_line else None,
        "subtotal": str(expense.subtotal),
        "tax_total": str(expense.tax_total),
        "total": str(expense.total),
        "currency_code": expense.currency.code,
        "total_egp": str(expense.total_egp),
        "payment_account_id": expense.payment_account_id,
        "payment_method_id": expense.payment_method_id,
    }


def serialize_expense_detail(expense: Expense) -> dict[str, Any]:
    lines = []
    for ln in expense.lines.select_related("category", "chart_account", "tax_rate", "project_room", "customer", "project").all():
        lines.append(
            {
                "id": ln.id,
                "category_id": ln.category_id,
                "category_label": f"{ln.category.code} {ln.category.name}" if ln.category else "",
                "chart_account_id": ln.chart_account_id,
                "chart_account_label": (
                    f"{ln.chart_account.code} {ln.chart_account.name}" if ln.chart_account else ""
                ),
                "description": ln.description,
                "line_memo": ln.line_memo,
                "amount": str(ln.amount),
                "tax_rate_id": ln.tax_rate_id,
                "tax_amount": str(ln.tax_amount),
                "billable": ln.billable,
                "customer_id": ln.customer_id,
                "project_id": ln.project_id,
                "project_room_id": ln.project_room_id,
                "project_room_label": _room_label(ln.project_room),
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
        for att in expense.attachments.all()
    ]
    return {
        "id": expense.id,
        "ref_no": expense.ref_no,
        "payee_room_id": expense.payee_room_id,
        "payee_label": _room_label(expense.payee_room),
        "supplier_id": expense.supplier_id,
        "supplier_label": expense.supplier.display_name if expense.supplier_id and expense.supplier else "",
        "payment_account_id": expense.payment_account_id,
        "payment_account_label": f"{expense.payment_account.code} {expense.payment_account.name}",
        "payment_date": expense.payment_date.isoformat(),
        "payment_method_id": expense.payment_method_id,
        "currency_id": expense.currency_id,
        "currency_code": expense.currency.code,
        "tax_mode": expense.tax_mode,
        "memo": expense.memo,
        "subtotal": str(expense.subtotal),
        "tax_total": str(expense.tax_total),
        "total": str(expense.total),
        "total_egp": str(expense.total_egp),
        "lines": lines,
        "attachments": attachments,
        "created_at": expense.created_at.isoformat(),
        "updated_at": expense.updated_at.isoformat(),
    }


def list_expenses(*, filters: dict[str, Any], page: int, limit: int) -> dict[str, Any]:
    qs = Expense.objects.select_related(
        "payee_room",
        "currency",
        "payment_account",
        "payment_method",
        "supplier",
    ).prefetch_related("lines__category")
    qs = _apply_expense_filters(qs, filters)
    total = qs.count()
    start = (page - 1) * limit
    rows = [serialize_expense_list_row(row) for row in qs[start : start + limit]]
    total_pages = max((total + limit - 1) // limit, 1)
    return {"count": total, "page": page, "limit": limit, "total_pages": total_pages, "results": rows}


def get_expense_detail(expense_id: int) -> dict[str, Any]:
    expense = (
        Expense.objects.select_related(
            "payee_room",
            "currency",
            "payment_account",
            "payment_method",
            "supplier",
        )
        .prefetch_related("lines__category", "lines__tax_rate", "lines__project_room", "attachments")
        .get(pk=expense_id)
    )
    return serialize_expense_detail(expense)


def _sync_lines(expense: Expense, lines_payload: list[dict[str, Any]], tax_mode: str) -> None:
    expense.lines.all().delete()
    for index, row in enumerate(lines_payload):
        amount = Decimal(str(row.get("amount") or 0))
        tax_rate = None
        rate_percent = Decimal("0")
        if row.get("tax_rate_id"):
            tax_rate = ExpenseTaxRate.objects.filter(pk=row["tax_rate_id"]).first()
            if tax_rate:
                rate_percent = tax_rate.rate_percent
        _, tax_amount, _ = compute_line_totals(amount, rate_percent, tax_mode)
        chart_account_id = row.get("chart_account_id") or None
        category_id = row.get("category_id") or None
        if chart_account_id:
            category_id = None
        ExpenseLine.objects.create(
            expense=expense,
            category_id=category_id,
            chart_account_id=chart_account_id,
            description=(row.get("description") or "")[:500],
            line_memo=(row.get("line_memo") or "")[:500],
            amount=_quantize_money(amount),
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            billable=bool(row.get("billable")),
            customer_id=row.get("customer_id") or None,
            project_id=row.get("project_id") or None,
            project_room_id=row.get("project_room_id") or None,
            sort_order=row.get("sort_order", index),
        )


def _serialize_expense_import_stub(expense: Expense) -> dict[str, Any]:
    """Minimal expense payload for bulk import (avoids heavy select_related detail)."""
    payment_date = expense.payment_date
    if hasattr(payment_date, "isoformat"):
        payment_date = payment_date.isoformat()
    return {
        "id": expense.id,
        "ref_no": expense.ref_no,
        "total": str(expense.total),
        "payment_date": str(payment_date),
    }


@transaction.atomic
def create_expense(
    payload: dict[str, Any],
    user,
    *,
    import_mode: bool = False,
    post_to_register: bool = True,
) -> dict[str, Any]:
    from core.models import BankAccount

    if not BankAccount.objects.filter(pk=payload["payment_account_id"]).exists():
        raise ValueError("Payment account not found in chart of accounts.")
    currency = Currency.objects.get(pk=payload["currency_id"])
    lines = payload.get("lines") or [{}]
    totals = compute_expense_totals(lines, tax_mode=payload.get("tax_mode", Expense.TAX_EXCLUSIVE), currency=currency)
    expense = Expense.objects.create(
        ref_no=payload.get("ref_no") or _next_ref_no(),
        payee_room_id=payload.get("payee_room_id") or None,
        supplier_id=payload.get("supplier_id") or None,
        payment_account_id=payload["payment_account_id"],
        payment_date=payload["payment_date"],
        payment_method_id=payload.get("payment_method_id") or None,
        currency=currency,
        tax_mode=payload.get("tax_mode", Expense.TAX_EXCLUSIVE),
        memo=(payload.get("memo") or "")[:5000],
        subtotal=totals["subtotal"],
        tax_total=totals["tax_total"],
        total=totals["total"],
        total_egp=totals["total_egp"],
        created_by=user,
        updated_by=user,
    )
    _sync_lines(expense, lines, expense.tax_mode)
    should_post_register = post_to_register and not payload.get("skip_register_post")
    if should_post_register:
        post_expense_to_register(expense, user)
        bank_services._RECEPTIONIST_TOTAL_CACHE.clear()
    write_audit(
        action="expense_create",
        user=user,
        resource_type="expense",
        resource_id=str(expense.id),
        detail=f"ref_no={expense.ref_no} total={expense.total}",
    )
    if import_mode or payload.get("import_mode"):
        return _serialize_expense_import_stub(expense)
    return get_expense_detail(expense.id)


@transaction.atomic
def update_expense(expense_id: int, payload: dict[str, Any], user) -> dict[str, Any]:
    expense = Expense.objects.select_related("currency").get(pk=expense_id)
    currency_id = payload.get("currency_id", expense.currency_id)
    currency = Currency.objects.get(pk=currency_id)
    lines = payload.get("lines") or list(expense.lines.values())
    tax_mode = payload.get("tax_mode", expense.tax_mode)
    totals = compute_expense_totals(lines, tax_mode=tax_mode, currency=currency)

    if payload.get("ref_no") is not None:
        expense.ref_no = payload["ref_no"]
    expense.payee_room_id = payload.get("payee_room_id", expense.payee_room_id)
    if "supplier_id" in payload:
        expense.supplier_id = payload.get("supplier_id") or None
    expense.payment_account_id = payload.get("payment_account_id", expense.payment_account_id)
    expense.payment_date = payload.get("payment_date", expense.payment_date)
    expense.payment_method_id = payload.get("payment_method_id", expense.payment_method_id)
    expense.currency = currency
    expense.tax_mode = tax_mode
    expense.memo = (payload.get("memo", expense.memo) or "")[:5000]
    expense.subtotal = totals["subtotal"]
    expense.tax_total = totals["tax_total"]
    expense.total = totals["total"]
    expense.total_egp = totals["total_egp"]
    expense.updated_by = user
    expense.save()

    if "lines" in payload:
        _sync_lines(expense, lines, tax_mode)
    if not payload.get("skip_register_post"):
        post_expense_to_register(expense, user)
        bank_services._RECEPTIONIST_TOTAL_CACHE.clear()

    write_audit(
        action="expense_update",
        user=user,
        resource_type="expense",
        resource_id=str(expense.id),
        detail=f"ref_no={expense.ref_no} total={expense.total}",
    )
    return get_expense_detail(expense.id)


@transaction.atomic
def delete_expense(expense_id: int, user) -> None:
    expense = Expense.objects.get(pk=expense_id)
    ref_no = expense.ref_no
    BankRegisterEntry.objects.filter(
        source_type=BankRegisterEntry.SOURCE_EXPENSE,
        source_id=expense.id,
    ).delete()
    bank_services._RECEPTIONIST_TOTAL_CACHE.clear()
    for att in expense.attachments.all():
        if att.file and os.path.isfile(att.file.path):
            os.remove(att.file.path)
    expense.delete()
    write_audit(
        action="expense_delete",
        user=user,
        resource_type="expense",
        resource_id=str(expense_id),
        detail=f"ref_no={ref_no}",
    )


@transaction.atomic
def bulk_delete_expenses(expense_ids: list[int], user) -> int:
    deleted = 0
    for expense_id in expense_ids:
        delete_expense(expense_id, user)
        deleted += 1
    return deleted


@transaction.atomic
def update_listing_category(expense_id: int, category_id: int | None, user) -> dict[str, Any]:
    expense = Expense.objects.get(pk=expense_id)
    lines = list(expense.lines.all())
    if not lines:
        ExpenseLine.objects.create(expense=expense, category_id=category_id, amount=Decimal("0"), sort_order=0)
    else:
        lines[0].category_id = category_id
        lines[0].save(update_fields=["category_id"])
    expense.updated_by = user
    expense.save(update_fields=["updated_by", "updated_at"])
    return serialize_expense_list_row(
        Expense.objects.select_related("payee_room", "currency", "payment_account").prefetch_related("lines__category").get(pk=expense_id)
    )


def _expenses_export_rows(filters: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    headers = ["Date", "Type", "No.", "Payee", "Supplier", "Category", "Subtotal", "Tax", "Total", "Currency", "Total EGP"]
    qs = Expense.objects.select_related("payee_room", "currency", "supplier").prefetch_related("lines__category")
    qs = _apply_expense_filters(qs, filters)
    rows: list[list[Any]] = []
    for expense in qs[:5000]:
        lines = list(expense.lines.all())
        rows.append(
            [
                expense.payment_date.isoformat(),
                "Expense",
                expense.ref_no,
                _room_label(expense.payee_room),
                expense.supplier.display_name if expense.supplier_id and expense.supplier else "",
                _category_summary(lines),
                expense.subtotal,
                expense.tax_total,
                expense.total,
                expense.currency.code,
                expense.total_egp,
            ]
        )
    return headers, rows


def export_expenses_csv(filters: dict[str, Any]) -> str:
    from core.export_services import build_csv_text

    headers, rows = _expenses_export_rows(filters)
    return build_csv_text(headers, rows)


def export_expenses_xlsx(filters: dict[str, Any]) -> bytes:
    from core.export_services import build_xlsx_bytes

    headers, rows = _expenses_export_rows(filters)
    return build_xlsx_bytes(headers, rows)


def export_expenses_pdf(filters: dict[str, Any]) -> bytes:
    from core.export_services import build_tabular_pdf_bytes

    headers, rows = _expenses_export_rows(filters)
    return build_tabular_pdf_bytes(title="Expenses", headers=headers, rows=rows)


def save_attachment(expense_id: int, uploaded_file, user) -> dict[str, Any]:
    if uploaded_file.size > MAX_ATTACHMENT_BYTES:
        raise ValueError("File exceeds 20 MB limit.")
    content_type = uploaded_file.content_type or mimetypes.guess_type(uploaded_file.name)[0] or ""
    if content_type not in ALLOWED_ATTACHMENT_TYPES:
        raise ValueError("Allowed types: PDF, JPEG, PNG.")
    expense = Expense.objects.get(pk=expense_id)
    att = ExpenseAttachment.objects.create(
        expense=expense,
        file=uploaded_file,
        original_name=uploaded_file.name[:255],
        size_bytes=uploaded_file.size,
        uploaded_by=user,
    )
    return {
        "id": att.id,
        "original_name": att.original_name,
        "size_bytes": att.size_bytes,
        "url": att.file.url,
        "uploaded_at": att.uploaded_at.isoformat(),
    }


def delete_attachment(attachment_id: int, user) -> None:
    att = ExpenseAttachment.objects.select_related("expense").get(pk=attachment_id)
    expense_id = att.expense_id
    if att.file and os.path.isfile(att.file.path):
        os.remove(att.file.path)
    att.delete()
    write_audit(
        action="expense_attachment_delete",
        user=user,
        resource_type="expense",
        resource_id=str(expense_id),
        detail=f"attachment_id={attachment_id}",
    )


# --- Master data helpers ---

def serialize_payment_account(row: ExpensePaymentAccount) -> dict[str, Any]:
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "currency_id": row.currency_id,
        "currency_code": row.currency.code,
        "is_active": row.is_active,
        "updated_at": row.updated_at.isoformat(),
        "updated_by_name": _user_display(row.updated_by),
    }


def serialize_category(row: ExpenseCategory) -> dict[str, Any]:
    parent_label = f"{row.parent.code} {row.parent.name}" if row.parent else ""
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "parent_id": row.parent_id,
        "parent_label": parent_label,
        "is_active": row.is_active,
        "updated_at": row.updated_at.isoformat(),
        "updated_by_name": _user_display(row.updated_by),
    }


def serialize_tax_rate(row: ExpenseTaxRate) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "rate_percent": str(row.rate_percent),
        "is_active": row.is_active,
        "updated_at": row.updated_at.isoformat(),
    }


def serialize_payment_method(row: ExpensePaymentMethod) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "is_active": row.is_active}


def _user_display(user) -> str:
    if user is None:
        return ""
    first = getattr(user, "firstname", "") or ""
    last = getattr(user, "lastname", "") or ""
    name = f"{first} {last}".strip()
    return name or getattr(user, "email", "") or str(user.pk)


def seed_expense_defaults() -> None:
    """Idempotent seed for payment account, tax rates, payment methods."""
    from core.services import ensure_egp_row

    ensure_egp_row()
    egp = Currency.objects.filter(code="EGP").first()
    if egp and not ExpensePaymentAccount.objects.filter(code="11107").exists():
        ExpensePaymentAccount.objects.create(code="11107", name="Units Rental Revenue", currency=egp, is_active=True)
    for name, rate in [("VAT 14%", Decimal("14")), ("0%", Decimal("0"))]:
        ExpenseTaxRate.objects.get_or_create(name=name, defaults={"rate_percent": rate, "is_active": True})
    for name in ["Cash", "Cheque", "Credit Card", "Direct Debit", "Instapay", "Visa"]:
        ExpensePaymentMethod.objects.get_or_create(name=name, defaults={"is_active": True})
