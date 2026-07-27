"""Balance sheet report: assets, liabilities, and equity as of to_date."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.bank_constants import ACCOUNT_TYPE_GROUPS
from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_meta, filter_account_queryset
from core.financial_reports.hierarchy import HierarchyAccountLine, build_hierarchy_rows
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.report_balance_engine import bulk_balances_as_of
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount

TWO = Decimal("0.01")
BALANCE_SHEET_SECTIONS = ("ASSET", "LIABILITY", "EQUITY")
NET_INCOME_ACCOUNT_TYPE = "equity"


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def _account_type_label(account_type: str) -> str:
    for _section, items in ACCOUNT_TYPE_GROUPS.items():
        for code, label in items:
            if code == account_type:
                return label
    return account_type


def _section_for_account_type(account_type: str) -> str | None:
    for section, items in ACCOUNT_TYPE_GROUPS.items():
        for code, _label in items:
            if code == account_type:
                return section
    return None


# Re-export for backward compatibility with tests and other modules.
def bulk_register_net_delta(account_ids, *, as_of=None, from_date=None, to_date=None):
    from core.financial_reports.report_balance_engine import bulk_register_deltas

    return bulk_register_deltas(
        account_ids,
        as_of=as_of,
        from_date=from_date,
        to_date=to_date,
    )


def compute_account_balance_as_of(account: BankAccount, as_of) -> Decimal:
    from core.financial_reports.report_balance_engine import account_balance_as_of

    return account_balance_as_of(account, as_of)


def _display_value(section: str, balance: Decimal) -> Decimal:
    """Present each account's raw signed (debit-positive) balance, like QuickBooks.

    The attached QuickBooks Balance Sheet shows liabilities and equity on their raw
    signed side (credit balances read negative, e.g. 21100 A/P = -12,073,643), not
    flipped to positive. Presenting the raw signed balance for every section is what
    makes Total Assets == Total Liabilities + Equity tie out to QuickBooks; the prior
    credit-normal flip is what made Total L+E look nothing like QB.
    """
    return _quantize(balance)


def _period_net_income(accounts: list[BankAccount], balances: dict[int, Decimal]) -> Decimal:
    """Net income (income - expenses) in EGP, matching the P&L Net Income line.

    Income accounts store their QuickBooks-natural amount as a positive debit-signed
    delta (revenue), so Net Income == sum(income deltas) - sum(expense-section deltas)
    == income - cogs - expense, the same value the P&L reports. This synthetic Equity
    line closes the period result into equity so the sheet balances like QuickBooks.
    """
    income_total = Decimal("0")
    expense_total = Decimal("0")
    for account in accounts:
        section = _section_for_account_type(account.account_type)
        if section == "INCOME":
            income_total += balances.get(account.id, Decimal("0"))
        elif section == "EXPENSE":
            expense_total += balances.get(account.id, Decimal("0"))
    return _quantize(income_total - expense_total)


def run_balance_sheet(params: BaseReportParams) -> dict[str, Any]:
    """Build hierarchical balance sheet as of to_date."""
    as_of = params.to_date
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    accounts = list(
        filter_account_queryset(
            BankAccount.objects.filter(is_active=True)
            .select_related("currency", "parent")
            .order_by("account_type", "code"),
            params,
        )
    )
    account_ids = [account.id for account in accounts]
    balances = bulk_balances_as_of(account_ids, as_of)

    parent_lookup: dict[int, tuple[str, str]] = {
        account.id: (account.code, account.name) for account in accounts
    }

    lines: list[HierarchyAccountLine] = []
    for account in accounts:
        section = _section_for_account_type(account.account_type)
        if section not in BALANCE_SHEET_SECTIONS:
            continue
        balance = _display_value(section, balances.get(account.id, Decimal("0")))
        if balance == Decimal("0") and hide_zero:
            continue
        lines.append(
            HierarchyAccountLine(
                section=section,
                account_type=account.account_type,
                account_type_label=_account_type_label(account.account_type),
                account_code=account.code,
                account_name=account.name,
                account_id=account.id,
                value=balance,
                parent_id=account.parent_id,
            )
        )

    # Close current-period P&L into Equity as a synthetic "Net Income" line so the
    # sheet balances exactly like QuickBooks.
    net_income = _period_net_income(accounts, balances)
    if net_income != Decimal("0") or not hide_zero:
        lines.append(
            HierarchyAccountLine(
                section="EQUITY",
                account_type=NET_INCOME_ACCOUNT_TYPE,
                account_type_label=_account_type_label(NET_INCOME_ACCOUNT_TYPE),
                account_code="",
                account_name="Net Income",
                account_id=None,
                value=net_income,
                parent_id=None,
            )
        )

    rows, section_totals = build_hierarchy_rows(
        lines,
        sections=BALANCE_SHEET_SECTIONS,
        value_key="balance",
        hide_zero=hide_zero,
        trailing_grand_totals=[("Total Liabilities and Equity", "LIABILITY+EQUITY")],
        parent_lookup=parent_lookup,
    )

    columns = resolve_columns("balance_sheet", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    total_assets = section_totals["ASSET"]
    total_liabilities = section_totals["LIABILITY"]
    total_equity = section_totals["EQUITY"]
    liabilities_and_equity = _quantize(total_liabilities + total_equity)
    totals = {
        "total_assets": str(total_assets),
        "total_liabilities": str(total_liabilities),
        "total_equity": str(total_equity),
        "liabilities_and_equity": str(liabilities_and_equity),
    }
    balance_warning = None
    if abs(total_assets - liabilities_and_equity) > TWO:
        balance_warning = (
            f"Balance check: Assets ({total_assets}) does not equal "
            f"Liabilities + Equity ({liabilities_and_equity})"
        )

    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": REPORT_TITLES["balance_sheet"],
            "report_id": "balance_sheet",
            "from_date": None,
            "to_date": as_of.isoformat(),
            "render_mode": "hierarchy",
            "balance_warning": balance_warning,
        },
        "columns": columns,
        "rows": rows,
        "totals": totals,
    }
