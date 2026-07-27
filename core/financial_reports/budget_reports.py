"""Project budget overview and budget-versus-actual reports."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_codes, account_scope_meta
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.project_period_activity import summarize_project_period
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import CustomerProject

TWO = Decimal("0.01")
STATUS_LABELS = dict(CustomerProject.STATUS_CHOICES)


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _projects(params: BaseReportParams):
    qs = CustomerProject.objects.filter(is_active=True).select_related("customer").order_by("name")
    search = str(params.filters.get("search") or "").strip()
    if search:
        from django.db.models import Q

        qs = qs.filter(
            Q(name__icontains=search)
            | Q(external_ref__icontains=search)
            | Q(customer__display_name__icontains=search)
            | Q(customer__name__icontains=search)
        )
    status = params.filters.get("status")
    if status:
        qs = qs.filter(status=status)
    return qs


def _project_identity(project) -> dict[str, Any]:
    customer = project.customer if project.customer_id else None
    return {
        "project_name": project.name,
        "customer_name": (customer.display_name or customer.name) if customer else "",
        "status": STATUS_LABELS.get(project.status, project.status),
    }


def run_budget_overview(params: BaseReportParams) -> dict[str, Any]:
    """List the stored master budget for every active project."""
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    rows: list[dict[str, Any]] = []
    total_budget = Decimal("0")
    budgeted_count = 0
    for project in _projects(params):
        budget = project.budget_amount
        if hide_zero and (budget is None or budget == Decimal("0")):
            continue
        if budget is not None:
            total_budget += Decimal(str(budget))
            budgeted_count += 1
        rows.append(
            {
                **_project_identity(project),
                "start_date": project.start_date.isoformat() if project.start_date else "",
                "end_date": project.end_date.isoformat() if project.end_date else "",
                "budget_amount": str(_quantize(Decimal(str(budget)))) if budget is not None else "",
            }
        )
    columns = resolve_columns("budget_overview", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["budget_overview"],
            "report_id": "budget_overview",
            "from_date": None,
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "totals": {
            "budget_amount": str(_quantize(total_budget)),
            "budgeted_projects": budgeted_count,
            "unbudgeted_projects": len(rows) - budgeted_count,
        },
    }


def run_budget_vs_actual(params: BaseReportParams) -> dict[str, Any]:
    """Compare stored project budgets to linked actual costs in the selected period."""
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    rows: list[dict[str, Any]] = []
    total_budget = Decimal("0")
    total_actual = Decimal("0")
    for project in _projects(params):
        actual = (
            summarize_project_period(project, params.from_date, params.to_date, params=params)
            if account_scope_codes(params)
            else summarize_project_period(project, params.from_date, params.to_date)
        )["costs"]
        has_budget = project.budget_amount is not None
        budget = _quantize(Decimal(str(project.budget_amount or "0")))
        remaining = _quantize(budget - actual)
        if hide_zero and not has_budget and actual == Decimal("0"):
            continue
        total_budget += budget
        total_actual += actual
        used = _quantize((actual / budget) * Decimal("100")) if budget else None
        rows.append(
            {
                **_project_identity(project),
                "budget_amount": str(budget) if has_budget else "",
                "actual_costs": str(actual),
                "remaining_budget": str(remaining) if has_budget else "",
                "budget_used_pct": f"{used}%" if used is not None else "",
            }
        )
    columns = resolve_columns("budget_vs_actual", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    total_budget = _quantize(total_budget)
    total_actual = _quantize(total_actual)
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["budget_vs_actual"],
            "report_id": "budget_vs_actual",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "totals": {
            "budget_amount": str(total_budget),
            "actual_costs": str(total_actual),
            "remaining_budget": str(_quantize(total_budget - total_actual)),
        },
    }
