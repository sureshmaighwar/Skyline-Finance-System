"""Parse GL all-accounts workbook Summary tab for reconciliation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

try:
    import openpyxl
except Exception:  # pragma: no cover
    openpyxl = None  # type: ignore[assignment]


_ACCOUNT_CODE_RE = re.compile(r"^(\d{4,5})\b")


@dataclass(frozen=True)
class SummaryAccountRow:
    account_label: str
    account_code: str
    transaction_count: int
    total_debit: Decimal
    total_credit: Decimal
    net_amount: Decimal


def extract_account_code(label: str) -> str:
    """Return leading numeric account code from Summary or sheet label."""
    match = _ACCOUNT_CODE_RE.match((label or "").strip())
    return match.group(1) if match else ""


def normalize_account_label(label: str) -> str:
    text = (label or "").strip().lower()
    text = text.replace("(a/p)", "(ap)").replace("(a/r)", "(ar)")
    text = re.sub(r"\s+", " ", text)
    return text


def parse_summary_sheet(workbook_path: str | Path) -> list[SummaryAccountRow]:
    """Read Summary tab transaction counts and amounts per account."""
    if openpyxl is None:
        raise ValueError("openpyxl is required to parse GL workbook Summary tab.")
    path = Path(workbook_path)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if "Summary" not in wb.sheetnames:
        wb.close()
        return []
    ws = wb["Summary"]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    header_idx: int | None = None
    headers: list[str] = []
    for idx, row in enumerate(rows[:20]):
        if not row:
            continue
        cells = [str(c or "").strip() for c in row]
        joined = " ".join(cells).lower()
        if "account" in joined and "transaction" in joined:
            header_idx = idx
            headers = cells
            break
    if header_idx is None:
        return []

    col_map: dict[str, int] = {}
    for i, h in enumerate(headers):
        key = h.strip().lower()
        if key:
            col_map[key] = i

    def _col(*names: str) -> int | None:
        for name in names:
            for key, idx in col_map.items():
                if name in key:
                    return idx
        return None

    account_col = _col("account") or 0
    tx_col = _col("transaction")
    debit_col = _col("debit")
    credit_col = _col("credit")
    net_col = _col("net")

    out: list[SummaryAccountRow] = []
    for row in rows[header_idx + 1 :]:
        if not row or not row[account_col]:
            continue
        label = str(row[account_col]).strip()
        if label.lower().startswith("total"):
            continue
        try:
            tx_count = int(float(row[tx_col])) if tx_col is not None and row[tx_col] is not None else 0
        except (TypeError, ValueError):
            tx_count = 0
        debit = (
            Decimal(str(row[debit_col] or "0")).quantize(Decimal("0.01"))
            if debit_col is not None
            else Decimal("0")
        )
        credit = (
            Decimal(str(row[credit_col] or "0")).quantize(Decimal("0.01"))
            if credit_col is not None
            else Decimal("0")
        )
        net = (
            Decimal(str(row[net_col] or "0")).quantize(Decimal("0.01"))
            if net_col is not None
            else Decimal("0")
        )
        code = extract_account_code(label)
        if not code and tx_count == 0:
            continue
        out.append(
            SummaryAccountRow(
                account_label=label,
                account_code=code,
                transaction_count=tx_count,
                total_debit=debit,
                total_credit=credit,
                net_amount=net,
            )
        )
    return out


def _match_sheet_for_summary_row(
    row: SummaryAccountRow,
    parsed_counts: dict[str, int],
) -> str:
    """Find workbook sheet tab for a Summary account row."""
    if row.account_code:
        for sheet_name in parsed_counts:
            if extract_account_code(sheet_name) == row.account_code:
                return sheet_name
    norm_label = normalize_account_label(row.account_label)
    for sheet_name in parsed_counts:
        norm_sheet = normalize_account_label(sheet_name)
        if norm_sheet == norm_label:
            return sheet_name
        if norm_label.startswith(norm_sheet[: min(len(norm_sheet), 25)]):
            return sheet_name
        if norm_sheet.startswith(norm_label[: min(len(norm_label), 25)]):
            return sheet_name
    return ""


def build_account_reconciliation(
    summary_rows: list[SummaryAccountRow],
    parsed_counts: dict[str, int],
    parsed_net: dict[str, Decimal],
) -> list[dict[str, Any]]:
    """Compare Summary expectations to parsed workbook rows per account."""
    reconciled: list[dict[str, Any]] = []
    for row in summary_rows:
        sheet = _match_sheet_for_summary_row(row, parsed_counts)
        parsed_tx = parsed_counts.get(sheet, 0) if sheet else 0
        parsed_amount = parsed_net.get(sheet, Decimal("0")) if sheet else Decimal("0")
        delta_tx = parsed_tx - row.transaction_count
        delta_net = (parsed_amount - row.net_amount).quantize(Decimal("0.01"))
        reconciled.append(
            {
                "account_code": row.account_code,
                "account_label": row.account_label,
                "sheet_name": sheet,
                "summary_tx": row.transaction_count,
                "parsed_tx": parsed_tx,
                "tx_delta": delta_tx,
                "summary_net": str(row.net_amount),
                "parsed_net": str(parsed_amount.quantize(Decimal("0.01"))),
                "net_delta": str(delta_net),
            }
        )
    return reconciled
