"""Profit and loss summarized by customer."""

from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db.models import Q

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import (
    account_scope_codes,
    account_scope_meta,
    scoped_bill_ids,
    scoped_expense_ids,
    scoped_invoice_ids,
    scoped_register_source_ids,
)
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.profit_loss import PL_INCOME_SECTION, _pl_bucket
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import (
    BillCategoryLine,
    BillItemLine,
    Customer,
    CustomerProject,
    ExpenseLine,
    Invoice,
    JournalEntryLine,
)

REPORT_ID = "profit_loss_by_customer"
TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _to_egp(value: Any, currency_code: str, exchange_rate: Any) -> Decimal:
    amount = Decimal(str(value or "0"))
    if (currency_code or "EGP").upper() != "EGP":
        amount *= Decimal(str(exchange_rate or "1"))
    return _quantize(amount)


def _customer_id(project_id: int | None, direct_id: int | None, project_customers: dict[int, int]) -> int | None:
    if project_id and project_id in project_customers:
        return project_customers[project_id]
    return direct_id


def run_profit_loss_by_customer(params: BaseReportParams) -> dict[str, Any]:
    """Aggregate document and linked journal income/costs by customer in EGP."""
    customers = {
        row.id: (row.display_name or row.name or f"Customer {row.id}")
        for row in Customer.objects.filter(is_active=True).only("id", "display_name", "name")
    }
    projects = list(
        CustomerProject.objects.filter(is_active=True).only(
            "id", "customer_id", "room_id", "name", "external_ref"
        )
    )
    project_customers = {project.id: project.customer_id for project in projects}
    room_customers = {
        project.room_id: project.customer_id for project in projects if project.room_id
    }
    label_customers: dict[str, int] = {}
    for project in projects:
        for label in (project.name, project.external_ref):
            if label and label.strip():
                label_customers.setdefault(label.strip().casefold(), project.customer_id)
    for customer_id, label in customers.items():
        label_customers.setdefault(label.strip().casefold(), customer_id)

    buckets: dict[int | None, dict[str, Decimal]] = defaultdict(
        lambda: {"income": Decimal("0"), "costs": Decimal("0")}
    )
    has_scope = bool(account_scope_codes(params))

    invoices = Invoice.objects.filter(
        invoice_date__gte=params.from_date,
        invoice_date__lte=params.to_date,
    ).select_related("currency").prefetch_related("lines")
    if has_scope:
        invoices = invoices.filter(id__in=scoped_invoice_ids(params))
    for invoice in invoices.iterator(chunk_size=500):
        customer_id = room_customers.get(invoice.customer_room_id)
        if customer_id is None:
            customer_id = label_customers.get((invoice.customer_unit_label or "").strip().casefold())
        line_amount = sum((Decimal(str(line.amount or "0")) for line in invoice.lines.all()), Decimal("0"))
        if line_amount == Decimal("0"):
            line_amount = Decimal(str(invoice.subtotal or invoice.total or "0")) - Decimal(
                str(invoice.discount_amount or "0")
            )
        buckets[customer_id]["income"] += _to_egp(
            line_amount,
            invoice.currency.code if invoice.currency_id else "EGP",
            invoice.exchange_rate,
        )

    expense_lines = ExpenseLine.objects.filter(
        Q(customer_id__isnull=False) | Q(project_id__isnull=False),
        expense__payment_date__gte=params.from_date,
        expense__payment_date__lte=params.to_date,
    ).select_related("expense__currency")
    if has_scope:
        expense_lines = expense_lines.filter(expense_id__in=scoped_expense_ids(params))
    for line in expense_lines.iterator(chunk_size=1000):
        customer_id = _customer_id(line.project_id, line.customer_id, project_customers)
        expense_total = Decimal(str(line.expense.total or "0"))
        effective_rate = (
            Decimal(str(line.expense.total_egp or "0")) / expense_total
            if expense_total
            else Decimal("1")
        )
        buckets[customer_id]["costs"] += _to_egp(
            line.amount,
            line.expense.currency.code if line.expense.currency_id else "EGP",
            effective_rate,
        )

    for model, date_field in (
        (BillCategoryLine, "bill__bill_date"),
        (BillItemLine, "bill__bill_date"),
    ):
        lines = model.objects.filter(
            Q(customer_id__isnull=False) | Q(project_id__isnull=False),
            **{
                f"{date_field}__gte": params.from_date,
                f"{date_field}__lte": params.to_date,
            },
        ).select_related("bill__currency")
        if has_scope:
            lines = lines.filter(bill_id__in=scoped_bill_ids(params))
        for line in lines.iterator(chunk_size=1000):
            customer_id = _customer_id(line.project_id, line.customer_id, project_customers)
            buckets[customer_id]["costs"] += _to_egp(
                line.amount,
                line.bill.currency.code if line.bill.currency_id else "EGP",
                line.bill.exchange_rate,
            )

    journal_lines = JournalEntryLine.objects.filter(
        Q(customer_id__isnull=False) | Q(project_id__isnull=False),
        journal_entry__journal_date__gte=params.from_date,
        journal_entry__journal_date__lte=params.to_date,
        journal_entry__voided_at__isnull=True,
        journal_entry__is_posted=True,
    ).select_related("journal_entry__currency", "bank_account")
    if has_scope:
        scoped_journal_ids = scoped_register_source_ids(params, source_type="journal")
        journal_lines = journal_lines.filter(bank_account__code__in=account_scope_codes(params)) | journal_lines.filter(
            journal_entry_id__in=scoped_journal_ids
        )
        journal_lines = journal_lines.distinct().select_related("journal_entry__currency", "bank_account")
    for line in journal_lines.iterator(chunk_size=1000):
        bucket = _pl_bucket(line.bank_account.account_type)
        if bucket is None:
            continue
        customer_id = _customer_id(line.project_id, line.customer_id, project_customers)
        if bucket == PL_INCOME_SECTION:
            amount = Decimal(str(line.credit or "0")) - Decimal(str(line.debit or "0"))
            target = "income"
        else:
            amount = Decimal(str(line.debit or "0")) - Decimal(str(line.credit or "0"))
            target = "costs"
        buckets[customer_id][target] += _to_egp(
            amount,
            line.journal_entry.currency.code if line.journal_entry.currency_id else "EGP",
            line.journal_entry.exchange_rate,
        )

    search = str(params.filters.get("search") or "").strip().casefold()
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    rows: list[dict[str, Any]] = []
    total_income = Decimal("0")
    total_costs = Decimal("0")
    for customer_id, values in sorted(
        buckets.items(), key=lambda item: customers.get(item[0], "Unassigned").casefold()
    ):
        label = customers.get(customer_id, "Unassigned")
        if search and search not in label.casefold():
            continue
        income = _quantize(values["income"])
        costs = _quantize(values["costs"])
        profit = _quantize(income - costs)
        if hide_zero and income == Decimal("0") and costs == Decimal("0"):
            continue
        margin = _quantize((profit / income) * Decimal("100")) if income else Decimal("0")
        total_income += income
        total_costs += costs
        rows.append(
            {
                "customer": label,
                "income": str(income),
                "costs": str(costs),
                "profit": str(profit),
                "margin_pct": f"{margin}%",
            }
        )

    columns = resolve_columns(REPORT_ID, params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    total_income = _quantize(total_income)
    total_costs = _quantize(total_costs)
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES[REPORT_ID],
            "report_id": REPORT_ID,
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "totals": {
            "total_income": str(total_income),
            "total_costs": str(total_costs),
            "total_profit": str(_quantize(total_income - total_costs)),
        },
    }
