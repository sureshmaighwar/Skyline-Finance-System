"""Transaction-detail project profitability report."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db.models import Q

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_codes, account_scope_meta
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.project_period_activity import collect_project_period_activity
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import CustomerProject

REPORT_ID = "project_profitability_detail"
TWO = Decimal("0.01")


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_project_profitability_detail(params: BaseReportParams) -> dict[str, Any]:
    """Expand linked income and cost documents below each active project."""
    qs = CustomerProject.objects.filter(is_active=True).select_related("customer").order_by("name")
    search = str(params.filters.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(external_ref__icontains=search)
            | Q(customer__display_name__icontains=search)
            | Q(customer__name__icontains=search)
        )
    status = params.filters.get("status")
    if status:
        qs = qs.filter(status=status)
    hide_zero = bool(params.filters.get("hide_zero_balances"))

    rows: list[dict[str, Any]] = []
    total_income = Decimal("0")
    total_costs = Decimal("0")
    detail_count = 0
    for project in qs:
        activity = (
            collect_project_period_activity(project, params.from_date, params.to_date, params=params)
            if account_scope_codes(params)
            else collect_project_period_activity(project, params.from_date, params.to_date)
        )
        project_income = _quantize(sum((row["income"] for row in activity), Decimal("0")))
        project_costs = _quantize(sum((row["costs"] for row in activity), Decimal("0")))
        project_profit = _quantize(project_income - project_costs)
        if hide_zero and not activity:
            continue
        customer = project.customer if project.customer_id else None
        customer_name = (customer.display_name or customer.name) if customer else ""
        header = project.name if not customer_name else f"{project.name} — {customer_name}"
        section = str(project.id)
        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": header,
                "section": section,
                "row_key": f"section:{section}",
                "income": "",
                "costs": "",
                "profit": "",
            }
        )
        for item in activity:
            detail_count += 1
            rows.append(
                {
                    "row_type": "detail",
                    "indent_level": 1,
                    "label": item["date"].isoformat(),
                    "section": section,
                    "row_key": f"detail:{section}:{item['id']}",
                    "type": item["type"],
                    "reference": item["reference"],
                    "description": item["description"],
                    "income": str(item["income"]) if item["income"] else "",
                    "costs": str(item["costs"]) if item["costs"] else "",
                    "profit": str(item["profit"]),
                }
            )
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 0,
                "label": f"Total for {project.name}",
                "section": section,
                "row_key": f"total:{section}",
                "income": str(project_income),
                "costs": str(project_costs),
                "profit": str(project_profit),
            }
        )
        total_income += project_income
        total_costs += project_costs

    total_income = _quantize(total_income)
    total_costs = _quantize(total_costs)
    total_profit = _quantize(total_income - total_costs)
    rows.append(
        {
            "row_type": "grand_total",
            "indent_level": 0,
            "label": "TOTAL",
            "row_key": "grand:total",
            "income": str(total_income),
            "costs": str(total_costs),
            "profit": str(total_profit),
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
        "count": detail_count,
        "totals": {
            "total_income": str(total_income),
            "total_costs": str(total_costs),
            "total_profit": str(total_profit),
        },
    }
