"""Project profitability report."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_codes, account_scope_meta
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.project_period_activity import summarize_project_period
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import CustomerProject

STATUS_LABELS = dict(CustomerProject.STATUS_CHOICES)


def run_project_profitability(params: BaseReportParams) -> dict[str, Any]:
    """List projects with rolled-up income, costs, and profit."""
    search = (params.filters.get("search") or "").strip().lower()
    status_filter = params.filters.get("status")
    qs = CustomerProject.objects.filter(is_active=True).select_related("customer").order_by("name")

    if status_filter:
        qs = qs.filter(status=status_filter)

    rows: list[dict[str, Any]] = []
    total_income = Decimal("0")
    total_costs = Decimal("0")
    total_profit = Decimal("0")

    for project in qs:
        if search and search not in project.name.lower():
            customer_name = project.customer.display_name if project.customer_id else ""
            if search not in customer_name.lower():
                continue
        summary = (
            summarize_project_period(project, params.from_date, params.to_date, params=params)
            if account_scope_codes(params)
            else summarize_project_period(project, params.from_date, params.to_date)
        )
        income = Decimal(summary["income"])
        costs = Decimal(summary["costs"])
        profit = Decimal(summary["profit"])
        if profit == Decimal("0") and income == Decimal("0") and costs == Decimal("0"):
            if params.filters.get("hide_zero_balances"):
                continue
        total_income += income
        total_costs += costs
        total_profit += profit
        margin = Decimal("0")
        if income:
            margin = (profit / income * Decimal("100")).quantize(Decimal("0.01"))
        rows.append(
            {
                "project_name": project.name,
                "customer_name": project.customer.display_name if project.customer_id else "",
                "status": STATUS_LABELS.get(project.status, project.status),
                "income": summary["income"],
                "costs": summary["costs"],
                "profit": summary["profit"],
                "profit_margin_pct": f"{margin}%",
            }
        )

    columns = resolve_columns("project_profitability", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["project_profitability"],
            "report_id": "project_profitability",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "totals": {
            "total_income": str(total_income.quantize(Decimal("0.01"))),
            "total_costs": str(total_costs.quantize(Decimal("0.01"))),
            "total_profit": str(total_profit.quantize(Decimal("0.01"))),
        },
    }
