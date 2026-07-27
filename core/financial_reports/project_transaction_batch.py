"""Batched project transaction collection for hierarchy reports.

The interactive project page builds one project's rows at a time. That is fine
for a single project, but report pages can render hundreds of projects at once.
This module keeps the same row shape and dedup behavior while collecting each
source in bulk.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any, Iterable

from django.db.models import Sum

from core.financial_reports.account_scope import (
    account_scope_codes,
    scoped_bill_ids,
    scoped_expense_ids,
    scoped_invoice_ids,
    scoped_register_source_ids,
)
from core.models import (
    BillCategoryLine,
    BillItemLine,
    CustomerProject,
    ExpenseLine,
    Invoice,
    InvoiceLine,
    InvoicePayment,
    InvoicePaymentLine,
    JournalEntryLine,
)
from core.project_gl_index_services import load_project_gl_cache
from core.project_services import (
    _account_full_name,
    _posting_flag,
    _project_transaction_dedup_key,
    resolve_project_ref_token,
)

TWO = Decimal("0.01")


def _quantize(value: Decimal | str | int | None) -> Decimal:
    return Decimal(str(value or "0")).quantize(TWO)


def _parse_iso_date(value: str | date | None) -> date | None:
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    return date.fromisoformat(text[:10])


def _date_in_range(value: str, start: str, end: str) -> bool:
    day = str(value or "")[:10]
    if start and day < start[:10]:
        return False
    if end and day > end[:10]:
        return False
    return True


def _matches_search(row: dict[str, Any], term: str) -> bool:
    if not term:
        return True
    needle = term.lower()
    return (
        needle in str(row.get("memo") or "").lower()
        or needle in str(row.get("name") or "").lower()
        or needle in str(row.get("number") or "").lower()
        or needle in str(row.get("type") or "").lower()
    )


def _sort_project_rows(rows: list[dict[str, Any]], ordering: str) -> list[dict[str, Any]]:
    reverse = ordering.startswith("-")
    sort_key = ordering.lstrip("-") or "date"
    if sort_key not in {"date", "amount", "type", "number", "name"}:
        sort_key = "date"

    def _sort_value(row: dict[str, Any]) -> Any:
        if sort_key == "amount":
            return Decimal(str(row.get("amount") or "0"))
        return row.get(sort_key) or ""

    return sorted(rows, key=lambda row: (_sort_value(row), row["id"]), reverse=reverse)


def _add_row(
    rows_by_project: dict[int, list[dict[str, Any]]],
    seen_by_project: dict[int, set[tuple[str, str, str]]],
    project_id: int,
    row: dict[str, Any],
) -> None:
    key = _project_transaction_dedup_key(row)
    if key in seen_by_project[project_id]:
        return
    seen_by_project[project_id].add(key)
    rows_by_project[project_id].append(row)


def _project_label_indexes(
    projects: Iterable[CustomerProject],
) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    exact: dict[str, set[int]] = defaultdict(set)
    by_ref_token: dict[str, set[int]] = defaultdict(set)
    for project in projects:
        labels = {
            (project.name or "").strip(),
            (project.external_ref or "").strip(),
            resolve_project_ref_token(project).strip(),
        }
        for label in labels:
            if label:
                exact[label.lower()].add(project.id)
        ref_token = resolve_project_ref_token(project).strip().lower()
        if ref_token:
            by_ref_token[ref_token].add(project.id)
    return exact, by_ref_token


def _project_ids_for_label(
    label: str,
    exact: dict[str, set[int]],
    by_ref_token: dict[str, set[int]],
) -> set[int]:
    raw = (label or "").strip()
    if not raw:
        return set()
    matched: set[int] = set(exact.get(raw.lower(), set()))
    if raw.lower() in by_ref_token:
        matched.update(by_ref_token[raw.lower()])
    unit_match = re.search(r"(^|[^0-9A-Za-z])unit\s*#*\s*(\d+[a-zA-Z]?)([^0-9A-Za-z]|$)", raw, re.I)
    if unit_match:
        matched.update(by_ref_token.get(unit_match.group(2).lower(), set()))
    return matched


def _ar_account_name(currency_id: int | None, cache: dict[int | None, str]) -> str:
    if currency_id not in cache:
        try:
            from core.register_posting_services import resolve_ar_account

            cache[currency_id] = _account_full_name(resolve_ar_account(currency_id))
        except Exception:
            cache[currency_id] = ""
    return cache[currency_id]


def collect_project_transactions_bulk(
    projects: Iterable[CustomerProject],
    *,
    search: str = "",
    date_from: str | date | None = "",
    date_to: str | date | None = "",
    ordering: str = "date",
    params: Any | None = None,
) -> dict[int, list[dict[str, Any]]]:
    """Return ``project_id -> transaction rows`` using batched source queries."""
    project_list = list(projects)
    project_ids = [project.id for project in project_list]
    if not project_ids:
        return {}

    start_date = _parse_iso_date(date_from)
    end_date = _parse_iso_date(date_to)
    start_text = start_date.isoformat() if start_date else ""
    end_text = end_date.isoformat() if end_date else ""
    search_text = (search or "").strip()

    rows_by_project: dict[int, list[dict[str, Any]]] = defaultdict(list)
    seen_by_project: dict[int, set[tuple[str, str, str]]] = defaultdict(set)
    has_scope = bool(account_scope_codes(params)) if params is not None else False

    journal_qs = JournalEntryLine.objects.filter(
        project_id__in=project_ids,
        journal_entry__voided_at__isnull=True,
    ).select_related("journal_entry", "journal_entry__currency", "bank_account")
    if start_date:
        journal_qs = journal_qs.filter(journal_entry__journal_date__gte=start_date)
    if end_date:
        journal_qs = journal_qs.filter(journal_entry__journal_date__lte=end_date)
    if has_scope:
        scoped_journal_ids = scoped_register_source_ids(params, source_type="journal")
        journal_qs = journal_qs.filter(bank_account__code__in=account_scope_codes(params)) | journal_qs.filter(
            journal_entry_id__in=scoped_journal_ids
        )
        journal_qs = journal_qs.distinct().select_related("journal_entry", "journal_entry__currency", "bank_account")
    for line in journal_qs:
        entry = line.journal_entry
        amount = line.debit if line.debit > 0 else line.credit
        _add_row(
            rows_by_project,
            seen_by_project,
            line.project_id,
            {
                "id": f"je-{line.id}",
                "date": entry.journal_date.isoformat(),
                "type": "Journal Entry",
                "number": str(entry.journal_no),
                "name": line.description or entry.memo or "",
                "memo": entry.memo or "",
                "amount": str(_quantize(amount)),
                "currency_code": entry.currency.code if entry.currency_id else "EGP",
                "status": "Posted" if entry.is_posted else "Draft",
                "posting": _posting_flag("Posted" if entry.is_posted else "Draft"),
                "account_full_name": _account_full_name(line.bank_account),
                "source": "journal",
                "source_id": entry.id,
            },
        )

    expense_qs = ExpenseLine.objects.filter(project_id__in=project_ids).select_related(
        "expense", "expense__currency", "expense__supplier", "chart_account"
    )
    if start_date:
        expense_qs = expense_qs.filter(expense__payment_date__gte=start_date)
    if end_date:
        expense_qs = expense_qs.filter(expense__payment_date__lte=end_date)
    if has_scope:
        expense_qs = expense_qs.filter(expense_id__in=scoped_expense_ids(params))
    for line in expense_qs:
        expense = line.expense
        _add_row(
            rows_by_project,
            seen_by_project,
            line.project_id,
            {
                "id": f"exp-{line.id}",
                "date": expense.payment_date.isoformat(),
                "type": "Expense",
                "number": expense.ref_no or "",
                "name": (
                    expense.supplier.display_name
                    if expense.supplier_id
                    else (line.description or expense.memo or "")
                ),
                "memo": line.description or expense.memo or "",
                "amount": str(_quantize(line.amount)),
                "currency_code": expense.currency.code if expense.currency_id else "EGP",
                "status": "Posted",
                "posting": "Yes",
                "account_full_name": _account_full_name(line.chart_account),
                "source": "expense",
                "source_id": expense.id,
            },
        )

    bill_category_qs = BillCategoryLine.objects.filter(project_id__in=project_ids).select_related(
        "bill", "bill__currency", "bill__supplier", "chart_account"
    )
    if start_date:
        bill_category_qs = bill_category_qs.filter(bill__bill_date__gte=start_date)
    if end_date:
        bill_category_qs = bill_category_qs.filter(bill__bill_date__lte=end_date)
    if has_scope:
        bill_category_qs = bill_category_qs.filter(bill_id__in=scoped_bill_ids(params))
    for line in bill_category_qs:
        bill = line.bill
        _add_row(
            rows_by_project,
            seen_by_project,
            line.project_id,
            {
                "id": f"bill-cat-{line.id}",
                "date": bill.bill_date.isoformat(),
                "type": "Bill",
                "number": bill.bill_no or "",
                "name": bill.supplier.display_name if bill.supplier_id else "",
                "memo": line.description or bill.memo or "",
                "amount": str(_quantize(line.amount)),
                "currency_code": bill.currency.code if bill.currency_id else "EGP",
                "status": bill.status,
                "posting": _posting_flag(bill.status),
                "account_full_name": _account_full_name(line.chart_account),
                "source": "bill",
                "source_id": bill.id,
            },
        )

    bill_item_qs = BillItemLine.objects.filter(project_id__in=project_ids).select_related(
        "bill", "bill__currency", "bill__supplier"
    )
    if start_date:
        bill_item_qs = bill_item_qs.filter(bill__bill_date__gte=start_date)
    if end_date:
        bill_item_qs = bill_item_qs.filter(bill__bill_date__lte=end_date)
    if has_scope:
        bill_item_qs = bill_item_qs.filter(bill_id__in=scoped_bill_ids(params))
    for line in bill_item_qs:
        bill = line.bill
        _add_row(
            rows_by_project,
            seen_by_project,
            line.project_id,
            {
                "id": f"bill-item-{line.id}",
                "date": bill.bill_date.isoformat(),
                "type": "Bill",
                "number": bill.bill_no or "",
                "name": bill.supplier.display_name if bill.supplier_id else "",
                "memo": line.description or bill.memo or "",
                "amount": str(_quantize(line.amount)),
                "currency_code": bill.currency.code if bill.currency_id else "EGP",
                "status": bill.status,
                "posting": _posting_flag(bill.status),
                "account_full_name": _account_full_name(getattr(line, "chart_account", None)),
                "source": "bill",
                "source_id": bill.id,
            },
        )

    exact_labels, labels_by_ref = _project_label_indexes(project_list)
    invoice_project_ids: dict[int, set[int]] = defaultdict(set)
    ar_cache: dict[int | None, str] = {}
    invoice_qs = (
        Invoice.objects.exclude(customer_unit_label__isnull=True)
        .exclude(customer_unit_label="")
        .select_related("currency")
        .annotate(line_amount=Sum("lines__amount"))
    )
    if has_scope:
        invoice_qs = invoice_qs.filter(id__in=scoped_invoice_ids(params))
    for invoice in invoice_qs:
        matched_project_ids = _project_ids_for_label(invoice.customer_unit_label, exact_labels, labels_by_ref)
        if not matched_project_ids:
            continue
        invoice_project_ids[invoice.id].update(matched_project_ids)
        if not _date_in_range(invoice.invoice_date.isoformat(), start_text, end_text):
            continue
        amount = _quantize(invoice.line_amount if invoice.line_amount is not None else invoice.total)
        for project_id in matched_project_ids:
            _add_row(
                rows_by_project,
                seen_by_project,
                project_id,
                {
                    "id": f"inv-{invoice.id}",
                    "date": invoice.invoice_date.isoformat(),
                    "type": "Invoice",
                    "number": invoice.invoice_no or "",
                    "name": invoice.customer_unit_label or "",
                    "memo": invoice.memo or "",
                    "amount": str(amount),
                    "currency_code": invoice.currency.code if invoice.currency_id else "EGP",
                    "status": invoice.status,
                    "posting": _posting_flag(invoice.status),
                    "account_full_name": _ar_account_name(invoice.currency_id, ar_cache),
                    "source": "invoice",
                    "source_id": invoice.id,
                },
            )

    payment_projects: dict[int, set[int]] = defaultdict(set)
    if invoice_project_ids:
        for payment_id, invoice_id in InvoicePaymentLine.objects.filter(
            invoice_id__in=invoice_project_ids.keys()
        ).values_list("invoice_payment_id", "invoice_id"):
            payment_projects[payment_id].update(invoice_project_ids.get(invoice_id, set()))

    direct_payment_qs = InvoicePayment.objects.exclude(customer_unit_label__isnull=True).exclude(
        customer_unit_label=""
    )
    if start_date:
        direct_payment_qs = direct_payment_qs.filter(payment_date__gte=start_date)
    if end_date:
        direct_payment_qs = direct_payment_qs.filter(payment_date__lte=end_date)
    for payment in direct_payment_qs.only("id", "customer_unit_label"):
        payment_projects[payment.id].update(
            _project_ids_for_label(payment.customer_unit_label, exact_labels, labels_by_ref)
        )

    payment_qs = InvoicePayment.objects.filter(id__in=payment_projects.keys()).select_related(
        "currency", "deposit_account"
    )
    if start_date:
        payment_qs = payment_qs.filter(payment_date__gte=start_date)
    if end_date:
        payment_qs = payment_qs.filter(payment_date__lte=end_date)
    if has_scope:
        scoped_payment_ids = scoped_register_source_ids(params, source_type="invoice_payment")
        payment_qs = payment_qs.filter(id__in=scoped_payment_ids)
    for payment in payment_qs:
        amount = _quantize(payment.amount_received or payment.amount_applied)
        for project_id in payment_projects.get(payment.id, set()):
            _add_row(
                rows_by_project,
                seen_by_project,
                project_id,
                {
                    "id": f"invpay-{payment.id}",
                    "date": payment.payment_date.isoformat(),
                    "type": "Payment",
                    "number": payment.reference_no or "",
                    "name": payment.customer_unit_label or "",
                    "memo": payment.memo or "",
                    "amount": str(amount),
                    "currency_code": payment.currency.code if payment.currency_id else "EGP",
                    "status": "Posted",
                    "posting": "Yes",
                    "account_full_name": _account_full_name(payment.deposit_account),
                    "source": "invoice_payment",
                    "source_id": payment.id,
                },
            )

    for project_id in project_ids:
        for row in load_project_gl_cache(project_id):
            if has_scope:
                continue
            if not _date_in_range(str(row.get("date") or ""), start_text, end_text):
                continue
            _add_row(rows_by_project, seen_by_project, project_id, row)

    return {
        project_id: _sort_project_rows(
            [row for row in rows if _matches_search(row, search_text)],
            ordering,
        )
        for project_id, rows in rows_by_project.items()
    }
