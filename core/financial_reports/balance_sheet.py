"""Balance sheet report: assets, liabilities, and equity as of to_date."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.conf import settings

from core.bank_constants import ACCOUNT_TYPE_GROUPS, SIDE_CREDIT, SIDE_DEBIT
from core.financial_reports.hierarchy import HierarchyAccountLine, build_hierarchy_rows
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount, BankRegisterEntry

TWO = Decimal("0.01")
BALANCE_SHEET_SECTIONS = ("ASSET", "LIABILITY", "EQUITY")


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


def bulk_register_net_delta(
    account_ids: list[int],
    *,
    as_of: date | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[int, Decimal]:
    """Sum register debits minus credits for accounts, optionally date-filtered."""
    if not account_ids:
        return {}
    qs = BankRegisterEntry.objects.filter(bank_account_id__in=account_ids, affects_balance=True)
    if as_of is not None:
        qs = qs.filter(entry_date__lte=as_of)
    if from_date is not None:
        qs = qs.filter(entry_date__gte=from_date)
    if to_date is not None:
        qs = qs.filter(entry_date__lte=to_date)
    from django.db.models import Case, DecimalField, Sum, Value, When

    agg = qs.values("bank_account_id").annotate(
        debits=Sum(
            Case(
                When(side=SIDE_DEBIT, then="amount"),
                default=Value(0),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        ),
        credits=Sum(
            Case(
                When(side=SIDE_CREDIT, then="amount"),
                default=Value(0),
                output_field=DecimalField(max_digits=14, decimal_places=2),
            )
        ),
    )
    out: dict[int, Decimal] = {}
    for row in agg:
        deb = Decimal(str(row["debits"] or "0"))
        cred = Decimal(str(row["credits"] or "0"))
        out[row["bank_account_id"]] = _quantize(deb - cred)
    return out


def compute_account_balance_as_of(account: BankAccount, as_of: date) -> Decimal:
    """starting_balance + register delta through as_of."""
    starting = _quantize(Decimal(str(account.starting_balance or "0")))
    delta = bulk_register_net_delta([account.id], as_of=as_of).get(account.id, Decimal("0"))
    return _quantize(starting + delta)


def run_balance_sheet(params: BaseReportParams) -> dict[str, Any]:
    """Build hierarchical balance sheet as of to_date."""
    as_of = params.to_date
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    accounts = list(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency")
        .order_by("account_type", "code")
    )
    account_ids = [account.id for account in accounts]
    deltas = bulk_register_net_delta(account_ids, as_of=as_of)

    lines: list[HierarchyAccountLine] = []
    for account in accounts:
        section = _section_for_account_type(account.account_type)
        if section not in BALANCE_SHEET_SECTIONS:
            continue
        starting = _quantize(Decimal(str(account.starting_balance or "0")))
        balance = _quantize(starting + deltas.get(account.id, Decimal("0")))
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
            )
        )

    rows, section_totals = build_hierarchy_rows(
        lines,
        sections=BALANCE_SHEET_SECTIONS,
        value_key="balance",
        hide_zero=hide_zero,
        trailing_grand_totals=[("Total Liabilities and Equity", "LIABILITY+EQUITY")],
    )

    columns = resolve_columns("balance_sheet", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    total_assets = section_totals["ASSET"]
    total_liabilities = section_totals["LIABILITY"]
    total_equity = section_totals["EQUITY"]
    totals = {
        "total_assets": str(total_assets),
        "total_liabilities": str(total_liabilities),
        "total_equity": str(total_equity),
        "liabilities_and_equity": str(_quantize(total_liabilities + total_equity)),
    }

    company_name = getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours")
    return {
        "meta": {
            "company_name": company_name,
            "title": REPORT_TITLES["balance_sheet"],
            "report_id": "balance_sheet",
            "from_date": None,
            "to_date": as_of.isoformat(),
            "render_mode": "hierarchy",
        },
        "columns": columns,
        "rows": rows,
        "totals": totals,
    }
