"""Registry of bulk import entity handlers."""

from __future__ import annotations

from typing import Any, Callable

from core.import_services import account_history, bills, chart_of_accounts, expenses, journal, projects, supplier_transactions, suppliers, transfers

Handler = dict[str, Any]

HANDLERS: dict[str, Handler] = {
    chart_of_accounts.ENTITY: {
        "label": "Chart of Accounts",
        "system_fields": chart_of_accounts.SYSTEM_FIELDS,
        "suggested_mapping": chart_of_accounts.suggested_mapping,
        "preview_rows": chart_of_accounts.preview_rows,
        "commit_rows": chart_of_accounts.commit_rows,
        "template_csv": chart_of_accounts.template_csv,
    },
    account_history.ENTITY: {
        "label": "Account History",
        "system_fields": account_history.SYSTEM_FIELDS,
        "suggested_mapping": account_history.suggested_mapping,
        "preview_rows": account_history.preview_rows,
        "commit_rows": account_history.commit_rows,
        "template_csv": account_history.template_csv,
    },
    suppliers.ENTITY: {
        "label": "Suppliers",
        "system_fields": suppliers.SYSTEM_FIELDS,
        "suggested_mapping": suppliers.suggested_mapping,
        "preview_rows": suppliers.preview_rows,
        "commit_rows": suppliers.commit_rows,
        "template_csv": suppliers.template_csv,
    },
    supplier_transactions.ENTITY: {
        "label": "Supplier transactions (QB report)",
        "system_fields": supplier_transactions.SYSTEM_FIELDS,
        "suggested_mapping": supplier_transactions.suggested_mapping,
        "preview_rows": supplier_transactions.preview_rows,
        "commit_rows": supplier_transactions.commit_rows,
        "template_csv": supplier_transactions.template_csv,
    },
    journal.ENTITY: {
        "label": "Journal Entries",
        "system_fields": journal.SYSTEM_FIELDS,
        "suggested_mapping": journal.suggested_mapping,
        "preview_rows": journal.preview_rows,
        "commit_rows": journal.commit_rows,
        "template_csv": journal.template_csv,
    },
    expenses.ENTITY: {
        "label": "Expenses",
        "system_fields": expenses.SYSTEM_FIELDS,
        "suggested_mapping": expenses.suggested_mapping,
        "preview_rows": expenses.preview_rows,
        "commit_rows": expenses.commit_rows,
        "template_csv": expenses.template_csv,
    },
    bills.ENTITY: {
        "label": "Bills",
        "system_fields": bills.SYSTEM_FIELDS,
        "suggested_mapping": bills.suggested_mapping,
        "preview_rows": bills.preview_rows,
        "commit_rows": bills.commit_rows,
        "template_csv": bills.template_csv,
    },
    transfers.ENTITY: {
        "label": "Transfers",
        "system_fields": transfers.SYSTEM_FIELDS,
        "suggested_mapping": transfers.suggested_mapping,
        "preview_rows": transfers.preview_rows,
        "commit_rows": transfers.commit_rows,
        "template_csv": transfers.template_csv,
    },
    projects.ENTITY: {
        "label": "Projects",
        "system_fields": projects.SYSTEM_FIELDS,
        "suggested_mapping": projects.suggested_mapping,
        "preview_rows": projects.preview_rows,
        "commit_rows": projects.commit_rows,
        "template_csv": projects.template_csv,
    },
}

ENTITIES = list(HANDLERS.keys())


def get_handler(entity: str) -> Handler:
    key = (entity or "").strip().lower()
    if key not in HANDLERS:
        raise ValueError(f"Unsupported import entity: {entity}")
    return HANDLERS[key]
