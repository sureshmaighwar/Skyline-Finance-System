"""Transaction List by Customer grouped into Units and Files categories.

QuickBooks-style "Transaction List by Customer" with two top-level filters:
``include_units`` and ``include_files``. Projects are classified as units or
files by name/ref (see ``classify_project_kind``); each kept project becomes a
group whose detail rows are the same transactions shown on the Projects page
(via ``list_project_transactions``), so the report stays consistent and
"properly linked & mapped". Rendered as a nested hierarchy:

    Units (section)
      Unit 5 — Owner (group)
        detail rows ...
        Total for Unit 5 (group total)
      Total for Units (section total)
    Files (section)
      ...
    TOTAL (grand total)
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_meta
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.project_transaction_batch import collect_project_transactions_bulk
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import CustomerProject
from core.project_services import _posting_flag, classify_project_kind

REPORT_ID = "transaction_list_by_customer_units_files"
TWO = Decimal("0.01")

CATEGORY_ORDER = ("unit", "file")
CATEGORY_LABELS = {"unit": "Units", "file": "Files"}


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _as_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _amount_decimal(raw: Any) -> Decimal:
    try:
        return Decimal(str(raw or "0"))
    except Exception:
        return Decimal("0")


def run_transaction_list_by_customer_units_files(params: BaseReportParams) -> dict[str, Any]:
    """Build the nested Units/Files transaction list report."""
    enabled = {
        "unit": _as_bool(params.filters.get("include_units"), True),
        "file": _as_bool(params.filters.get("include_files"), True),
    }
    date_from = params.from_date.isoformat() if params.from_date else ""
    date_to = params.to_date.isoformat() if params.to_date else ""
    search = str(params.filters.get("search") or "").strip()

    projects = list(
        CustomerProject.objects.filter(is_active=True).select_related("customer").order_by("name")
    )
    buckets: dict[str, list[CustomerProject]] = {"unit": [], "file": []}
    for project in projects:
        kind = classify_project_kind(project)
        if not enabled.get(kind, False):
            continue
        buckets[kind].append(project)
    kept_projects = [project for kind in CATEGORY_ORDER for project in buckets[kind]]
    transactions_by_project = collect_project_transactions_bulk(
        kept_projects,
        search=search,
        date_from=date_from,
        date_to=date_to,
        ordering="date",
        params=params,
    )

    rows: list[dict[str, Any]] = []
    grand_total = Decimal("0")

    for kind in CATEGORY_ORDER:
        if not enabled.get(kind):
            continue
        category_label = CATEGORY_LABELS[kind]
        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": category_label,
                "section": kind,
                "row_key": f"section:{kind}",
                "amount": "",
            }
        )
        category_total = Decimal("0")
        for project in buckets[kind]:
            project_rows = transactions_by_project.get(project.id, [])
            if not project_rows:
                # QuickBooks omits parties with no activity in the period.
                continue

            customer = project.customer if project.customer_id else None
            customer_name = (customer.display_name or customer.name) if customer else ""
            header_label = project.name or ""
            if customer_name and customer_name != project.name:
                header_label = f"{project.name} — {customer_name}"
            rows.append(
                {
                    "row_type": "group_header",
                    "indent_level": 1,
                    "label": header_label,
                    "section": kind,
                    "row_key": f"group:{kind}:{project.id}",
                    "amount": "",
                }
            )
            project_total = Decimal("0")
            for tx_row in project_rows:
                amount = _amount_decimal(tx_row.get("amount"))
                project_total += amount
                rows.append(
                    {
                        "row_type": "detail",
                        "indent_level": 2,
                        "label": tx_row.get("date") or "",
                        "section": kind,
                        "row_key": f"detail:{kind}:{project.id}:{tx_row.get('id')}",
                        "type": tx_row.get("type") or "",
                        "number": tx_row.get("number") or "",
                        "posting": tx_row.get("posting") or _posting_flag(tx_row.get("status") or ""),
                        "memo": tx_row.get("memo") or "",
                        "account_full_name": tx_row.get("account_full_name") or "",
                        "amount": str(_quantize(amount)),
                    }
                )
            project_total = _quantize(project_total)
            category_total += project_total
            rows.append(
                {
                    "row_type": "group_total",
                    "indent_level": 1,
                    "label": f"Total for {project.name}",
                    "section": kind,
                    "row_key": f"group_total:{kind}:{project.id}",
                    "amount": str(project_total),
                }
            )
        category_total = _quantize(category_total)
        grand_total += category_total
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 0,
                "label": f"Total for {category_label}",
                "section": kind,
                "row_key": f"total:{kind}",
                "amount": str(category_total),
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

    meta: dict[str, Any] = {
        **letterhead_meta_dict(),
        **account_scope_meta(params),
        "title": REPORT_TITLES.get(REPORT_ID, "Transaction List by Customer"),
        "report_id": REPORT_ID,
        "from_date": params.from_date.isoformat(),
        "to_date": params.to_date.isoformat(),
        "render_mode": "hierarchy",
    }
    return {
        "meta": meta,
        "columns": columns,
        "rows": rows,
        "totals": {"grand_total": str(grand_total)},
    }
