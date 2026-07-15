"""Profit and loss report: income and expense movement for a period."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.company_profile import letterhead_meta_dict
from core.financial_reports.balance_sheet import _account_type_label, _quantize, _section_for_account_type
from core.financial_reports.hierarchy import HierarchyAccountLine
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.report_balance_engine import _egp_signed_delta, bulk_register_deltas
from core.financial_reports.schemas import REPORT_TITLES, BaseReportParams, resolve_columns
from core.models import BankAccount, BankRegisterEntry, InvoicePaymentLine

COGS_ACCOUNT_TYPE = "cost_of_goods_sold"
PL_INCOME_SECTION = "INCOME"
PL_COGS_SECTION = "COGS"
PL_EXPENSE_SECTION = "EXPENSE"
PL_DISPLAY_SECTIONS = (PL_INCOME_SECTION, PL_COGS_SECTION, PL_EXPENSE_SECTION)
# Backward-compatible alias for detail/comparison runners.
PL_SECTIONS = PL_DISPLAY_SECTIONS
SECTION_LABELS = {
    PL_INCOME_SECTION: "Income",
    PL_COGS_SECTION: "Cost of Sales",
    PL_EXPENSE_SECTION: "Expenses",
}
PL_ACCOUNT_SCOPES: dict[str, dict[str, Any]] = {
    "units": {
        "label": "Units",
        "codes": ("11107",),
        "direct_income_codes": ("11107",),
    },
    "company": {
        "label": "Company",
        "codes": ("11101", "11102", "11103", "11104", "11105"),
        "direct_income_codes": (),
    },
}


def _pl_bucket(account_type: str) -> str | None:
    section = _section_for_account_type(account_type)
    if section == PL_INCOME_SECTION:
        return PL_INCOME_SECTION
    if section == PL_EXPENSE_SECTION:
        if account_type == COGS_ACCOUNT_TYPE:
            return PL_COGS_SECTION
        return PL_EXPENSE_SECTION
    return None


def _signed_period_amount(bucket: str, net_delta: Decimal) -> Decimal:
    """Convert signed register delta to P&L presentation amount.

    In this dataset the GL import stores each account's QuickBooks-natural signed
    amount as the debit-signed register delta: revenue increases land as positive
    (debit-side) deltas, matching how QuickBooks reports income (e.g. account 41000
    register delta +14,866,839 == QB +14,870,439). So the period amount is the raw
    signed delta for every bucket; Gross Profit (income - cogs) and Net Income
    (gross - expense) then match QuickBooks sign and magnitude. Do NOT negate income
    here -- negating it produced Net Income -66.1M instead of QB's -32.1M.
    """
    return _quantize(net_delta)


def _selected_account_scope(params: BaseReportParams) -> tuple[str, dict[str, Any]] | None:
    raw = str(params.filters.get("account_scope") or "").strip().lower()
    if not raw or raw == "all":
        return None
    scope = PL_ACCOUNT_SCOPES.get(raw)
    if scope is None:
        return None
    return raw, scope


def _entry_date_filters(params: BaseReportParams) -> dict[str, Any]:
    return {
        "entry_date__gte": params.from_date,
        "entry_date__lte": params.to_date,
    }


def _add_delta(out: dict[int, Decimal], account_id: int | None, amount: Decimal) -> None:
    if not account_id:
        return
    out[account_id] = _quantize(out.get(account_id, Decimal("0")) + amount)


def _fallback_chart_delta(entry: BankRegisterEntry, bucket: str) -> Decimal:
    amount = Decimal(str(entry.amount or "0"))
    if bucket == PL_INCOME_SECTION:
        signed = amount if entry.side == SIDE_DEBIT else -amount
    else:
        signed = amount if entry.side == SIDE_CREDIT else -amount
    return _quantize(signed)


def _scoped_register_deltas(
    params: BaseReportParams,
    accounts: list[BankAccount],
    scope: dict[str, Any],
) -> dict[int, Decimal]:
    """P&L deltas limited by the selected cash/account group.

    The account-scope filter is business-specific: the selected codes are cash-like
    register accounts, not normal income/expense accounts. For linked documents
    we keep the real P&L accounts by following the source document. For imported
    rows that only carry ``chart_account`` we use that chart account. Unit rental
    cash rows in 11107 without a chart account are treated as direct unit income,
    while transfers stay out of P&L.
    """
    deltas: dict[int, Decimal] = {account.id: Decimal("0") for account in accounts}
    account_by_code = {str(account.code or ""): account for account in accounts}
    pl_account_ids = {
        account.id
        for account in accounts
        if _pl_bucket(account.account_type) is not None
    }

    scope_codes = tuple(scope["codes"])
    direct_income_codes = set(scope.get("direct_income_codes") or ())
    selected_entries = list(
        BankRegisterEntry.objects.filter(
            bank_account__code__in=scope_codes,
            affects_balance=True,
            **_entry_date_filters(params),
        )
        .select_related("bank_account", "chart_account")
        .only(
            "id",
            "bank_account_id",
            "bank_account__code",
            "chart_account_id",
            "chart_account__account_type",
            "source_type",
            "source_id",
            "side",
            "amount",
            "entry_date",
            "affects_balance",
        )
    )

    source_ids_by_type: dict[str, set[int]] = {}
    selected_payment_ids: set[int] = set()
    for entry in selected_entries:
        if entry.source_type == BankRegisterEntry.SOURCE_INVOICE_PAYMENT and entry.source_id:
            selected_payment_ids.add(entry.source_id)
            continue
        if entry.source_id:
            source_ids_by_type.setdefault(entry.source_type, set()).add(entry.source_id)

    sources_with_pl_rows: set[tuple[str, int]] = set()
    for source_type, source_ids in source_ids_by_type.items():
        rows = (
            BankRegisterEntry.objects.filter(
                source_type=source_type,
                source_id__in=source_ids,
                bank_account_id__in=pl_account_ids,
                affects_balance=True,
            )
            .select_related("bank_account")
            .only("bank_account_id", "source_type", "source_id", "side", "amount", "affects_balance")
        )
        for row in rows.iterator(chunk_size=1000):
            bucket = _pl_bucket(row.bank_account.account_type)
            if bucket is None:
                continue
            _add_delta(deltas, row.bank_account_id, _egp_signed_delta(row))
            if row.source_id:
                sources_with_pl_rows.add((row.source_type, row.source_id))

    if selected_payment_ids:
        paid_by_invoice: dict[int, Decimal] = {}
        for line in InvoicePaymentLine.objects.filter(invoice_payment_id__in=selected_payment_ids).only(
            "invoice_id", "payment_amount"
        ):
            _add_delta(paid_by_invoice, line.invoice_id, Decimal(str(line.payment_amount or "0")))

        if paid_by_invoice:
            invoice_rows = list(
                BankRegisterEntry.objects.filter(
                    source_type=BankRegisterEntry.SOURCE_INVOICE,
                    source_id__in=paid_by_invoice.keys(),
                    bank_account_id__in=pl_account_ids,
                    affects_balance=True,
                )
                .select_related("bank_account")
                .only("bank_account_id", "source_id", "side", "amount", "affects_balance")
            )
            totals_by_invoice: dict[int, Decimal] = {}
            for row in invoice_rows:
                if row.source_id:
                    totals_by_invoice[row.source_id] = _quantize(
                        totals_by_invoice.get(row.source_id, Decimal("0"))
                        + abs(_egp_signed_delta(row))
                    )
            for row in invoice_rows:
                if not row.source_id:
                    continue
                invoice_total = totals_by_invoice.get(row.source_id, Decimal("0"))
                paid_amount = paid_by_invoice.get(row.source_id, Decimal("0"))
                if invoice_total == Decimal("0") or paid_amount == Decimal("0"):
                    continue
                signed_invoice_amount = _egp_signed_delta(row)
                allocated = _quantize((abs(signed_invoice_amount) / invoice_total) * paid_amount)
                _add_delta(deltas, row.bank_account_id, allocated)

    for entry in selected_entries:
        source_key = (entry.source_type, entry.source_id) if entry.source_id else None
        if source_key and source_key in sources_with_pl_rows:
            continue
        chart_account = entry.chart_account
        chart_bucket = _pl_bucket(chart_account.account_type) if chart_account else None
        if chart_account and chart_bucket:
            _add_delta(deltas, chart_account.id, _fallback_chart_delta(entry, chart_bucket))
            continue
        bank_code = str(entry.bank_account.code or "")
        if bank_code in direct_income_codes and entry.source_type != BankRegisterEntry.SOURCE_TRANSFER:
            account = account_by_code.get(bank_code)
            _add_delta(deltas, account.id if account else entry.bank_account_id, _egp_signed_delta(entry))

    return deltas


def run_profit_loss(params: BaseReportParams) -> dict[str, Any]:
    """Build QuickBooks-style P&L with Income, COGS, Gross Profit, Expenses, Net Income."""
    hide_zero = bool(params.filters.get("hide_zero_balances"))
    selected_scope = _selected_account_scope(params)
    accounts = list(
        BankAccount.objects.filter(is_active=True)
        .select_related("currency", "parent")
        .order_by("account_type", "code")
    )
    account_ids = [account.id for account in accounts]
    if selected_scope:
        _, scope = selected_scope
        deltas = _scoped_register_deltas(params, accounts, scope)
    else:
        deltas = bulk_register_deltas(
            account_ids,
            from_date=params.from_date,
            to_date=params.to_date,
        )
    bucket_lines: dict[str, list[HierarchyAccountLine]] = {key: [] for key in PL_DISPLAY_SECTIONS}
    bucket_totals: dict[str, Decimal] = {key: Decimal("0") for key in PL_DISPLAY_SECTIONS}

    for account in accounts:
        bucket = _pl_bucket(account.account_type)
        if selected_scope and str(account.code or "") in set(selected_scope[1].get("direct_income_codes") or ()):
            bucket = PL_INCOME_SECTION
        if bucket is None:
            continue
        amount = _signed_period_amount(bucket, deltas.get(account.id, Decimal("0")))
        if amount == Decimal("0") and hide_zero:
            continue
        bucket_totals[bucket] = _quantize(bucket_totals[bucket] + amount)
        bucket_lines[bucket].append(
            HierarchyAccountLine(
                section=bucket,
                account_type=account.account_type,
                account_type_label=_account_type_label(account.account_type),
                account_code=account.code,
                account_name=account.name,
                account_id=account.id,
                value=amount,
                parent_id=account.parent_id,
            )
        )

    rows: list[dict[str, Any]] = []
    for bucket in PL_DISPLAY_SECTIONS:
        lines = bucket_lines[bucket]
        if not lines and hide_zero:
            continue
        rows.append(
            {
                "row_type": "section_header",
                "indent_level": 0,
                "label": SECTION_LABELS[bucket],
                "section": bucket,
                "row_key": f"section:{bucket}",
                "amount": "",
            }
        )
        for line in sorted(lines, key=lambda item: item.account_code):
            label = (
                f"{line.account_code} {line.account_name}".strip()
                if line.account_code
                else line.account_name
            )
            rows.append(
                {
                    "row_type": "detail",
                    "indent_level": 1,
                    "label": label,
                    "section": bucket,
                    "account_type": line.account_type_label,
                    "account_code": line.account_code,
                    "account_name": line.account_name,
                    "account_id": line.account_id,
                    "row_key": f"detail:{bucket}:{line.account_id}",
                    "amount": str(line.value),
                }
            )
        rows.append(
            {
                "row_type": "section_total",
                "indent_level": 0,
                "label": f"Total {SECTION_LABELS[bucket]}",
                "section": bucket,
                "row_key": f"total:{bucket}",
                "amount": str(bucket_totals[bucket]),
            }
        )

    total_income = bucket_totals[PL_INCOME_SECTION]
    total_cogs = bucket_totals[PL_COGS_SECTION]
    gross_profit = _quantize(total_income - total_cogs)
    rows.append(
        {
            "row_type": "subtotal",
            "indent_level": 0,
            "label": "Gross Profit",
            "row_key": "subtotal:gross_profit",
            "amount": str(gross_profit),
        }
    )

    total_expense = bucket_totals[PL_EXPENSE_SECTION]
    net_income = _quantize(gross_profit - total_expense)
    rows.append(
        {
            "row_type": "grand_total",
            "indent_level": 0,
            "label": "Net Income",
            "row_key": "grand:net_income",
            "amount": str(net_income),
        }
    )

    columns = resolve_columns("profit_loss", params.columns)
    rows = apply_number_format_to_rows(rows, columns, params.number_format)

    meta: dict[str, Any] = {
        **letterhead_meta_dict(),
        "title": REPORT_TITLES["profit_loss"],
        "report_id": "profit_loss",
        "from_date": params.from_date.isoformat(),
        "to_date": params.to_date.isoformat(),
        "render_mode": "hierarchy",
    }
    if selected_scope:
        scope_key, scope = selected_scope
        meta["account_scope"] = scope_key
        meta["account_scope_label"] = scope["label"]
        meta["account_scope_codes"] = list(scope["codes"])
    if total_income == Decimal("0") and total_cogs == Decimal("0") and total_expense == Decimal("0"):
        meta["zero_activity_note"] = (
            "No income or expense account activity in this period. "
            "Try the All dates preset to match QuickBooks."
        )
    return {
        "meta": meta,
        "columns": columns,
        "rows": rows,
        "totals": {
            "total_income": str(total_income),
            "total_cogs": str(total_cogs),
            "gross_profit": str(gross_profit),
            "total_expense": str(total_expense),
            "net_income": str(net_income),
        },
    }
