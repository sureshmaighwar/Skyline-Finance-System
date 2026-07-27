"""Shared Units/Company account-scope filter for financial reports."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.db.models import QuerySet

from core.financial_reports.schemas import BaseReportParams
from core.models import BankRegisterEntry, BillPaymentLine, Expense, InvoicePaymentLine

ACCOUNT_SCOPE_FILTER: dict[str, Any] = {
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
}

ACCOUNT_SCOPES: dict[str, dict[str, Any]] = {
    "units": {
        "label": "Units",
        "codes": ("11107",),
        "direct_income_codes": ("11107",),
    },
    "company": {
        "label": "Company",
        "codes": ("11101", "11102", "11103", "11104", "11105"),
        "direct_income_codes": (),
    },
}


def selected_account_scope(params: BaseReportParams) -> tuple[str, dict[str, Any]] | None:
    raw = str(params.filters.get("account_scope") or "").strip().lower()
    if not raw or raw == "all":
        return None
    scope = ACCOUNT_SCOPES.get(raw)
    if scope is None:
        return None
    return raw, scope


def account_scope_codes(params: BaseReportParams) -> tuple[str, ...]:
    selected = selected_account_scope(params)
    if not selected:
        return ()
    return tuple(selected[1]["codes"])


def filter_account_queryset(qs: QuerySet, params: BaseReportParams, *, code_field: str = "code") -> QuerySet:
    codes = account_scope_codes(params)
    if not codes:
        return qs
    return qs.filter(**{f"{code_field}__in": codes})


def filter_register_queryset(qs: QuerySet, params: BaseReportParams, *, account_field: str = "bank_account") -> QuerySet:
    codes = account_scope_codes(params)
    if not codes:
        return qs
    return qs.filter(**{f"{account_field}__code__in": codes})


def scoped_register_source_ids(
    params: BaseReportParams,
    *,
    source_type: str | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> set[int]:
    """Return source document ids whose register rows are in the selected scope.

    The Units/Company selector is based on the cash/source account codes
    (11107 or 11101-11105). Document-style reports can use this to keep only
    invoices, bills, expenses, payments, or journal entries that were posted
    through those accounts.
    """
    codes = account_scope_codes(params)
    if not codes:
        return set()
    qs = BankRegisterEntry.objects.filter(
        bank_account__code__in=codes,
        affects_balance=True,
        source_id__isnull=False,
        entry_date__gte=from_date or params.from_date,
        entry_date__lte=to_date or params.to_date,
    )
    if source_type:
        qs = qs.filter(source_type=source_type)
    return set(qs.values_list("source_id", flat=True))


def scoped_invoice_ids(params: BaseReportParams) -> set[int]:
    """Invoice ids connected to the selected source accounts."""
    invoice_ids = scoped_register_source_ids(params, source_type=BankRegisterEntry.SOURCE_INVOICE)
    payment_ids = scoped_register_source_ids(params, source_type=BankRegisterEntry.SOURCE_INVOICE_PAYMENT)
    if payment_ids:
        invoice_ids.update(
            InvoicePaymentLine.objects.filter(invoice_payment_id__in=payment_ids).values_list(
                "invoice_id", flat=True
            )
        )
    return invoice_ids


def scoped_bill_ids(params: BaseReportParams) -> set[int]:
    """Bill ids connected to the selected source accounts."""
    bill_ids = scoped_register_source_ids(params, source_type=BankRegisterEntry.SOURCE_BILL)
    payment_ids = scoped_register_source_ids(params, source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT)
    if payment_ids:
        bill_ids.update(
            BillPaymentLine.objects.filter(bill_payment_id__in=payment_ids).values_list("bill_id", flat=True)
        )
    return bill_ids


def scoped_expense_ids(params: BaseReportParams) -> set[int]:
    """Expense ids connected to the selected source accounts."""
    expense_ids = scoped_register_source_ids(params, source_type=BankRegisterEntry.SOURCE_EXPENSE)
    codes = account_scope_codes(params)
    if codes:
        expense_ids.update(
            Expense.objects.filter(
                payment_account__code__in=codes,
                payment_date__gte=params.from_date,
                payment_date__lte=params.to_date,
            ).values_list("id", flat=True)
        )
    return expense_ids


def account_scope_meta(params: BaseReportParams) -> dict[str, Any]:
    selected = selected_account_scope(params)
    if not selected:
        return {"account_scope": "all", "account_scope_label": "All", "account_scope_codes": []}
    key, scope = selected
    return {
        "account_scope": key,
        "account_scope_label": scope["label"],
        "account_scope_codes": list(scope["codes"]),
    }
