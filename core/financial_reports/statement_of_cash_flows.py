"""Direct-method statement of cash flows from cash-account register activity."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.bank_constants import SIDE_DEBIT
from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_meta, filter_account_queryset
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.report_balance_engine import bulk_balances_as_of
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount, BankRegisterEntry

REPORT_ID = "statement_of_cash_flows"
TWO = Decimal("0.01")
OPERATING = "OPERATING"
INVESTING = "INVESTING"
FINANCING = "FINANCING"
SECTIONS = (OPERATING, INVESTING, FINANCING)
SECTION_LABELS = {
    OPERATING: "Operating Activities",
    INVESTING: "Investing Activities",
    FINANCING: "Financing Activities",
}


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _cash_flow_section(counter_account: BankAccount | None) -> str:
    if counter_account is None:
        return OPERATING
    account_type = counter_account.account_type
    if account_type in {"fixed_assets", "non_current_assets"}:
        return INVESTING
    # Direct-method cash flow should keep ordinary working-capital movements
    # (A/R, A/P, current liabilities, credit cards used for operations) in
    # operating activities. Financing is reserved for owner/equity and long-term
    # debt style accounts.
    if account_type in {"equity", "non_current_liabilities"}:
        return FINANCING
    return OPERATING


def run_statement_of_cash_flows(params: BaseReportParams) -> dict[str, Any]:
    """Classify cash inflows/outflows and reconcile opening to closing cash."""
    cash_qs = BankAccount.objects.filter(is_active=True, account_type="cash_and_equivalents")
    cash_accounts = list(
        filter_account_queryset(cash_qs, params).only(
            "id", "code", "name", "currency_id", "starting_balance"
        )
    )
    cash_ids = [account.id for account in cash_accounts]
    grouped: dict[str, dict[str, Decimal]] = {
        section: defaultdict(Decimal) for section in SECTIONS
    }
    entries = BankRegisterEntry.objects.filter(
        bank_account_id__in=cash_ids,
        entry_date__gte=params.from_date,
        entry_date__lte=params.to_date,
        affects_balance=True,
    ).select_related("chart_account")
    for entry in entries.iterator(chunk_size=2000):
        amount = Decimal(str(entry.amount or "0"))
        if entry.side != SIDE_DEBIT:
            amount = -amount
        counter = entry.chart_account
        section = _cash_flow_section(counter)
        label = (
            f"{counter.code} {counter.name}".strip()
            if counter is not None
            else (entry.entry_name or entry.source_type or "Other cash activity")
        )
        grouped[section][label] += amount

    hide_zero = bool(params.filters.get("hide_zero_balances"))
    rows: list[dict[str, Any]] = []
    section_totals: dict[str, Decimal] = {}
    for section in SECTIONS:
        activities = [
            (label, _quantize(amount))
            for label, amount in sorted(grouped[section].items(), key=lambda item: item[0].casefold())
            if not hide_zero or amount != Decimal("0")
        ]
        total = _quantize(sum((amount for _label, amount in activities), Decimal("0")))
        section_totals[section] = total
        if hide_zero and not activities and total == Decimal("0"):
            continue
        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": SECTION_LABELS[section],
                "section": section,
                "row_key": f"section:{section}",
                "amount": "",
            }
        )
        for index, (label, amount) in enumerate(activities):
            rows.append(
                {
                    "row_type": "detail",
                    "indent_level": 1,
                    "label": label,
                    "section": section,
                    "row_key": f"detail:{section}:{index}",
                    "amount": str(amount),
                }
            )
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 0,
                "label": f"Net Cash from {SECTION_LABELS[section]}",
                "section": section,
                "row_key": f"total:{section}",
                "amount": str(total),
            }
        )

    net_change = _quantize(sum(section_totals.values(), Decimal("0")))
    opening_as_of = params.from_date - timedelta(days=1)
    opening_balances = bulk_balances_as_of(cash_ids, opening_as_of)
    closing_balances = bulk_balances_as_of(cash_ids, params.to_date)
    opening_cash = _quantize(sum(opening_balances.values(), Decimal("0")))
    closing_cash = _quantize(sum(closing_balances.values(), Decimal("0")))
    rows.extend(
        [
            {
                "row_type": "subtotal",
                "indent_level": 0,
                "label": "Net Increase in Cash",
                "row_key": "subtotal:net_change",
                "amount": str(net_change),
            },
            {
                "row_type": "detail",
                "indent_level": 0,
                "label": "Cash at Beginning of Period",
                "row_key": "detail:opening_cash",
                "amount": str(opening_cash),
            },
            {
                "row_type": "grand_total",
                "indent_level": 0,
                "label": "Cash at End of Period",
                "row_key": "grand:closing_cash",
                "amount": str(closing_cash),
            },
        ]
    )

    expected_closing = _quantize(opening_cash + net_change)
    warning = None
    if abs(expected_closing - closing_cash) > TWO:
        warning = (
            f"Cash flow reconciliation differs by {_quantize(closing_cash - expected_closing)}. "
            "Review uncategorized cash activity or opening balances."
        )
    columns = resolve_columns(REPORT_ID, params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES[REPORT_ID],
            "report_id": REPORT_ID,
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "hierarchy",
            "balance_warning": warning,
        },
        "columns": columns,
        "rows": rows,
        "totals": {
            "operating_cash_flow": str(section_totals.get(OPERATING, Decimal("0"))),
            "investing_cash_flow": str(section_totals.get(INVESTING, Decimal("0"))),
            "financing_cash_flow": str(section_totals.get(FINANCING, Decimal("0"))),
            "net_change": str(net_change),
            "opening_cash": str(opening_cash),
            "closing_cash": str(closing_cash),
        },
    }
