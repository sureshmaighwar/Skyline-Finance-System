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
    parent_id: int | None = None


def _parent_label(parent_id: int, parent_lookup: dict[int, tuple[str, str]]) -> str:
    code, name = parent_lookup.get(parent_id, ("", ""))
    if code and name:
        return f"{code} {name}"
    return code or name or f"Account {parent_id}"


def _append_account_tree(
    rows: list[dict[str, Any]],
    lines: list[HierarchyAccountLine],
    *,
    section: str,
    value_key: str,
    parent_lookup: dict[int, tuple[str, str]],
    base_indent: int,
    hide_zero: bool,
) -> None:
    """Emit detail rows with QuickBooks-style parent/sub-account nesting."""
    by_id = {line.account_id: line for line in lines}
    children_map: dict[int, list[HierarchyAccountLine]] = {}
    roots: list[HierarchyAccountLine] = []
    for line in lines:
        if line.parent_id and line.parent_id in by_id:
            children_map.setdefault(line.parent_id, []).append(line)
        elif line.parent_id and line.parent_id in parent_lookup:
            children_map.setdefault(line.parent_id, []).append(line)
        else:
            roots.append(line)

    parent_ids_with_children = set(children_map.keys())

    def emit_line(line: HierarchyAccountLine, indent: int) -> None:
        if hide_zero and line.value == Decimal("0"):
            return
        detail_label = f"{line.account_code} {line.account_name}".strip() if line.account_code else line.account_name
        rows.append(
            {
                "row_type": "detail",
                "indent_level": indent,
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

    def emit_parent_block(parent_id: int, child_lines: list[HierarchyAccountLine], indent: int) -> None:
        child_total = _quantize(sum(child.value for child in child_lines))
        parent_line = by_id.get(parent_id)
        if parent_line and (not hide_zero or parent_line.value != Decimal("0") or child_total != Decimal("0")):
            rows.append(
                {
                    "row_type": "group_header",
                    "indent_level": indent,
                    "label": _parent_label(parent_id, parent_lookup),
                    "section": section,
                    "row_key": f"parent:{section}:{parent_id}",
                    value_key: "",
                }
            )
            for child in sorted(child_lines, key=lambda item: item.account_code):
                emit_line(child, indent + 1)
            total = child_total + (parent_line.value if parent_line else Decimal("0"))
            if parent_line and parent_line not in child_lines:
                emit_line(parent_line, indent + 1)
            rows.append(
                {
                    "row_type": "group_total",
                    "indent_level": indent,
                    "label": f"Total for {_parent_label(parent_id, parent_lookup)}",
                    "section": section,
                    "row_key": f"parent_total:{section}:{parent_id}",
                    value_key: str(_quantize(total)),
                }
            )
            return
        for child in sorted(child_lines, key=lambda item: item.account_code):
            emit_line(child, indent)

    emitted_parents: set[int] = set()
    for line in sorted(roots, key=lambda item: item.account_code):
        if line.account_id in parent_ids_with_children:
            emit_parent_block(line.account_id, children_map[line.account_id], base_indent)
            emitted_parents.add(line.account_id)
        elif line.parent_id in parent_ids_with_children and line.parent_id not in emitted_parents:
            emit_parent_block(line.parent_id, children_map[line.parent_id], base_indent)
            emitted_parents.add(line.parent_id)
        elif line.parent_id not in parent_ids_with_children:
            emit_line(line, base_indent)

    for parent_id, child_lines in children_map.items():
        if parent_id in emitted_parents:
            continue
        emit_parent_block(parent_id, child_lines, base_indent)


def build_hierarchy_rows(
    accounts: list[HierarchyAccountLine],
    *,
    sections: tuple[str, ...],
    value_key: str,
    hide_zero: bool = False,
    trailing_grand_totals: list[tuple[str, str]] | None = None,
    parent_lookup: dict[int, tuple[str, str]] | None = None,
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
            parents = parent_lookup or {}
            _append_account_tree(
                rows,
                visible_lines,
                section=section,
                value_key=value_key,
                parent_lookup=parents,
                base_indent=2,
                hide_zero=hide_zero,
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
