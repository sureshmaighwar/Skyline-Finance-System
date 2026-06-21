"""Alternative balance sheet report presentations."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.conf import settings

from core.financial_reports.balance_sheet import (
    BALANCE_SHEET_SECTIONS,
    _account_type_label,
    _quantize,
    _section_for_account_type,
    bulk_register_net_delta,
)
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import BankAccount

SUMMARY_COLUMNS: list[dict[str, Any]] = [
    {"id": "section", "label": "Section", "default_visible": True, "align": "left"},
    {"id": "total_balance", "label": "Total", "default_visible": True, "align": "right"},
]
DETAIL_COLUMNS: list[dict[str, Any]] = [
    {"id": "section", "label": "Section", "default_visible": True, "align": "left"},
    {"id": "account_type", "label": "Account Type", "default_visible": True, "align": "left"},
    {"id": "account_code", "label": "Code", "default_visible": True, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": True, "align": "left"},
    {"id": "balance", "label": "Balance", "default_visible": True, "align": "right"},
]
SECTION_LABELS = {"ASSET": "Assets", "LIABILITY": "Liabilities", "EQUITY": "Equity"}


def _base_balances(params: BaseReportParams) -> tuple[list[dict[str, Any]], dict[str, Decimal]]:
    accounts = list(BankAccount.objects.filter(is_active=True).order_by("account_type", "code"))
    deltas = bulk_register_net_delta([account.id for account in accounts], as_of=params.to_date)
    section_totals = {key: Decimal("0") for key in BALANCE_SHEET_SECTIONS}
    detail_rows: list[dict[str, Any]] = []
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    for account in accounts:
        section = _section_for_account_type(account.account_type)
        if section not in BALANCE_SHEET_SECTIONS:
            continue
        balance = _quantize(Decimal(str(account.starting_balance or "0")) + deltas.get(account.id, Decimal("0")))
        if hide_zero and balance == 0:
            continue
        section_totals[section] = _quantize(section_totals[section] + balance)
        detail_rows.append(
            {
                "section": SECTION_LABELS.get(section, section),
                "account_type": _account_type_label(account.account_type),
                "account_code": account.code,
                "account_name": account.name,
                "account_id": account.id,
                "balance": str(balance),
            }
        )
    return detail_rows, section_totals


def run_balance_sheet_summary(params: BaseReportParams) -> dict[str, Any]:
    """Return only section-level balance sheet totals."""
    _detail, section_totals = _base_balances(params)
    rows = [
        {"section": SECTION_LABELS.get(section, section), "total_balance": str(section_totals[section])}
        for section in BALANCE_SHEET_SECTIONS
    ]
    rows.append(
        {
            "section": "Total Liabilities and Equity",
            "total_balance": str(_quantize(section_totals["LIABILITY"] + section_totals["EQUITY"])),
        }
    )
    columns = resolve_columns("balance_sheet_summary", params.columns) or SUMMARY_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            "title": "Balance Sheet Summary",
            "report_id": "balance_sheet_summary",
            "from_date": None,
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "totals": {
            "total_assets": str(section_totals["ASSET"]),
            "total_liabilities": str(section_totals["LIABILITY"]),
            "total_equity": str(section_totals["EQUITY"]),
            "liabilities_and_equity": str(_quantize(section_totals["LIABILITY"] + section_totals["EQUITY"])),
        },
    }


def run_balance_sheet_detail(params: BaseReportParams) -> dict[str, Any]:
    """Return a flat account-level balance sheet detail list."""
    rows, section_totals = _base_balances(params)
    columns = resolve_columns("balance_sheet_detail", params.columns) or DETAIL_COLUMNS
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            "title": "Balance Sheet Detail",
            "report_id": "balance_sheet_detail",
            "from_date": None,
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {
            "total_assets": str(section_totals["ASSET"]),
            "total_liabilities": str(section_totals["LIABILITY"]),
            "total_equity": str(section_totals["EQUITY"]),
        },
    }
