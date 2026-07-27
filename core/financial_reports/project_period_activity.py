"""Period-scoped project income/cost activity shared by project reports."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.financial_reports.account_scope import (
    account_scope_codes,
    scoped_bill_ids,
    scoped_expense_ids,
    scoped_invoice_ids,
    scoped_register_source_ids,
)
from core.models import BillCategoryLine, BillItemLine, ExpenseLine, Invoice, JournalEntryLine
from core.project_services import _project_invoice_label_filters

TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _to_egp(value, currency_code: str, exchange_rate) -> Decimal:
    amount = Decimal(str(value or "0"))
    if (currency_code or "EGP").upper() != "EGP":
        amount *= Decimal(str(exchange_rate or "1"))
    return _quantize(amount)


def _expense_line_egp(line: ExpenseLine) -> Decimal:
    expense_total = Decimal(str(line.expense.total or "0"))
    if expense_total:
        effective_rate = Decimal(str(line.expense.total_egp or "0")) / expense_total
    else:
        effective_rate = Decimal("1")
    if effective_rate <= 0 and line.expense.currency_id:
        effective_rate = Decimal(str(line.expense.currency.conversion_rate_to_egp or "1"))
    return _to_egp(
        line.amount,
        line.expense.currency.code if line.expense.currency_id else "EGP",
        effective_rate,
    )


def collect_project_period_activity(
    project,
    from_date: date,
    to_date: date,
    *,
    params: Any | None = None,
) -> list[dict[str, Any]]:
    """Collect the same linked sources as project_summary, constrained to a date range."""
    rows: list[dict[str, Any]] = []
    has_scope = bool(account_scope_codes(params)) if params is not None else False

    journals = JournalEntryLine.objects.filter(
        project_id=project.id,
        journal_entry__journal_date__gte=from_date,
        journal_entry__journal_date__lte=to_date,
        journal_entry__voided_at__isnull=True,
        journal_entry__is_posted=True,
    ).select_related("journal_entry", "journal_entry__currency", "bank_account")
    if has_scope:
        scoped_journal_ids = scoped_register_source_ids(params, source_type="journal")
        journals = journals.filter(bank_account__code__in=account_scope_codes(params)) | journals.filter(
            journal_entry_id__in=scoped_journal_ids
        )
        journals = journals.distinct().select_related("journal_entry", "journal_entry__currency", "bank_account")
    for line in journals:
        currency_code = line.journal_entry.currency.code if line.journal_entry.currency_id else "EGP"
        income = _to_egp(line.credit, currency_code, line.journal_entry.exchange_rate)
        costs = _to_egp(line.debit, currency_code, line.journal_entry.exchange_rate)
        rows.append(
            {
                "id": f"journal:{line.id}",
                "date": line.journal_entry.journal_date,
                "type": "Journal Entry",
                "reference": f"JE-{line.journal_entry.journal_no}",
                "description": line.description or line.journal_entry.memo or "",
                "account": f"{line.bank_account.code} {line.bank_account.name}".strip(),
                "income": income,
                "costs": costs,
            }
        )

    invoice_filter = _project_invoice_label_filters(project)
    invoices = (
        Invoice.objects.filter(
            invoice_filter,
            invoice_date__gte=from_date,
            invoice_date__lte=to_date,
        ).select_related("currency").prefetch_related("lines")
        if invoice_filter
        else Invoice.objects.none()
    )
    if has_scope:
        invoices = invoices.filter(id__in=scoped_invoice_ids(params))
    for invoice in invoices:
        amount = sum((Decimal(str(line.amount or "0")) for line in invoice.lines.all()), Decimal("0"))
        if amount == Decimal("0"):
            amount = Decimal(str(invoice.subtotal or invoice.total or "0")) - Decimal(
                str(invoice.discount_amount or "0")
            )
        rows.append(
            {
                "id": f"invoice:{invoice.id}",
                "date": invoice.invoice_date,
                "type": "Invoice",
                "reference": invoice.invoice_no or str(invoice.id),
                "description": invoice.memo or invoice.customer_unit_label or "",
                "account": "",
                "income": _to_egp(
                    amount,
                    invoice.currency.code if invoice.currency_id else "EGP",
                    invoice.exchange_rate,
                ),
                "costs": Decimal("0"),
            }
        )

    expenses = ExpenseLine.objects.filter(
        project_id=project.id,
        expense__payment_date__gte=from_date,
        expense__payment_date__lte=to_date,
    ).select_related("expense", "expense__currency", "chart_account")
    if has_scope:
        expenses = expenses.filter(expense_id__in=scoped_expense_ids(params))
    for line in expenses:
        rows.append(
            {
                "id": f"expense:{line.id}",
                "date": line.expense.payment_date,
                "type": "Expense",
                "reference": str(line.expense.ref_no or line.expense_id),
                "description": line.description or line.expense.memo or "",
                "account": (
                    f"{line.chart_account.code} {line.chart_account.name}".strip()
                    if line.chart_account_id
                    else ""
                ),
                "income": Decimal("0"),
                "costs": _expense_line_egp(line),
            }
        )

    for model, prefix in ((BillCategoryLine, "bill-category"), (BillItemLine, "bill-item")):
        lines = model.objects.filter(
            project_id=project.id,
            bill__bill_date__gte=from_date,
            bill__bill_date__lte=to_date,
        ).select_related("bill", "bill__currency", "bill__supplier")
        if has_scope:
            lines = lines.filter(bill_id__in=scoped_bill_ids(params))
        for line in lines:
            description = line.description or line.bill.memo or ""
            supplier = line.bill.supplier.display_name if line.bill.supplier_id else ""
            rows.append(
                {
                    "id": f"{prefix}:{line.id}",
                    "date": line.bill.bill_date,
                    "type": "Bill",
                    "reference": line.bill.bill_no or str(line.bill_id),
                    "description": description or supplier,
                    "account": "",
                    "income": Decimal("0"),
                    "costs": _to_egp(
                        line.amount,
                        line.bill.currency.code if line.bill.currency_id else "EGP",
                        line.bill.exchange_rate,
                    ),
                }
            )

    for row in rows:
        row["profit"] = _quantize(row["income"] - row["costs"])
    rows.sort(key=lambda row: (row["date"], row["type"], row["id"]))
    return rows


def summarize_project_period(
    project,
    from_date: date,
    to_date: date,
    *,
    params: Any | None = None,
) -> dict[str, Decimal]:
    rows = collect_project_period_activity(project, from_date, to_date, params=params)
    income = _quantize(sum((row["income"] for row in rows), Decimal("0")))
    costs = _quantize(sum((row["costs"] for row in rows), Decimal("0")))
    return {
        "income": income,
        "costs": costs,
        "profit": _quantize(income - costs),
    }
