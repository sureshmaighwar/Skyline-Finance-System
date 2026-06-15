"""Journal entry bulk import adapter."""

from __future__ import annotations

import csv
import io
from typing import Any

from django.db import transaction

from core import accounting_docs_services as docs
from core.import_services.base import (
    apply_import_balance_policy,
    build_suggested_mapping,
    finalize_import_balance_policy,
    preview_slice,
    summarize_preview_rows,
)

ENTITY = "journal_entries"

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "journal_no": ("journal_no", "journal no", "journal number", "no", "num"),
    "journal_date": ("journal_date", "journal date", "date"),
    "account_code": ("account_code", "account code", "account number", "account"),
    "debit": ("debit",),
    "credit": ("credit",),
    "memo": ("memo", "description"),
    "description": ("line_description", "line description", "line memo", "name"),
}

SYSTEM_FIELDS = [
    {"key": "journal_no", "label": "Journal number", "required": True},
    {"key": "journal_date", "label": "Journal date", "required": True},
    {"key": "account_code", "label": "Account code", "required": True},
    {"key": "debit", "label": "Debit", "required": True},
    {"key": "credit", "label": "Credit", "required": True},
    {"key": "memo", "label": "Memo", "required": False},
    {"key": "description", "label": "Line description", "required": False},
]


def suggested_mapping(headers: list[str]) -> dict[str, str | None]:
    return build_suggested_mapping(headers, FIELD_ALIASES)


def _rows_to_csv(rows: list[dict[str, str]], mapping: dict[str, str | None]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["journal_no", "journal_date", "account_code", "debit", "credit", "memo", "description"])
    for row in rows:
        writer.writerow(
            [
                row.get(mapping.get("journal_no") or "", ""),
                row.get(mapping.get("journal_date") or "", ""),
                row.get(mapping.get("account_code") or "", ""),
                row.get(mapping.get("debit") or "", ""),
                row.get(mapping.get("credit") or "", ""),
                row.get(mapping.get("memo") or "", ""),
                row.get(mapping.get("description") or "", ""),
            ]
        )
    return output.getvalue()


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    effective = mapping or suggested_mapping(headers)
    csv_text = _rows_to_csv(rows, effective)
    preview: list[dict[str, Any]] = []
    try:
        payloads = docs.parse_journal_import_csv(csv_text)
        for payload in payloads:
            preview.append(
                {
                    "row": payload["journal_no"],
                    "action": "create",
                    "journal_no": payload["journal_no"],
                    "journal_date": payload["journal_date"].isoformat(),
                    "line_count": len(payload["lines"]),
                    "memo": payload.get("memo", ""),
                    "errors": [],
                    "warnings": [],
                }
            )
    except Exception as exc:
        preview.append({"row": 1, "action": "error", "errors": [str(exc)], "warnings": []})

    return {
        "entity": ENTITY,
        "system_fields": SYSTEM_FIELDS,
        "suggested_mapping": suggested_mapping(headers),
        "column_mapping": effective,
        "rows": preview_slice(preview),
        "total_rows": len(preview),
        "summary": summarize_preview_rows(preview),
        "parsed_rows": preview,
        "csv_text": csv_text,
    }


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    csv_text = options.get("csv_text") or ""
    if not csv_text:
        raise ValueError("Import payload missing. Re-upload the file.")
    watermark, freeze_balances = apply_import_balance_policy(options)
    result = docs.import_journal_entries_from_csv(csv_text, user)
    frozen_register_rows = finalize_import_balance_policy(watermark=watermark, freeze=freeze_balances)
    return {
        "entity": ENTITY,
        "created": result.get("imported", 0),
        "updated": 0,
        "skipped": 0,
        "errors": 0,
        "entries": preview_slice(result.get("entries") or [], 20),
        "frozen_register_rows": frozen_register_rows,
        "coa_balances_unchanged": freeze_balances,
    }


def template_csv() -> str:
    return """journal_no,journal_date,account_code,debit,credit,memo,description
1,2026-01-01,1000,100.00,0.00,Opening entry,Debit line
1,2026-01-01,3000,0.00,100.00,Opening entry,Credit line
"""
