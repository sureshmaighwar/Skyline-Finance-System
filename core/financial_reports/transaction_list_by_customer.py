"""Transaction list grouped by customer and project (QuickBooks-style hierarchy)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import (
    account_scope_codes,
    account_scope_meta,
    scoped_expense_ids,
    scoped_register_source_ids,
)
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.project_transaction_batch import collect_project_transactions_bulk
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import Customer, CustomerProject, ExpenseLine, JournalEntryLine
from core.project_services import _posting_flag

REPORT_ID = "transaction_list_by_customer"
TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _amount_decimal(raw: Any) -> Decimal:
    try:
        return Decimal(str(raw or "0"))
    except Exception:
        return Decimal("0")


def _customer_filter(params: BaseReportParams) -> tuple[int | None, str]:
    customer_id = params.filters.get("customer_id")
    if customer_id not in (None, ""):
        return int(customer_id), ""
    search = (params.filters.get("search") or "").strip()
    return None, search


def _collect_orphan_customer_rows_bulk(
    customer_ids: list[int],
    *,
    from_date,
    to_date,
    search: str,
    params: BaseReportParams,
) -> dict[int, list[dict[str, Any]]]:
    """Journal/expense lines tied to customer but not to a project."""
    rows_by_customer: dict[int, list[dict[str, Any]]] = {customer_id: [] for customer_id in customer_ids}
    if not customer_ids:
        return rows_by_customer
    has_scope = bool(account_scope_codes(params))

    journal_qs = JournalEntryLine.objects.filter(
        customer_id__in=customer_ids,
        project_id__isnull=True,
        journal_entry__journal_date__gte=from_date,
        journal_entry__journal_date__lte=to_date,
        journal_entry__voided_at__isnull=True,
    ).select_related("journal_entry", "bank_account")
    if has_scope:
        scoped_journal_ids = scoped_register_source_ids(params, source_type="journal")
        journal_qs = journal_qs.filter(bank_account__code__in=account_scope_codes(params)) | journal_qs.filter(
            journal_entry_id__in=scoped_journal_ids
        )
        journal_qs = journal_qs.distinct().select_related("journal_entry", "bank_account")
    if search:
        journal_qs = journal_qs.filter(journal_entry__memo__icontains=search)

    for line in journal_qs.order_by("journal_entry__journal_date", "line_no", "id"):
        je = line.journal_entry
        debit = _quantize(Decimal(str(line.debit or "0")))
        credit = _quantize(Decimal(str(line.credit or "0")))
        amount = debit if debit > 0 else -credit
        rows_by_customer.setdefault(line.customer_id, []).append(
            {
                "date": je.journal_date.isoformat(),
                "type": "Journal",
                "number": f"JE-{je.journal_no}",
                "posting": _posting_flag(je.status or ""),
                "memo": line.description or je.memo or "",
                "account_full_name": (
                    f"{line.bank_account.code} {line.bank_account.name}" if line.bank_account_id else ""
                ),
                "amount": str(_quantize(amount)),
                "id": f"journal:{line.id}",
            }
        )

    expense_line_qs = ExpenseLine.objects.filter(
        customer_id__in=customer_ids,
        project_id__isnull=True,
        expense__payment_date__gte=from_date,
        expense__payment_date__lte=to_date,
    ).select_related("expense", "chart_account")
    if has_scope:
        expense_line_qs = expense_line_qs.filter(expense_id__in=scoped_expense_ids(params))
    if search:
        expense_line_qs = expense_line_qs.filter(description__icontains=search)

    for line in expense_line_qs.order_by("expense__payment_date", "id"):
        expense = line.expense
        amount = _quantize(Decimal(str(line.amount or "0")))
        rows_by_customer.setdefault(line.customer_id, []).append(
            {
                "date": expense.payment_date.isoformat(),
                "type": "Expense",
                "number": str(expense.ref_no or expense.id),
                "posting": "Yes",
                "memo": line.description or expense.memo or "",
                "account_full_name": (
                    f"{line.chart_account.code} {line.chart_account.name}" if line.chart_account_id else ""
                ),
                "amount": str(amount),
                "id": f"expense:{line.id}",
            }
        )

    return rows_by_customer


def run_transaction_list_by_customer(params: BaseReportParams) -> dict[str, Any]:
    """Build customer → project hierarchy with transaction counts."""
    customer_id_filter, search = _customer_filter(params)
    date_from = params.from_date.isoformat() if params.from_date else ""
    date_to = params.to_date.isoformat() if params.to_date else ""

    customers_qs = Customer.objects.filter(is_active=True).order_by("display_name", "name")
    if customer_id_filter:
        customers_qs = customers_qs.filter(pk=customer_id_filter)
    elif search:
        customers_qs = customers_qs.filter(display_name__icontains=search)
    customers = list(customers_qs)
    customer_ids = [customer.id for customer in customers]
    projects_by_customer: dict[int, list[CustomerProject]] = {customer_id: [] for customer_id in customer_ids}
    projects = list(
        CustomerProject.objects.filter(customer_id__in=customer_ids, is_active=True)
        .select_related("customer")
        .order_by("name")
    )
    for project in projects:
        projects_by_customer.setdefault(project.customer_id, []).append(project)
    transactions_by_project = collect_project_transactions_bulk(
        projects,
        search=search,
        date_from=date_from,
        date_to=date_to,
        ordering="date",
        params=params,
    )
    orphan_rows_by_customer = _collect_orphan_customer_rows_bulk(
        customer_ids,
        from_date=params.from_date,
        to_date=params.to_date,
        search=search,
        params=params,
    )

    rows: list[dict[str, Any]] = []
    grand_total = Decimal("0")

    for customer in customers:
        customer_label = customer.display_name or customer.name or f"Customer {customer.id}"

        section_rows: list[dict[str, Any]] = []
        customer_tx_count = 0
        customer_total = Decimal("0")

        for project in projects_by_customer.get(customer.id, []):
            project_rows = transactions_by_project.get(project.id, [])
            if not project_rows:
                continue

            txn_count = len(project_rows)
            customer_tx_count += txn_count
            header_label = project.name or ""
            if customer_label and customer_label != project.name:
                header_label = f"{project.name} — {customer_label}"

            section_rows.append(
                {
                    "row_type": "group_header",
                    "indent_level": 1,
                    "label": f"{header_label} ({txn_count})",
                    "section": str(customer.id),
                    "row_key": f"group:{customer.id}:{project.id}",
                    "count": txn_count,
                    "amount": "",
                }
            )
            project_total = Decimal("0")
            for tx_row in project_rows:
                amount = _amount_decimal(tx_row.get("amount"))
                project_total += amount
                section_rows.append(
                    {
                        "row_type": "detail",
                        "indent_level": 2,
                        "label": tx_row.get("date") or "",
                        "section": str(customer.id),
                        "row_key": f"detail:{customer.id}:{project.id}:{tx_row.get('id')}",
                        "type": tx_row.get("type") or "",
                        "number": tx_row.get("number") or "",
                        "posting": tx_row.get("posting") or _posting_flag(tx_row.get("status") or ""),
                        "memo": tx_row.get("memo") or "",
                        "account_full_name": tx_row.get("account_full_name") or "",
                        "amount": str(_quantize(amount)),
                    }
                )
            project_total = _quantize(project_total)
            customer_total += project_total
            section_rows.append(
                {
                    "row_type": "group_total",
                    "indent_level": 1,
                    "label": f"Total for {project.name}",
                    "section": str(customer.id),
                    "row_key": f"group_total:{customer.id}:{project.id}",
                    "amount": str(project_total),
                }
            )

        orphan_rows = orphan_rows_by_customer.get(customer.id, [])
        if orphan_rows:
            txn_count = len(orphan_rows)
            customer_tx_count += txn_count
            section_rows.append(
                {
                    "row_type": "group_header",
                    "indent_level": 1,
                    "label": f"General ({txn_count})",
                    "section": str(customer.id),
                    "row_key": f"group:{customer.id}:general",
                    "count": txn_count,
                    "amount": "",
                }
            )
            group_total = Decimal("0")
            for tx_row in orphan_rows:
                amount = _amount_decimal(tx_row.get("amount"))
                group_total += amount
                section_rows.append(
                    {
                        "row_type": "detail",
                        "indent_level": 2,
                        "label": tx_row.get("date") or "",
                        "section": str(customer.id),
                        "row_key": f"detail:{customer.id}:general:{tx_row.get('id')}",
                        "type": tx_row.get("type") or "",
                        "number": tx_row.get("number") or "",
                        "posting": tx_row.get("posting") or "",
                        "memo": tx_row.get("memo") or "",
                        "account_full_name": tx_row.get("account_full_name") or "",
                        "amount": str(_quantize(amount)),
                    }
                )
            group_total = _quantize(group_total)
            customer_total += group_total
            section_rows.append(
                {
                    "row_type": "group_total",
                    "indent_level": 1,
                    "label": "Total for General",
                    "section": str(customer.id),
                    "row_key": f"group_total:{customer.id}:general",
                    "amount": str(group_total),
                }
            )

        if customer_tx_count == 0:
            continue

        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": f"{customer_label} ({customer_tx_count})",
                "section": str(customer.id),
                "row_key": f"section:{customer.id}",
                "count": customer_tx_count,
                "amount": "",
            }
        )
        rows.extend(section_rows)
        customer_total = _quantize(customer_total)
        grand_total += customer_total
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 0,
                "label": f"Total for {customer_label}",
                "section": str(customer.id),
                "row_key": f"section_total:{customer.id}",
                "amount": str(customer_total),
            }
        )

    grand_total = _quantize(grand_total)
    rows.append(
        {
            "row_type": "grand_total",
            "indent_level": 0,
            "label": "TOTAL",
            "row_key": "grand:total",
            "amount": str(grand_total),
        }
    )

    columns = resolve_columns(REPORT_ID, params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES[REPORT_ID],
            "report_id": REPORT_ID,
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "hierarchy",
        },
        "columns": columns,
        "rows": rows,
        "count": len([row for row in rows if row.get("row_type") == "detail"]),
        "totals": {"grand_total": str(grand_total)},
    }
