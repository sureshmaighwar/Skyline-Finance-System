"""Number formatting helpers for financial report output."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

TWO = Decimal("0.01")
THOUSAND = Decimal("1000")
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
    }
)


def normalize_number_format(opts: dict[str, Any] | None) -> dict[str, Any]:
    """Map UI/plan keys (divide_by_1000, round_whole) to formatting options."""
    if not opts:
        return {}
    normalized = dict(opts)
    if normalized.pop("divide_by_1000", False):
        normalized["_divide_by_1000"] = True
    if normalized.pop("round_whole", False):
        normalized["decimal_places"] = 0
    # negative_red is applied client-side only in ReportTable styling.
    normalized.pop("negative_red", None)
    if normalized.get("negative_parentheses") is None and opts.get("negative_red"):
        normalized["negative_parentheses"] = True
    return normalized


def format_decimal(value: Decimal | str | None, opts: dict[str, Any] | None) -> str:
    """Format a decimal according to report number_format options."""
    if value is None or value == "":
        return ""
    amount = Decimal(str(value))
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
    """Apply formatting to money columns in row dicts when number_format is set."""
    if not number_format:
        return rows
    money_ids = {col["id"] for col in columns if col["id"] in MONEY_COLUMN_IDS}
    if not money_ids:
        return rows
    formatted: list[dict[str, Any]] = []
    for row in rows:
        copy = dict(row)
        for col_id in money_ids:
            if col_id in copy:
                copy[col_id] = format_decimal(copy[col_id], number_format)
        formatted.append(copy)
    return formatted
