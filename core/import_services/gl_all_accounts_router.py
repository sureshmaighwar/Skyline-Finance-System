"""GL all-accounts transaction routing matrix wrapper."""

from __future__ import annotations

from typing import Any

from core.import_services.base import normalize_header
from core.import_services.gl_transaction_router import (
    RouteResult,
    is_ap_bill_source_row,
    is_ap_payment_source_row,
    is_ap_section_account,
    is_bank_cash_account,
    is_expense_mirror_section,
    preview_route,
    route_gl_row as base_route_gl_row,
)
from core.models import BankAccount

UNMAPPED_TYPE = "UNMAPPED_TYPE"

_REGISTER_ONLY_SKIP_TYPES = frozenset(
    {
        "inventory_qty_adjust",
        "credit_note",
        "sales_receipt",
        "inventory_starting_value",
    }
)


def resolve_route_target(transaction_type: str, *, ledger_account: BankAccount | None) -> str:
    """Return routing target according to the v3 mapping matrix."""
    norm = normalize_header(transaction_type or "")
    if norm in {"expense", "credit_card_charge"}:
        return "expense"
    if norm == "journal_entry":
        return "journal_entry"
    if norm == "bill":
        return "bill"
    if norm in {"bill_payment", "bill_payment_cheque"} or "bill payment" in (transaction_type or "").lower():
        return "bill_payment"
    if norm == "invoice":
        return "invoice"
    if norm in {"payment", "receive_payment", "deposit"}:
        return "invoice_payment"
    if norm == "transfer":
        return "transfer"
    if norm in {"vendor_credit", "supplier_credit"}:
        return "vendor_credit"
    if norm == "exchange_gain_or_loss":
        return "skip"
    if norm in _REGISTER_ONLY_SKIP_TYPES:
        return "skip"
    if norm == "cheque":
        if ledger_account and is_ap_section_account(ledger_account):
            return "bill"
        if ledger_account and is_bank_cash_account(ledger_account):
            return "bill_payment"
        return "expense"
    return "unmapped"


def preview_workbook_route_target(row: dict[str, Any], ledger_account: BankAccount | None) -> str:
    """Resolve linked document target for pipeline ordering (mirrors route_gl_row skips)."""
    tx_type = str(row.get("transaction_type") or "")
    norm = normalize_header(tx_type)
    distribution_account = str(row.get("distribution_account") or "")
    sheet_name = str(row.get("section_account") or row.get("bank_account_code") or "")
    split_label = str(row.get("split_account_raw") or row.get("split_account") or "")

    if ledger_account and is_expense_mirror_section(ledger_account):
        if norm == "bill" or "bill payment" in tx_type.lower():
            return "skip"
    if norm == "bill" and not is_ap_bill_source_row(tx_type, distribution_account):
        return "skip"
    if is_ap_payment_source_row(
        tx_type,
        sheet_name=sheet_name,
        split_label=split_label,
        distribution=distribution_account,
    ):
        return "bill_payment"

    matrix_target = resolve_route_target(tx_type, ledger_account=ledger_account)
    if matrix_target in {"skip", "unmapped"}:
        return matrix_target

    meta = preview_route(row, update_existing=False, skip_duplicates=False)
    return str(meta.get("target_document") or "register_only")


def route_gl_row(
    row: dict[str, Any],
    user,
    *,
    known_keys: frozenset[str] | set[str] | None = None,
    doc_index: dict[str, tuple[str, int, str]] | None = None,
    update_existing: bool = True,
    skip_duplicates: bool = False,
    deferred_payment_match: bool = False,
    post_register: bool = False,
    supplier_fx_index=None,
    repair_missing_document: bool = False,
) -> RouteResult:
    """Route one staged GL row, defaulting to no service-level register posting."""
    tx_type = str(row.get("transaction_type") or "")
    account = None
    account_id = row.get("bank_account_id")
    if account_id:
        account = BankAccount.objects.filter(pk=int(account_id)).first()
    norm = normalize_header(tx_type)
    distribution_account = str(row.get("distribution_account") or "")
    if account and is_expense_mirror_section(account):
        if norm == "bill" or "bill payment" in tx_type.lower():
            return RouteResult(
                status="skipped",
                document_type="skip",
                message="Mirror AP row skipped (bill accrual from AP section)",
            )
    if norm == "bill" and not is_ap_bill_source_row(tx_type, distribution_account):
        return RouteResult(
            status="skipped",
            document_type="bill",
            message="Bill mirror row (register only; AP distribution required)",
        )
    target = resolve_route_target(tx_type, ledger_account=account)
    if target == "unmapped":
        return RouteResult(
            status="skipped",
            document_type="skip",
            message=f"{UNMAPPED_TYPE}: {tx_type}",
        )
    if target == "skip":
        return RouteResult(
            status="skipped",
            document_type="skip",
            message=f"Register-only row skipped: {tx_type}",
        )
    return base_route_gl_row(
        row,
        user,
        known_keys=known_keys,
        doc_index=doc_index,
        update_existing=update_existing,
        skip_duplicates=skip_duplicates,
        deferred_payment_match=deferred_payment_match,
        post_register=post_register,
        supplier_fx_index=supplier_fx_index,
        repair_missing_document=repair_missing_document,
    )
