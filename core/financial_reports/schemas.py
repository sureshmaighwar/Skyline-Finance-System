"""Shared schemas and column definitions for financial reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any


class ReportDatePreset(str, Enum):
    """Named date ranges for report parameters."""

    TODAY = "today"
    THIS_WEEK = "this_week"
    THIS_MONTH = "this_month"
    LAST_MONTH = "last_month"
    THIS_QUARTER = "this_quarter"
    LAST_QUARTER = "last_quarter"
    THIS_YEAR = "this_year"
    THIS_YEAR_TO_DATE = "this_year_to_date"
    LAST_YEAR = "last_year"
    ALL_DATES = "all_dates"
    CUSTOM = "custom"


ColumnDef = dict[str, Any]


@dataclass
class BaseReportParams:
    """Normalized parameters passed to each report runner."""

    report_id: str
    from_date: date
    to_date: date
    columns: list[str] | None = None
    filters: dict[str, Any] = field(default_factory=dict)
    number_format: dict[str, Any] | None = None
    page: int = 1
    limit: int = 50
    account_id: int | None = None
    sort_by: str | None = None
    sort_dir: str = "asc"
    export_all: bool = False
    compare_from_date: date | None = None
    compare_to_date: date | None = None


ReportResult = dict[str, Any]

HIERARCHY_EXTRA_COLUMNS: list[ColumnDef] = [
    {"id": "section", "label": "Section", "default_visible": False, "align": "left"},
    {"id": "account_type", "label": "Account Type", "default_visible": False, "align": "left"},
    {"id": "account_code", "label": "Code", "default_visible": False, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": False, "align": "left"},
]

BALANCE_SHEET_COLUMNS: list[ColumnDef] = [
    {"id": "label", "label": "Account", "default_visible": True, "align": "left"},
    {"id": "balance", "label": "Balance", "default_visible": True, "align": "right"},
    *HIERARCHY_EXTRA_COLUMNS,
]

PROFIT_LOSS_COLUMNS: list[ColumnDef] = [
    {"id": "label", "label": "Account", "default_visible": True, "align": "left"},
    {"id": "amount", "label": "Amount", "default_visible": True, "align": "right"},
    *HIERARCHY_EXTRA_COLUMNS,
]

PROFIT_LOSS_BY_CUSTOMER_COLUMNS: list[ColumnDef] = [
    {"id": "customer", "label": "Customer", "default_visible": True, "align": "left"},
    {"id": "income", "label": "Income", "default_visible": True, "align": "right"},
    {"id": "costs", "label": "Costs", "default_visible": True, "align": "right"},
    {"id": "profit", "label": "Net Income", "default_visible": True, "align": "right"},
    {"id": "margin_pct", "label": "Margin %", "default_visible": True, "align": "right"},
]

PROFIT_LOSS_BY_MONTH_COLUMNS: list[ColumnDef] = [
    {"id": "month", "label": "Month", "default_visible": True, "align": "left"},
    {"id": "income", "label": "Income", "default_visible": True, "align": "right"},
    {"id": "costs", "label": "Cost of Sales", "default_visible": True, "align": "right"},
    {"id": "total_expenses", "label": "Expenses", "default_visible": True, "align": "right"},
    {"id": "profit", "label": "Net Income", "default_visible": True, "align": "right"},
]

CASH_FLOW_COLUMNS: list[ColumnDef] = [
    {"id": "label", "label": "Activity", "default_visible": True, "align": "left"},
    {"id": "amount", "label": "Amount", "default_visible": True, "align": "right"},
    {"id": "section", "label": "Section", "default_visible": False, "align": "left"},
]

GENERAL_LEDGER_COLUMNS: list[ColumnDef] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "source", "label": "Source", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "reference", "label": "Reference", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "memo", "label": "Memo", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "journal_no", "label": "Journal No.", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "balance", "label": "Balance", "default_visible": False, "sortable": True, "align": "right"},
]

TRANSACTION_DETAIL_BY_ACCOUNT_COLUMNS: list[ColumnDef] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {
        "id": "transaction_type",
        "label": "Transaction Type",
        "default_visible": True,
        "sortable": True,
        "align": "left",
    },
    {"id": "reference", "label": "Reference", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "memo", "label": "Memo", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "journal_no", "label": "Journal No.", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "balance", "label": "Balance", "default_visible": False, "sortable": True, "align": "right"},
]

TRANSACTION_LIST_COLUMNS: list[ColumnDef] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "source", "label": "Source", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "reference", "label": "Reference", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
]

TRIAL_BALANCE_COLUMNS: list[ColumnDef] = [
    {"id": "account_code", "label": "Code", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
]

ACCOUNT_LIST_COLUMNS: list[ColumnDef] = [
    {"id": "code", "label": "Code", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "name", "label": "Name", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "section", "label": "Section", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_type", "label": "Account Type", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "currency", "label": "Currency", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "is_active", "label": "Active", "default_visible": True, "sortable": True, "align": "left"},
]

OPEN_INVOICES_COLUMNS: list[ColumnDef] = [
    {"id": "invoice_no", "label": "Invoice No.", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "customer", "label": "Customer", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "invoice_date", "label": "Invoice Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "status", "label": "Status", "default_visible": True, "sortable": True, "align": "left"},
]

UNPAID_BILLS_COLUMNS: list[ColumnDef] = [
    {"id": "bill_no", "label": "Bill No.", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "supplier", "label": "Supplier", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "bill_date", "label": "Bill Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "status", "label": "Status", "default_visible": True, "sortable": True, "align": "left"},
]

AGING_SUMMARY_COLUMNS: list[ColumnDef] = [
    {"id": "party", "label": "Party", "default_visible": True, "align": "left"},
    {"id": "current", "label": "Current", "default_visible": True, "align": "right"},
    {"id": "days_1_30", "label": "1-30", "default_visible": True, "align": "right"},
    {"id": "days_31_60", "label": "31-60", "default_visible": True, "align": "right"},
    {"id": "days_61_90", "label": "61-90", "default_visible": True, "align": "right"},
    {"id": "days_91_plus", "label": "91+", "default_visible": True, "align": "right"},
    {"id": "total", "label": "Total", "default_visible": True, "align": "right"},
]

AR_AGING_DETAIL_COLUMNS: list[ColumnDef] = [
    {"id": "party", "label": "Customer", "default_visible": True, "align": "left"},
    {"id": "invoice_no", "label": "Invoice No.", "default_visible": True, "align": "left"},
    {"id": "invoice_date", "label": "Invoice Date", "default_visible": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "align": "left"},
    {"id": "days_past_due", "label": "Days Past Due", "default_visible": True, "align": "right"},
    {"id": "bucket", "label": "Bucket", "default_visible": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
]

AP_AGING_DETAIL_COLUMNS: list[ColumnDef] = [
    {"id": "party", "label": "Supplier", "default_visible": True, "align": "left"},
    {"id": "bill_no", "label": "Bill No.", "default_visible": True, "align": "left"},
    {"id": "bill_date", "label": "Bill Date", "default_visible": True, "align": "left"},
    {"id": "due_date", "label": "Due Date", "default_visible": True, "align": "left"},
    {"id": "days_past_due", "label": "Days Past Due", "default_visible": True, "align": "right"},
    {"id": "bucket", "label": "Bucket", "default_visible": True, "align": "left"},
    {"id": "balance_due", "label": "Balance Due", "default_visible": True, "align": "right"},
]

JOURNAL_LIST_COLUMNS: list[ColumnDef] = [
    {"id": "journal_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "journal_no", "label": "Journal No.", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "memo", "label": "Memo", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "total_debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "total_credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
]

BS_SUMMARY_COLUMNS: list[ColumnDef] = [
    {"id": "section", "label": "Section", "default_visible": True, "align": "left"},
    {"id": "total_balance", "label": "Total", "default_visible": True, "align": "right"},
]

BS_DETAIL_COLUMNS: list[ColumnDef] = [
    {"id": "section", "label": "Section", "default_visible": True, "align": "left"},
    {"id": "account_type", "label": "Account Type", "default_visible": True, "align": "left"},
    {"id": "account_code", "label": "Code", "default_visible": True, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": True, "align": "left"},
    {"id": "balance", "label": "Balance", "default_visible": True, "align": "right"},
]

SALES_BY_CUSTOMER_COLUMNS: list[ColumnDef] = [
    {"id": "customer", "label": "Customer", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "invoice_count", "label": "Invoices", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "total_sales", "label": "Total Sales", "default_visible": True, "sortable": True, "align": "right"},
]

EXPENSES_BY_SUPPLIER_COLUMNS: list[ColumnDef] = [
    {"id": "supplier", "label": "Supplier", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "bill_count", "label": "Bills", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "total_expenses", "label": "Total Expenses", "default_visible": True, "sortable": True, "align": "right"},
]

ACCOUNT_BALANCES_COLUMNS: list[ColumnDef] = [
    {"id": "account_code", "label": "Code", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_name", "label": "Account Name", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "section", "label": "Section", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_type", "label": "Account Type", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "currency_code", "label": "Currency", "default_visible": False, "sortable": True, "align": "left"},
    {"id": "starting_balance", "label": "Starting Balance", "default_visible": False, "sortable": True, "align": "right"},
    {"id": "register_delta", "label": "Register Activity", "default_visible": False, "sortable": True, "align": "right"},
    {"id": "balance", "label": "Balance", "default_visible": True, "sortable": True, "align": "right"},
]

VENDOR_BALANCES_COLUMNS: list[ColumnDef] = [
    {"id": "supplier_name", "label": "Supplier", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "currency_code", "label": "Currency", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "open_balance", "label": "Open Balance", "default_visible": True, "sortable": True, "align": "right"},
]

PROJECT_PROFITABILITY_COLUMNS: list[ColumnDef] = [
    {"id": "project_name", "label": "Project", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "customer_name", "label": "Customer", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "status", "label": "Status", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "income", "label": "Income", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "costs", "label": "Costs", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "profit", "label": "Profit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "profit_margin_pct", "label": "Margin %", "default_visible": False, "sortable": True, "align": "right"},
]

BUDGET_OVERVIEW_COLUMNS: list[ColumnDef] = [
    {"id": "project_name", "label": "Project", "default_visible": True, "align": "left"},
    {"id": "customer_name", "label": "Customer", "default_visible": True, "align": "left"},
    {"id": "status", "label": "Status", "default_visible": True, "align": "left"},
    {"id": "start_date", "label": "Start Date", "default_visible": True, "align": "left"},
    {"id": "end_date", "label": "End Date", "default_visible": True, "align": "left"},
    {"id": "budget_amount", "label": "Budget", "default_visible": True, "align": "right"},
]

BUDGET_VS_ACTUAL_COLUMNS: list[ColumnDef] = [
    {"id": "project_name", "label": "Project", "default_visible": True, "align": "left"},
    {"id": "customer_name", "label": "Customer", "default_visible": True, "align": "left"},
    {"id": "status", "label": "Status", "default_visible": True, "align": "left"},
    {"id": "budget_amount", "label": "Budget", "default_visible": True, "align": "right"},
    {"id": "actual_costs", "label": "Actual Costs", "default_visible": True, "align": "right"},
    {"id": "remaining_budget", "label": "Remaining", "default_visible": True, "align": "right"},
    {"id": "budget_used_pct", "label": "Used %", "default_visible": True, "align": "right"},
]

PROJECT_PROFITABILITY_DETAIL_COLUMNS: list[ColumnDef] = [
    {"id": "label", "label": "Project / Date", "default_visible": True, "align": "left"},
    {"id": "type", "label": "Type", "default_visible": True, "align": "left"},
    {"id": "reference", "label": "Reference", "default_visible": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "align": "left"},
    {"id": "income", "label": "Income", "default_visible": True, "align": "right"},
    {"id": "costs", "label": "Costs", "default_visible": True, "align": "right"},
    {"id": "profit", "label": "Profit", "default_visible": True, "align": "right"},
]

PROFIT_LOSS_COMPARISON_COLUMNS: list[ColumnDef] = [
    {"id": "label", "label": "Account", "default_visible": True, "align": "left"},
    {"id": "amount", "label": "Current Period", "default_visible": True, "align": "right"},
    {"id": "prior_amount", "label": "Prior Period", "default_visible": True, "align": "right"},
    {"id": "variance", "label": "Variance", "default_visible": True, "align": "right"},
    *HIERARCHY_EXTRA_COLUMNS,
]

TRANSACTION_BY_PARTY_COLUMNS: list[ColumnDef] = [
    {"id": "entry_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "source", "label": "Type", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "reference", "label": "Num", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account_code", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Memo/Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "debit", "label": "Debit", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "credit", "label": "Credit", "default_visible": True, "sortable": True, "align": "right"},
]

SALES_DETAIL_COLUMNS: list[ColumnDef] = [
    {"id": "customer", "label": "Customer", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "invoice_no", "label": "Invoice No.", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "invoice_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "product_service", "label": "Product/Service", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "quantity", "label": "Qty", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "rate", "label": "Rate", "default_visible": True, "sortable": True, "align": "right"},
    {"id": "amount", "label": "Amount", "default_visible": True, "sortable": True, "align": "right"},
]

EXPENSES_DETAIL_COLUMNS: list[ColumnDef] = [
    {"id": "supplier", "label": "Supplier", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "doc_type", "label": "Type", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "doc_no", "label": "Num", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "doc_date", "label": "Date", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "account", "label": "Account", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "description", "label": "Description", "default_visible": True, "sortable": True, "align": "left"},
    {"id": "amount", "label": "Amount", "default_visible": True, "sortable": True, "align": "right"},
]

TRANSACTION_LIST_BY_CUSTOMER_UNITS_FILES_COLUMNS: list[ColumnDef] = [
    {"id": "label", "label": "Date", "default_visible": True, "align": "left"},
    {"id": "type", "label": "Transaction type", "default_visible": True, "align": "left"},
    {"id": "number", "label": "Num", "default_visible": True, "align": "left"},
    {"id": "posting", "label": "Posting", "default_visible": True, "align": "left"},
    {"id": "memo", "label": "Memo", "default_visible": True, "align": "left"},
    {"id": "account_full_name", "label": "Account full name", "default_visible": True, "align": "left"},
    {"id": "amount", "label": "Amount", "default_visible": True, "align": "right"},
]

REPORT_COLUMN_DEFS: dict[str, list[ColumnDef]] = {
    "balance_sheet": BALANCE_SHEET_COLUMNS,
    "balance_sheet_summary": BS_SUMMARY_COLUMNS,
    "balance_sheet_detail": BS_DETAIL_COLUMNS,
    "profit_loss": PROFIT_LOSS_COLUMNS,
    "profit_loss_detail": PROFIT_LOSS_COLUMNS,
    "profit_loss_comparison": PROFIT_LOSS_COMPARISON_COLUMNS,
    "general_ledger": GENERAL_LEDGER_COLUMNS,
    "transaction_list_by_date": TRANSACTION_LIST_COLUMNS,
    "transaction_list_by_customer": TRANSACTION_LIST_BY_CUSTOMER_UNITS_FILES_COLUMNS
    + [{"id": "customer", "label": "Customer", "default_visible": True, "sortable": True, "align": "left"}],
    "transaction_list_by_supplier": TRANSACTION_BY_PARTY_COLUMNS
    + [{"id": "supplier", "label": "Supplier", "default_visible": True, "sortable": True, "align": "left"}],
    "transaction_detail_by_account": TRANSACTION_DETAIL_BY_ACCOUNT_COLUMNS,
    "trial_balance": TRIAL_BALANCE_COLUMNS,
    "account_list": ACCOUNT_LIST_COLUMNS,
    "account_balances": ACCOUNT_BALANCES_COLUMNS,
    "open_invoices": OPEN_INVOICES_COLUMNS,
    "unpaid_bills": UNPAID_BILLS_COLUMNS,
    "ar_aging_summary": AGING_SUMMARY_COLUMNS,
    "ar_aging_detail": AR_AGING_DETAIL_COLUMNS,
    "ap_aging_summary": AGING_SUMMARY_COLUMNS,
    "ap_aging_detail": AP_AGING_DETAIL_COLUMNS,
    "journal_list": JOURNAL_LIST_COLUMNS,
    "sales_by_customer_summary": SALES_BY_CUSTOMER_COLUMNS,
    "sales_by_customer_detail": SALES_DETAIL_COLUMNS,
    "expenses_by_supplier_summary": EXPENSES_BY_SUPPLIER_COLUMNS,
    "expenses_by_supplier_detail": EXPENSES_DETAIL_COLUMNS,
    "vendor_balances": VENDOR_BALANCES_COLUMNS,
    "project_profitability": PROJECT_PROFITABILITY_COLUMNS,
    "transaction_list_by_customer_units_files": TRANSACTION_LIST_BY_CUSTOMER_UNITS_FILES_COLUMNS,
    "profit_loss_by_customer": PROFIT_LOSS_BY_CUSTOMER_COLUMNS,
    "profit_loss_by_month": PROFIT_LOSS_BY_MONTH_COLUMNS,
    "statement_of_cash_flows": CASH_FLOW_COLUMNS,
    "budget_overview": BUDGET_OVERVIEW_COLUMNS,
    "budget_vs_actual": BUDGET_VS_ACTUAL_COLUMNS,
    "project_profitability_detail": PROJECT_PROFITABILITY_DETAIL_COLUMNS,
}

REPORT_TITLES: dict[str, str] = {
    "balance_sheet": "Balance Sheet",
    "balance_sheet_summary": "Balance Sheet Summary",
    "balance_sheet_detail": "Balance Sheet Detail",
    "profit_loss": "Profit and Loss",
    "profit_loss_detail": "Profit and Loss Detail",
    "profit_loss_comparison": "Profit and Loss Comparison",
    "profit_loss_by_customer": "Profit and Loss by Customer",
    "profit_loss_by_month": "Profit and Loss by Month",
    "general_ledger": "General Ledger",
    "transaction_list_by_date": "Transaction List by Date",
    "transaction_list_by_customer": "Transaction List by Customer",
    "transaction_list_by_supplier": "Transaction List by Supplier",
    "transaction_detail_by_account": "Transaction Detail by Account",
    "trial_balance": "Trial Balance",
    "account_list": "Account List",
    "account_balances": "Account Balances",
    "open_invoices": "Open Invoices",
    "unpaid_bills": "Unpaid Bills",
    "ar_aging_summary": "Accounts Receivable Aging Summary",
    "ar_aging_detail": "Accounts Receivable Aging Detail",
    "ap_aging_summary": "Accounts Payable Aging Summary",
    "ap_aging_detail": "Accounts Payable Aging Detail",
    "journal_list": "Journal",
    "sales_by_customer_summary": "Sales by Customer Summary",
    "sales_by_customer_detail": "Sales by Customer Detail",
    "expenses_by_supplier_summary": "Expenses by Supplier Summary",
    "expenses_by_supplier_detail": "Expenses by Supplier Detail",
    "statement_of_cash_flows": "Statement of Cash Flows",
    "budget_overview": "Budget Overview",
    "budget_vs_actual": "Budget vs Actuals",
    "vendor_balances": "Vendor Balances",
    "project_profitability": "Project Profitability",
    "project_profitability_detail": "Project Profitability Detail",
    "transaction_list_by_customer_units_files": "Transaction List by Customer (Units / Files)",
}

REPORT_DESCRIPTIONS: dict[str, str] = {
    "balance_sheet": "Assets, liabilities, and equity as of a selected date.",
    "balance_sheet_summary": "High-level balance sheet sections and totals.",
    "balance_sheet_detail": "All balance sheet accounts in a flat list.",
    "profit_loss": "Income and expenses for a selected period.",
    "profit_loss_detail": "Income and expense accounts expanded to leaf detail.",
    "profit_loss_comparison": "Compare income and expenses to the prior period of equal length.",
    "profit_loss_by_customer": "Income, costs, and net income grouped by customer.",
    "profit_loss_by_month": "Income, cost of sales, expenses, and net income by month.",
    "general_ledger": "Detailed register and journal activity for a period.",
    "transaction_list_by_date": "All transactions sorted by date.",
    "transaction_list_by_customer": "Customer/project transactions with expand/collapse groups.",
    "transaction_list_by_supplier": "Supplier bills, payments, and expenses.",
    "transaction_detail_by_account": "Detailed activity for one account.",
    "trial_balance": "Debit and credit balances with tie-out validation.",
    "account_list": "Chart of accounts listing.",
    "account_balances": "Chart of accounts with balances as of a selected date.",
    "open_invoices": "Open and partially paid customer invoices.",
    "unpaid_bills": "Open supplier bills with balances due.",
    "ar_aging_summary": "Customer receivables by aging bucket.",
    "ar_aging_detail": "Open invoices with aging buckets.",
    "ap_aging_summary": "Supplier payables by aging bucket.",
    "ap_aging_detail": "Open bills with aging buckets.",
    "journal_list": "Journal entry headers for a period.",
    "sales_by_customer_summary": "Invoice totals grouped by customer.",
    "sales_by_customer_detail": "Invoice line detail grouped by customer.",
    "expenses_by_supplier_summary": "Bill totals grouped by supplier.",
    "expenses_by_supplier_detail": "Bill and expense line detail grouped by supplier.",
    "statement_of_cash_flows": "Cash movements classified into operating, investing, and financing activities.",
    "budget_overview": "Stored project budgets with customer, status, and schedule context.",
    "budget_vs_actual": "Project budgets compared with actual costs for the selected period.",
    "vendor_balances": "Open supplier balances.",
    "project_profitability": "Project income, costs, and margin.",
    "project_profitability_detail": "Project income and cost documents expanded to transaction detail.",
    "transaction_list_by_customer_units_files": "Project transactions grouped into Units and Files.",
}

REPORT_CATEGORIES: dict[str, str] = {
    "balance_sheet": "business_overview",
    "balance_sheet_summary": "business_overview",
    "balance_sheet_detail": "business_overview",
    "profit_loss": "business_overview",
    "profit_loss_by_customer": "business_overview",
    "profit_loss_by_month": "business_overview",
    "trial_balance": "for_accountant",
    "general_ledger": "for_accountant",
    "transaction_list_by_date": "for_accountant",
    "transaction_list_by_customer": "sales",
    "transaction_list_by_supplier": "expenses",
    "transaction_detail_by_account": "for_accountant",
    "journal_list": "for_accountant",
    "account_list": "for_accountant",
    "account_balances": "business_overview",
    "statement_of_cash_flows": "business_overview",
    "budget_overview": "management",
    "budget_vs_actual": "management",
    "open_invoices": "sales",
    "sales_by_customer_summary": "sales",
    "sales_by_customer_detail": "sales",
    "ar_aging_summary": "sales",
    "ar_aging_detail": "sales",
    "unpaid_bills": "expenses",
    "expenses_by_supplier_summary": "expenses",
    "expenses_by_supplier_detail": "expenses",
    "ap_aging_summary": "payables",
    "ap_aging_detail": "payables",
    "vendor_balances": "payables",
    "project_profitability": "projects",
    "project_profitability_detail": "projects",
    "transaction_list_by_customer_units_files": "projects",
}

FEATURED_REPORT_IDS = frozenset(
    {
        "balance_sheet",
        "profit_loss",
        "general_ledger",
        "trial_balance",
        "account_balances",
        "open_invoices",
        "unpaid_bills",
    }
)

COMING_SOON_REPORT_IDS = frozenset()

RENDER_MODES: dict[str, str] = {
    "balance_sheet": "hierarchy",
    "balance_sheet_summary": "table",
    "balance_sheet_detail": "table",
    "profit_loss": "hierarchy",
    "profit_loss_detail": "hierarchy",
    "profit_loss_comparison": "hierarchy",
    "profit_loss_by_customer": "table",
    "profit_loss_by_month": "table",
    "statement_of_cash_flows": "hierarchy",
    "general_ledger": "table",
    "transaction_list_by_date": "table",
    "transaction_list_by_customer": "hierarchy",
    "transaction_list_by_supplier": "table",
    "transaction_detail_by_account": "table",
    "trial_balance": "table",
    "account_list": "table",
    "account_balances": "table",
    "open_invoices": "table",
    "unpaid_bills": "table",
    "ar_aging_summary": "table",
    "ar_aging_detail": "table",
    "ap_aging_summary": "table",
    "ap_aging_detail": "table",
    "journal_list": "table",
    "sales_by_customer_summary": "table",
    "sales_by_customer_detail": "table",
    "expenses_by_supplier_summary": "table",
    "expenses_by_supplier_detail": "table",
    "vendor_balances": "table",
    "project_profitability": "table",
    "transaction_list_by_customer_units_files": "hierarchy",
    "budget_overview": "table",
    "budget_vs_actual": "table",
    "project_profitability_detail": "hierarchy",
}

USES_AS_OF_DATE: dict[str, bool] = {
    "balance_sheet": True,
    "balance_sheet_summary": True,
    "balance_sheet_detail": True,
    "profit_loss": False,
    "profit_loss_by_customer": False,
    "profit_loss_by_month": False,
    "statement_of_cash_flows": False,
    "general_ledger": False,
    "transaction_list_by_date": False,
    "transaction_detail_by_account": False,
    "trial_balance": True,
    "account_list": False,
    "account_balances": True,
    "open_invoices": False,
    "unpaid_bills": False,
    "ar_aging_summary": True,
    "ar_aging_detail": True,
    "ap_aging_summary": True,
    "ap_aging_detail": True,
    "journal_list": False,
    "sales_by_customer_summary": False,
    "sales_by_customer_detail": False,
    "expenses_by_supplier_summary": False,
    "expenses_by_supplier_detail": False,
    "vendor_balances": False,
    "project_profitability": False,
    "budget_overview": False,
    "budget_vs_actual": False,
    "project_profitability_detail": False,
}


def default_column_ids(report_id: str) -> list[str]:
    """Return column ids marked default_visible for a report."""
    defs = REPORT_COLUMN_DEFS.get(report_id, [])
    return [col["id"] for col in defs if col.get("default_visible", True)]


def normalize_column_id(report_id: str, column_id: str | None) -> str | None:
    """Normalize legacy/client column ids for a report."""
    if report_id == "transaction_detail_by_account" and column_id == "source":
        return "transaction_type"
    return column_id


def resolve_columns(report_id: str, selected: list[str] | None) -> list[ColumnDef]:
    """Return column defs, optionally filtered to selected ids in client order."""
    defs = REPORT_COLUMN_DEFS.get(report_id, [])
    if not selected:
        defaults = default_column_ids(report_id)
        if defaults:
            selected = defaults
        else:
            return list(defs)
    selected = [
        normalized
        for col_id in selected
        if (normalized := normalize_column_id(report_id, col_id))
    ]
    allowed = {col["id"] for col in defs}
    ids = [col_id for col_id in selected if col_id in allowed]
    if not ids:
        ids = default_column_ids(report_id) or [col["id"] for col in defs]
    by_id = {col["id"]: col for col in defs}
    return [by_id[col_id] for col_id in ids]


def sortable_column_ids(report_id: str) -> frozenset[str]:
    """Column ids that may be used for sort_by."""
    return frozenset(
        col["id"] for col in REPORT_COLUMN_DEFS.get(report_id, []) if col.get("sortable")
    )


def validate_sort(report_id: str, sort_by: str | None, sort_dir: str | None) -> tuple[str | None, str]:
    """Validate sort params; return normalized (sort_by, sort_dir)."""
    allowed = sortable_column_ids(report_id)
    direction = (sort_dir or "asc").lower()
    if direction not in ("asc", "desc"):
        raise ValueError("sort_dir must be asc or desc.")
    if not sort_by:
        return None, direction
    sort_by = normalize_column_id(report_id, sort_by)
    if sort_by not in allowed:
        raise ValueError(f"sort_by {sort_by!r} is not allowed for this report.")
    return sort_by, direction
