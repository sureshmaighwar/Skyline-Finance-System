"""Build QuickBooks-style hierarchical rows for Balance Sheet and P&L reports."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.bank_constants import ACCOUNT_TYPE_GROUPS

TWO = Decimal("0.01")

SECTION_LABELS: dict[str, str] = {
    "ASSET": "Assets",
    "LIABILITY": "Liabilities",
    "EQUITY": "Equity",
    "INCOME": "Income",
    "EXPENSE": "Expenses",
}


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


@dataclass
class HierarchyAccountLine:
    """One account row before hierarchy grouping."""

    section: str
    account_type: str
    account_type_label: str
    account_code: str
    account_name: str
    account_id: int
    value: Decimal


def build_hierarchy_rows(
    accounts: list[HierarchyAccountLine],
    *,
    sections: tuple[str, ...],
    value_key: str,
    hide_zero: bool = False,
    trailing_grand_totals: list[tuple[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Decimal]]:
    """
    Build hierarchical report rows and per-section totals.

    trailing_grand_totals: optional list of (label, section_total_key) for grand_total rows
    where section_total_key references keys in returned section_totals dict.
    """
    section_totals: dict[str, Decimal] = {section: Decimal("0") for section in sections}
    rows: list[dict[str, Any]] = []

    grouped: dict[str, dict[str, list[HierarchyAccountLine]]] = {s: {} for s in sections}
    for line in accounts:
        if line.section not in sections:
            continue
        grouped[line.section].setdefault(line.account_type, []).append(line)
        section_totals[line.section] = _quantize(section_totals[line.section] + line.value)

    for section in sections:
        section_label = SECTION_LABELS.get(section, section.title())
        type_groups = grouped[section]
        if not type_groups and hide_zero:
            continue

        has_any = any(
            line.value != Decimal("0") or not hide_zero
            for lines in type_groups.values()
            for line in lines
        )
        if not has_any and hide_zero:
            continue

        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": section_label,
                "section": section,
                "row_key": f"section:{section}",
                value_key: "",
            }
        )

        type_order = [code for code, _label in ACCOUNT_TYPE_GROUPS.get(section, [])]
        for type_code in type_order:
            lines = type_groups.get(type_code, [])
            if not lines:
                continue
            visible_lines = [ln for ln in lines if ln.value != Decimal("0") or not hide_zero]
            if not visible_lines:
                continue
            type_label = visible_lines[0].account_type_label
            rows.append(
                {
                    "row_type": "group_header",
                    "indent_level": 1,
                    "label": type_label,
                    "section": section,
                    "account_type": type_label,
                    "row_key": f"group:{section}:{type_code}",
                    value_key: "",
                }
            )
            for line in sorted(visible_lines, key=lambda item: item.account_code):
                detail_label = line.account_name or line.account_code
                rows.append(
                    {
                        "row_type": "detail",
                        "indent_level": 2,
                        "label": detail_label,
                        "section": section,
                        "account_type": line.account_type_label,
                        "account_code": line.account_code,
                        "account_name": line.account_name,
                        "account_id": line.account_id,
                        "row_key": f"detail:{section}:{line.account_code}",
                        value_key: str(line.value),
                    }
                )

        section_total_label = f"Total {section_label}"
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 1,
                "label": section_total_label,
                "section": section,
                "row_key": f"total:{section}",
                value_key: str(section_totals[section]),
            }
        )

    if trailing_grand_totals:
        for label, total_key in trailing_grand_totals:
            amount = section_totals.get(total_key)
            if amount is None and "+" in total_key:
                parts = [part.strip() for part in total_key.split("+")]
                amount = _quantize(sum(section_totals.get(part, Decimal("0")) for part in parts))
            elif amount is None:
                amount = Decimal("0")
            rows.append(
                {
                    "row_type": "grand_total",
                    "indent_level": 0,
                    "label": label,
                    "row_key": f"grand:{total_key}",
                    value_key: str(amount),
                }
            )

    return rows, section_totals
