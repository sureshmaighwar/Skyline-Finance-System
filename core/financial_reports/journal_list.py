"""Journal list report for journal entry headers within a date range."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from core.company_profile import letterhead_meta_dict
from core.financial_reports.account_scope import account_scope_codes, account_scope_meta, scoped_register_source_ids
from core.financial_reports.number_format import apply_number_format_to_rows
from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import BankRegisterEntry, JournalEntry

TWO = Decimal("0.01")
EXPORT_ALL_LIMIT = 500_000


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def run_journal_list(params: BaseReportParams) -> dict[str, Any]:
    """Return journal headers with line debit/credit totals for the selected period."""
    qs = (
        JournalEntry.objects.filter(
            journal_date__gte=params.from_date,
            journal_date__lte=params.to_date,
            voided_at__isnull=True,
        )
        .prefetch_related("lines")
        .order_by("journal_date", "journal_no")
    )
    scope_codes = account_scope_codes(params)
    if scope_codes:
        scoped_entry_ids = scoped_register_source_ids(params, source_type=BankRegisterEntry.SOURCE_JOURNAL)
        qs = qs.filter(lines__bank_account__code__in=scope_codes) | qs.filter(id__in=scoped_entry_ids)
        qs = qs.distinct().prefetch_related("lines").order_by("journal_date", "journal_no")
    rows: list[dict[str, Any]] = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for entry in qs:
        line_debit = sum(Decimal(str(line.debit or "0")) for line in entry.lines.all())
        line_credit = sum(Decimal(str(line.credit or "0")) for line in entry.lines.all())
        line_debit = _quantize(line_debit)
        line_credit = _quantize(line_credit)
        total_debit += line_debit
        total_credit += line_credit
        rows.append(
            {
                "journal_date": entry.journal_date.isoformat() if entry.journal_date else "",
                "journal_no": str(entry.journal_no or entry.id),
                "memo": entry.memo or "",
                "total_debit": str(line_debit),
                "total_credit": str(line_credit),
            }
        )

    total_count = len(rows)
    page = max(params.page, 1)
    limit = EXPORT_ALL_LIMIT if params.export_all else min(max(params.limit, 1), 100)
    start = (page - 1) * limit
    page_rows = rows[start : start + limit]
    total_pages = max((total_count + limit - 1) // limit, 1) if limit else 1

    columns = resolve_columns("journal_list", params.columns)
    page_rows = apply_number_format_to_rows(page_rows, columns, params.number_format)
    return {
        "meta": {
            **letterhead_meta_dict(),
            **account_scope_meta(params),
            "title": "Journal",
            "report_id": "journal_list",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": page_rows,
        "count": total_count,
        "page": page,
        "total_pages": total_pages,
        "totals": {
            "total_debit": str(_quantize(total_debit)),
            "total_credit": str(_quantize(total_credit)),
        },
    }
