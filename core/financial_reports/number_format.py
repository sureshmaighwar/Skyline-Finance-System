"""Number formatting helpers for financial report output."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

TWO = Decimal("0.01")
THOUSAND = Decimal("1000")

DEFAULT_REPORT_NUMBER_FORMAT: dict[str, Any] = {
    "use_grouping": True,
    "decimal_places": 2,
    "currency_prefix": "E£",
}

MONEY_COLUMN_IDS = frozenset(
    {
        "balance",
        "amount",
        "debit",
        "credit",
        "open_balance",
        "income",
        "costs",
        "profit",
        "starting_balance",
        "register_delta",
        "prior_amount",
        "variance",
        "total_amount",
        "total_sales",
        "total_expenses",
        "total_balance",
        "profit_margin_pct",
        "budget_amount",
        "actual_costs",
        "remaining_budget",
        "current",
        "1_30",
        "31_60",
        "61_90",
        "91_and_over",
    }
)

TOTAL_MONEY_KEYS = frozenset(
    {
        "total_debit",
        "total_credit",
        "total_balance",
        "total_income",
        "total_costs",
        "total_profit",
    }
)


def normalize_number_format(opts: dict[str, Any] | None) -> dict[str, Any]:
    """Map UI/plan keys (divide_by_1000, round_whole) to formatting options."""
    base = dict(DEFAULT_REPORT_NUMBER_FORMAT)
    if not opts:
        return base
    normalized = dict(opts)
    if normalized.pop("divide_by_1000", False):
        normalized["_divide_by_1000"] = True
    if normalized.pop("round_whole", False):
        normalized["decimal_places"] = 0
    normalized.pop("negative_red", None)
    if normalized.get("negative_parentheses") is None and opts.get("negative_red"):
        normalized["negative_parentheses"] = True
    base.update({k: v for k, v in normalized.items() if v is not None})
    return base


def parse_decimal_value(value: Decimal | str | int | float | None) -> Decimal | None:
    """Parse raw or display-formatted money strings.

    Report rows can contain the configured currency prefix/suffix, grouping
    commas, and accounting parentheses. Totals/export helpers need to be able to
    round-trip those strings back to Decimal safely.
    """
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    text = str(value).strip()
    if not text or text == "—":
        return None
    negative_parentheses = text.startswith("(") and text.endswith(")")
    if negative_parentheses:
        text = text[1:-1].strip()
    text = text.replace(",", "")
    text = re.sub(r"^[^\d.-]+", "", text)
    text = re.sub(r"[^\d.]+$", "", text)
    if negative_parentheses:
        text = f"-{text.lstrip('-')}"
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def format_decimal(value: Decimal | str | None, opts: dict[str, Any] | None) -> str:
    """Format a decimal according to report number_format options."""
    if value is None or value == "":
        return ""
    amount = parse_decimal_value(value)
    if amount is None:
        return str(value)
    opts = normalize_number_format(opts)
    if opts.get("_divide_by_1000"):
        amount = (amount / THOUSAND).quantize(TWO, rounding=ROUND_HALF_UP)
    places = int(opts.get("decimal_places", 2))
    quant = Decimal("1").scaleb(-places)
    rounded = amount.quantize(quant, rounding=ROUND_HALF_UP)
    prefix = str(opts.get("currency_prefix", "") or "")
    suffix = str(opts.get("currency_suffix", "") or "")
    use_grouping = bool(opts.get("use_grouping", True))
    text = f"{rounded:,.{places}f}" if use_grouping else f"{rounded:.{places}f}"
    if opts.get("negative_parentheses") and rounded < 0:
        text = f"({text.lstrip('-')})"
    return f"{prefix}{text}{suffix}"


def apply_number_format_to_rows(
    rows: list[dict[str, Any]],
    columns: list[dict[str, str]],
    number_format: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Apply formatting to money columns in row dicts."""
    money_ids = {col["id"] for col in columns if col["id"] in MONEY_COLUMN_IDS}
    if not money_ids:
        return rows
    fmt = normalize_number_format(number_format)
    formatted: list[dict[str, Any]] = []
    for row in rows:
        copy = dict(row)
        for col_id in money_ids:
            if col_id in copy and copy[col_id] not in (None, ""):
                copy[col_id] = format_decimal(copy[col_id], fmt)
        formatted.append(copy)
    return formatted


def apply_number_format_to_totals(
    totals: dict[str, Any] | None,
    number_format: dict[str, Any] | None,
) -> dict[str, Any]:
    """Format numeric total fields for display/export."""
    if not totals:
        return {}
    fmt = normalize_number_format(number_format)
    out = dict(totals)
    for key, value in totals.items():
        if key in TOTAL_MONEY_KEYS or key in MONEY_COLUMN_IDS:
            if value not in (None, ""):
                out[key] = format_decimal(value, fmt)
    return out
