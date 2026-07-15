"""Report catalog and runner registry."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.financial_reports.account_balances import run_account_balances
from core.financial_reports.account_list import run_account_list
from core.financial_reports.aging import (
    run_ap_aging_detail,
    run_ap_aging_summary,
    run_ar_aging_detail,
    run_ar_aging_summary,
)
from core.financial_reports.balance_sheet import run_balance_sheet
from core.financial_reports.balance_sheet_variants import run_balance_sheet_detail, run_balance_sheet_summary
from core.financial_reports.budget_reports import run_budget_overview, run_budget_vs_actual
from core.financial_reports.expenses_by_supplier import run_expenses_by_supplier_summary
from core.financial_reports.expenses_by_supplier_detail import run_expenses_by_supplier_detail
from core.financial_reports.general_ledger import run_general_ledger
from core.financial_reports.journal_list import run_journal_list
from core.financial_reports.open_invoices import run_open_invoices
from core.financial_reports.profit_loss import run_profit_loss
from core.financial_reports.profit_loss_by_customer import run_profit_loss_by_customer
from core.financial_reports.profit_loss_by_month import run_profit_loss_by_month
from core.financial_reports.profit_loss_comparison import run_profit_loss_comparison
from core.financial_reports.profit_loss_detail import run_profit_loss_detail
from core.financial_reports.project_profitability import run_project_profitability
from core.financial_reports.project_profitability_detail import run_project_profitability_detail
from core.financial_reports.sales_by_customer import run_sales_by_customer_summary
from core.financial_reports.sales_by_customer_detail import run_sales_by_customer_detail
from core.financial_reports.statement_of_cash_flows import run_statement_of_cash_flows
from core.financial_reports.schemas import (
    COMING_SOON_REPORT_IDS,
    FEATURED_REPORT_IDS,
    REPORT_CATEGORIES,
    REPORT_COLUMN_DEFS,
    REPORT_DESCRIPTIONS,
    REPORT_TITLES,
    RENDER_MODES,
    USES_AS_OF_DATE,
    BaseReportParams,
    ReportDatePreset,
    default_column_ids,
)
from core.financial_reports.transaction_detail_by_account import run_transaction_detail_by_account
from core.financial_reports.transaction_list import run_transaction_list_by_date
from core.financial_reports.transaction_list_by_customer import run_transaction_list_by_customer
from core.financial_reports.transaction_list_by_customer_units_files import (
    run_transaction_list_by_customer_units_files,
)
from core.financial_reports.transaction_list_by_supplier import run_transaction_list_by_supplier
from core.financial_reports.trial_balance import run_trial_balance
from core.financial_reports.unpaid_bills import run_unpaid_bills
from core.financial_reports.vendor_balances import run_vendor_balances

ReportRunner = Callable[[BaseReportParams], dict[str, Any]]

REPORT_RUNNERS: dict[str, ReportRunner] = {
    "balance_sheet": run_balance_sheet,
    "balance_sheet_summary": run_balance_sheet_summary,
    "balance_sheet_detail": run_balance_sheet_detail,
    "profit_loss": run_profit_loss,
    "profit_loss_detail": run_profit_loss_detail,
    "profit_loss_comparison": run_profit_loss_comparison,
    "profit_loss_by_customer": run_profit_loss_by_customer,
    "profit_loss_by_month": run_profit_loss_by_month,
    "statement_of_cash_flows": run_statement_of_cash_flows,
    "budget_overview": run_budget_overview,
    "budget_vs_actual": run_budget_vs_actual,
    "general_ledger": run_general_ledger,
    "transaction_list_by_date": run_transaction_list_by_date,
    "transaction_list_by_customer": run_transaction_list_by_customer,
    "transaction_list_by_supplier": run_transaction_list_by_supplier,
    "transaction_detail_by_account": run_transaction_detail_by_account,
    "trial_balance": run_trial_balance,
    "account_list": run_account_list,
    "account_balances": run_account_balances,
    "open_invoices": run_open_invoices,
    "unpaid_bills": run_unpaid_bills,
    "ar_aging_summary": run_ar_aging_summary,
    "ar_aging_detail": run_ar_aging_detail,
    "ap_aging_summary": run_ap_aging_summary,
    "ap_aging_detail": run_ap_aging_detail,
    "journal_list": run_journal_list,
    "sales_by_customer_summary": run_sales_by_customer_summary,
    "sales_by_customer_detail": run_sales_by_customer_detail,
    "expenses_by_supplier_summary": run_expenses_by_supplier_summary,
    "expenses_by_supplier_detail": run_expenses_by_supplier_detail,
    "vendor_balances": run_vendor_balances,
    "project_profitability": run_project_profitability,
    "project_profitability_detail": run_project_profitability_detail,
    "transaction_list_by_customer_units_files": run_transaction_list_by_customer_units_files,
}

DATE_PRESET_OPTIONS = [preset.value for preset in ReportDatePreset]

CATEGORY_LABELS: dict[str, str] = {
    "business_overview": "Business overview",
    "for_accountant": "For my accountant",
    "sales": "Sales and customers",
    "expenses": "Expenses and suppliers",
    "payables": "Payables",
    "projects": "Projects",
    "management": "Management reports",
}

COMMON_FILTERS: list[dict[str, Any]] = [
    {"id": "hide_zero_balances", "label": "Hide zero balances", "type": "boolean"},
    {"id": "search", "label": "Search", "type": "text"},
]

TRANSACTION_TYPE_FILTER_OPTIONS: list[dict[str, str]] = [
    {"value": "bill", "label": "Bill"},
    {"value": "bill_payment", "label": "Bill Payment"},
    {"value": "expense", "label": "Expense"},
    {"value": "invoice", "label": "Invoice"},
    {"value": "invoice_payment", "label": "Invoice Payment"},
    {"value": "journal", "label": "Journal Entry"},
    {"value": "manual", "label": "Manual"},
    {"value": "receptionist", "label": "Receptionist Payment"},
    {"value": "register", "label": "Register"},
    {"value": "transfer", "label": "Transfer"},
]

# Report-specific filters that prepend to the common set in the catalog.
REPORT_EXTRA_FILTERS: dict[str, list[dict[str, Any]]] = {
    "profit_loss": [
        {
            "id": "account_scope",
            "label": "Account",
            "type": "select",
            "required": True,
            "default": "all",
            "options": [
                {"value": "all", "label": "All"},
                {"value": "units", "label": "Units"},
                {"value": "company", "label": "Company"},
            ],
        },
    ],
    "transaction_detail_by_account": [
        {
            "id": "transaction_type",
            "label": "Transaction Type",
            "type": "select",
            "options": TRANSACTION_TYPE_FILTER_OPTIONS,
        },
    ],
    "transaction_list_by_customer_units_files": [
        {"id": "include_units", "label": "Units", "type": "boolean", "default": True},
        {"id": "include_files", "label": "Files", "type": "boolean", "default": True},
    ],
}

TABULAR_PAGINATED = frozenset(
    {
        "general_ledger",
        "transaction_list_by_date",
        "transaction_list_by_supplier",
        "transaction_detail_by_account",
        "open_invoices",
        "journal_list",
        "ar_aging_detail",
        "ap_aging_detail",
    }
)

SORTABLE_REPORTS = frozenset(
    {
        "general_ledger",
        "transaction_list_by_date",
        "transaction_list_by_customer",
        "transaction_list_by_supplier",
        "transaction_detail_by_account",
        "account_balances",
        "vendor_balances",
        "project_profitability",
        "trial_balance",
        "account_list",
        "open_invoices",
        "unpaid_bills",
        "journal_list",
        "sales_by_customer_summary",
        "sales_by_customer_detail",
        "expenses_by_supplier_summary",
        "expenses_by_supplier_detail",
    }
)

FILTERED_REPORTS = frozenset(
    {
        "balance_sheet",
        "balance_sheet_summary",
        "balance_sheet_detail",
        "profit_loss",
        "profit_loss_detail",
        "profit_loss_comparison",
        "profit_loss_by_customer",
        "profit_loss_by_month",
        "statement_of_cash_flows",
        "budget_overview",
        "budget_vs_actual",
        "account_balances",
        "vendor_balances",
        "general_ledger",
        "transaction_list_by_date",
        "transaction_list_by_customer",
        "transaction_list_by_supplier",
        "transaction_detail_by_account",
        "trial_balance",
        "account_list",
        "open_invoices",
        "unpaid_bills",
        "journal_list",
        "ar_aging_summary",
        "ar_aging_detail",
        "ap_aging_summary",
        "ap_aging_detail",
        "sales_by_customer_summary",
        "sales_by_customer_detail",
        "expenses_by_supplier_summary",
        "expenses_by_supplier_detail",
        "project_profitability",
        "project_profitability_detail",
    }
)


def _catalog_entry(report_id: str, *, available: bool = True) -> dict[str, Any]:
    columns = REPORT_COLUMN_DEFS.get(report_id, [])
    category = REPORT_CATEGORIES.get(report_id, "business_overview")
    base_filters = COMMON_FILTERS if report_id in FILTERED_REPORTS else []
    report_filters = [*REPORT_EXTRA_FILTERS.get(report_id, []), *base_filters]
    return {
        "id": report_id,
        "title": REPORT_TITLES.get(report_id, report_id.replace("_", " ").title()),
        "description": REPORT_DESCRIPTIONS.get(report_id, ""),
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, "Reports"),
        "featured": report_id in FEATURED_REPORT_IDS,
        "available": available,
        "render_mode": RENDER_MODES.get(report_id, "table"),
        "uses_as_of_date": USES_AS_OF_DATE.get(report_id, False),
        "columns": columns,
        "default_columns": default_column_ids(report_id),
        "date_presets": DATE_PRESET_OPTIONS,
        "filters": report_filters,
        "supports_account_filter": report_id in {"general_ledger", "transaction_detail_by_account"},
        "supports_pagination": report_id in TABULAR_PAGINATED,
        "supports_sort": report_id in SORTABLE_REPORTS,
    }


ALL_CATALOG_IDS = list(REPORT_RUNNERS.keys()) + sorted(COMING_SOON_REPORT_IDS)

REPORT_CATALOG: list[dict[str, Any]] = [
    _catalog_entry(report_id, available=report_id not in COMING_SOON_REPORT_IDS) for report_id in ALL_CATALOG_IDS
]


def run_report(params: BaseReportParams) -> dict[str, Any]:
    """Execute a registered report by id."""
    if params.report_id in COMING_SOON_REPORT_IDS:
        raise ValueError(f"Report {params.report_id!r} is not available yet.")
    runner = REPORT_RUNNERS.get(params.report_id)
    if runner is None:
        raise ValueError(f"Unknown report_id: {params.report_id!r}")
    return runner(params)
