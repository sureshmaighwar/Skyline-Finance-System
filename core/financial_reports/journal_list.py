"""Journal list report for journal entry headers within a date range."""

from __future__ import annotations

from typing import Any

from django.conf import settings

from core.financial_reports.schemas import BaseReportParams, resolve_columns
from core.models import JournalEntry

DEFAULT_COLUMNS: list[dict[str, Any]] = [
    {"id": "journal_no", "label": "Journal No", "default_visible": True, "align": "left"},
    {"id": "journal_date", "label": "Date", "default_visible": True, "align": "left"},
    {"id": "memo", "label": "Memo", "default_visible": True, "align": "left"},
    {"id": "currency", "label": "Currency", "default_visible": True, "align": "left"},
    {"id": "is_posted", "label": "Posted", "default_visible": True, "align": "left"},
]


def run_journal_list(params: BaseReportParams) -> dict[str, Any]:
    """Return non-voided journal headers for the selected period."""
    qs = (
        JournalEntry.objects.filter(
            journal_date__gte=params.from_date,
            journal_date__lte=params.to_date,
            voided_at__isnull=True,
        )
        .select_related("currency")
        .order_by("journal_date", "journal_no")
    )
    rows = [
        {
            "journal_no": str(entry.journal_no),
            "journal_date": entry.journal_date.isoformat() if entry.journal_date else None,
            "memo": entry.memo or "",
            "currency": entry.currency.code if entry.currency_id else "EGP",
            "is_posted": bool(entry.is_posted),
        }
        for entry in qs
    ]
    columns = resolve_columns("journal_list", params.columns) or DEFAULT_COLUMNS
    return {
        "meta": {
            "company_name": getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours"),
            "title": "Journal List",
            "report_id": "journal_list",
            "from_date": params.from_date.isoformat(),
            "to_date": params.to_date.isoformat(),
            "render_mode": "table",
        },
        "columns": columns,
        "rows": rows,
        "count": len(rows),
        "page": 1,
        "total_pages": 1,
        "totals": {},
    }
