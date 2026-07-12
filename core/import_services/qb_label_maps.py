"""QuickBooks export label → internal chart-of-accounts codes."""

from __future__ import annotations

import re

from core.bank_constants import ACCOUNT_TYPE_CODES, DETAIL_TYPES_BY_ACCOUNT


def _normalize_label(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


QB_ACCOUNT_TYPE_MAP: dict[str, str] = {
    "bank": "cash_and_equivalents",
    "cash and cash equivalents": "cash_and_equivalents",
    "accounts receivable (a/r)": "accounts_receivable",
    "accounts receivable": "accounts_receivable",
    "other current assets": "current_assets",
    "fixed assets": "fixed_assets",
    "non-current assets": "non_current_assets",
    "other assets": "non_current_assets",
    "credit card": "credit_card",
    "accounts payable (a/p)": "accounts_payable",
    "accounts payable": "accounts_payable",
    "other current liabilities": "current_liabilities",
    "long term liabilities": "non_current_liabilities",
    "non-current liabilities": "non_current_liabilities",
    "equity": "equity",
    "retained earnings": "equity",
    "income": "income",
    "other income": "other_income",
    "expense": "expense",
    "other expense": "other_expense",
    "cost of sales": "cost_of_goods_sold",
    "cost of sales (cogs)": "cost_of_goods_sold",
    "cost of sales": "cost_of_goods_sold",
    "cost of sales (cos)": "cost_of_goods_sold",
    "cogs": "cost_of_goods_sold",
    "cos": "cost_of_goods_sold",
}

_DETAIL_LABEL_TO_CODE: dict[str, str] = {}
for _account_type, _items in DETAIL_TYPES_BY_ACCOUNT.items():
    for code, label in _items:
        _DETAIL_LABEL_TO_CODE[_normalize_label(label)] = code

# QuickBooks Account List detail labels that differ from internal labels.
QB_DETAIL_TYPE_ALIASES: dict[str, str] = {
    "current": "checking",
    "accounts receivable (a/r)": "accounts_receivable",
    "accounts receivable": "accounts_receivable",
    "cash and cash equivalents": "cash_and_cash_equivalents",
    "other miscellaneous expense": "other_miscellaneous_expense",
    "other miscellaneous income": "other_miscellaneous_income",
    "amortisation": "amortization",
    "exchange gain or loss": "exchange_gain_or_loss",
    "assets available for sale": "investment_other",
    "available for sale assets (short-term)": "investment_other",
    "available for sale assets": "investment_other",
    "allowance for bad debt": "allowance_for_bad_debts",
    "floating deposit": "other_current_assets",
    "machinery and equipment": "machinery_and_equipment",
    "office/general administrative expenses": "office_general_administrative",
    "travel expenses": "travel",
}

# Additional QuickBooks variants and locale spellings (COS/COGS suffixes, British "labour")
QB_DETAIL_TYPE_ALIASES.update({
    "cost of labour - cos": "cost_of_labor_cos",
    "cost of labour (cos)": "cost_of_labor_cos",
    "cost of labour (cogs)": "cost_of_labor_cos",
    "cost of labour": "cost_of_labor",
    "cost of labor - cos": "cost_of_labor_cos",
    "cost of labor (cos)": "cost_of_labor_cos",
    "cost of labor (cogs)": "cost_of_labor_cos",
    "equipment rental - cos": "equipment_rental_cos",
    "other costs of service - cos": "other_costs_of_service_cos",
    "shipping, freight and delivery (cos)": "shipping_freight_delivery_cos",
    "shipping freight and delivery (cos)": "shipping_freight_delivery_cos",
    "shipping, freight and delivery - cos": "shipping_freight_delivery_cos",
    "supplies and materials (cos)": "supplies_and_materials_cos",
    "supplies & materials - cos": "supplies_and_materials_cos",
    "other costs of sales - cos": "other_costs_of_service_cos",
    "exchange gain or loss-1": "exchange_gain_or_loss",
    "paid-in capital or surplus": "paid_in_capital",
})


def map_qb_account_type(label: str) -> tuple[str | None, str | None]:
    """Return (internal_code, warning) for a QB account type label."""
    key = _normalize_label(label)
    if not key:
        return None, "Account type is required."
    if key in QB_ACCOUNT_TYPE_MAP:
        return QB_ACCOUNT_TYPE_MAP[key], None
    if key in ACCOUNT_TYPE_CODES:
        return key, None
    for qb_key, code in QB_ACCOUNT_TYPE_MAP.items():
        if qb_key in key or key in qb_key:
            return code, f"Mapped account type '{label}' using fuzzy match."
    return None, f"Unmapped QuickBooks account type: {label}"


def map_qb_detail_type(account_type: str, label: str) -> tuple[str, str | None]:
    """Return (detail_type_code, warning)."""
    normalized = _normalize_label(label)
    if not normalized:
        defaults = DETAIL_TYPES_BY_ACCOUNT.get(account_type) or []
        return (defaults[0][0] if defaults else ""), None
    alias = QB_DETAIL_TYPE_ALIASES.get(normalized)
    if alias:
        return alias, None
    if normalized in _DETAIL_LABEL_TO_CODE:
        return _DETAIL_LABEL_TO_CODE[normalized], None
    for account_code, items in DETAIL_TYPES_BY_ACCOUNT.items():
        if account_code != account_type:
            continue
        for code, item_label in items:
            item_norm = _normalize_label(item_label)
            if item_norm == normalized or normalized in item_norm or item_norm in normalized:
                return code, f"Mapped detail type '{label}' using fuzzy match."
    return "", f"Unmapped detail type: {label}"


def qb_transaction_kind(tx_type_name: str) -> str:
    """Map QB transaction type label to bank transaction kind."""
    from core.bank_constants import TRANSACTION_KIND_EXPENSE, TRANSACTION_KIND_OTHER, TRANSACTION_KIND_PAYMENT

    key = _normalize_label(tx_type_name)
    if "payment" in key or "deposit" in key or "receive" in key:
        return TRANSACTION_KIND_PAYMENT
    if "expense" in key or "bill" in key or "check" in key:
        return TRANSACTION_KIND_EXPENSE
    return TRANSACTION_KIND_OTHER
