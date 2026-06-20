"""Export financial report results to CSV, XLSX, or PDF."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings
from django.http import HttpResponse

from core.export_services import build_tabular_pdf_bytes, csv_response, pdf_response, xlsx_response
from core.pdf_fonts import pdf_cell_paragraph, pdf_title_paragraph, register_pdf_fonts

MONEY_COLUMN_IDS = frozenset(
    {
        "balance",
        "amount",
        "debit",
        "credit",
        "open_balance",
        "income",
        "costs",
        "profit",
        "starting_balance",
        "register_delta",
    }
)

DATE_COLUMN_IDS = frozenset({"entry_date", "invoice_date", "due_date", "bill_date", "payment_date"})

HEADER_FILL = "F1F5F9"
SECTION_FILL = "F8FAFC"
TOTAL_FILL = "F1F5F9"
MONEY_FORMAT = "#,##0.00"
DATE_FORMAT = "yyyy-mm-dd"


def _company_slug() -> str:
    name = getattr(settings, "FINANCE_COMPANY_NAME", "SkyLine Tours")
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return slug or "company"


def _period_stamp(meta: dict[str, Any]) -> str:
    to_date = meta.get("to_date") or meta.get("resolved_to_date")
    from_date = meta.get("from_date") or meta.get("resolved_from_date")
    if from_date and to_date and str(from_date) != str(to_date):
        return f"{from_date}_to_{to_date}"
    if to_date:
        return str(to_date)
    if from_date:
        return str(from_date)
    from datetime import date

    return date.today().isoformat()


def build_export_filename(report: dict[str, Any], export_format: str) -> str:
    """Build branded export filename: company-report-period.ext"""
    meta = report.get("meta") or {}
    report_id = meta.get("report_id") or "report"
    stamp = _period_stamp(meta)
    ext = export_format.lower().lstrip(".")
    return f"{_company_slug()}-{report_id}-{stamp}.{ext}"


def _period_label(meta: dict[str, Any]) -> str:
    from_date = meta.get("resolved_from_date") or meta.get("from_date")
    to_date = meta.get("resolved_to_date") or meta.get("to_date")
    if from_date and to_date:
        if from_date == to_date:
            return f"As of {to_date}"
        return f"{from_date} — {to_date}"
    if to_date:
        return f"As of {to_date}"
    if from_date:
        return f"From {from_date}"
    return ""


def filter_rows_by_collapsed_keys(
    rows: list[dict[str, Any]],
    collapsed_row_keys: list[str] | None,
) -> list[dict[str, Any]]:
    """Mirror frontend ReportHierarchyTable visibility when sections/groups are collapsed."""
    if not collapsed_row_keys:
        return rows

    collapsed_sections: set[str] = set()
    collapsed_groups: set[str] = set()
    for key in collapsed_row_keys:
        if key.startswith("section:"):
            collapsed_sections.add(key[8:])
        elif key.startswith("group:"):
            collapsed_groups.add(key[6:])

    visible: list[dict[str, Any]] = []
    current_section = ""
    current_group = ""
    for row in rows:
        row_type = row.get("row_type")
        if row_type == "section_header":
            current_section = str(row.get("section") or "")
            current_group = ""
            visible.append(row)
            continue
        if row_type == "group_header":
            row_key = str(row.get("row_key") or "")
            current_group = row_key[6:] if row_key.startswith("group:") else ""
            if current_section not in collapsed_sections:
                visible.append(row)
            continue
        if row_type in ("section_total", "grand_total"):
            visible.append(row)
            continue
        if current_section in collapsed_sections:
            continue
        if row_type == "detail" and current_group and current_group in collapsed_groups:
            continue
        visible.append(row)
    return visible


def prepare_report_for_export(
    report: dict[str, Any],
    *,
    collapsed_row_keys: list[str] | None = None,
) -> dict[str, Any]:
    """Return a copy of the report with optional collapsed-row filtering applied."""
    if not collapsed_row_keys:
        return report
    prepared = dict(report)
    prepared["rows"] = filter_rows_by_collapsed_keys(report.get("rows") or [], collapsed_row_keys)
    return prepared


def _format_cell(row: dict[str, Any], col_id: str, *, hierarchy: bool = False) -> Any:
    if col_id == "label":
        indent = int(row.get("indent_level") or 0)
        prefix = "  " * indent
        return f"{prefix}{row.get('label', '')}"

    if hierarchy and col_id in MONEY_COLUMN_IDS:
        row_type = row.get("row_type")
        if row_type in ("section_header", "group_header"):
            return ""
        raw = row.get(col_id)
        if raw is None or raw == "":
            if row_type not in ("detail", "section_total", "grand_total"):
                return ""
    return row.get(col_id, "")


def _is_hierarchy_report(report: dict[str, Any]) -> bool:
    meta = report.get("meta") or {}
    if meta.get("render_mode") == "hierarchy":
        return True
    rows = report.get("rows") or []
    return any(row.get("row_type") in ("section_header", "group_header", "section_total", "grand_total") for row in rows)


def _column_alignment(col: dict[str, Any]) -> str:
    if col.get("align") == "right" or col.get("id") in MONEY_COLUMN_IDS:
        return "right"
    if col.get("align") == "center":
        return "center"
    return "left"


def _parse_decimal(value: object) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    text = str(value).strip().replace(",", "")
    if not text or text == "—":
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _tabular_rows(report: dict[str, Any]) -> tuple[list[str], list[list[Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract headers, row values, column defs, and source rows."""
    hierarchy = _is_hierarchy_report(report)
    columns = report.get("columns") or []
    headers = [col["label"] for col in columns]
    col_ids = [col["id"] for col in columns]
    source_rows = report.get("rows") or []
    data_rows: list[list[Any]] = []
    for row in source_rows:
        data_rows.append([_format_cell(row, col_id, hierarchy=hierarchy) for col_id in col_ids])
    return headers, data_rows, columns, source_rows


def _header_rows(report: dict[str, Any]) -> list[list[str]]:
    meta = report.get("meta") or {}
    company = meta.get("company_name") or ""
    title = meta.get("title") or "Report"
    period = _period_label(meta)
    rows: list[list[str]] = [[company], [title]]
    if period:
        rows.append([period])
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows.append([f"Generated {generated}"])
    rows.append([])
    return rows


def build_report_csv_text(report: dict[str, Any]) -> str:
    header_rows = _header_rows(report)
    headers, rows, _, _ = _tabular_rows(report)
    return _build_csv_with_preface(header_rows, headers, rows)


def _build_csv_with_preface(
    header_rows: list[list[str]],
    headers: list[str],
    rows: list[list[Any]],
) -> str:
    import csv

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, lineterminator="\r\n")
    for line in header_rows:
        writer.writerow(line)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def _sheet_title(meta: dict[str, Any]) -> str:
    title = (meta.get("title") or "Report").strip()
    safe = re.sub(r"[\[\]\:\*\?\/\\]", "", title)[:31]
    return safe or "Report"


def build_report_xlsx_bytes(report: dict[str, Any]) -> bytes:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise ValueError("XLSX export requires openpyxl on the server.") from exc

    meta = report.get("meta") or {}
    headers, data_rows, columns, source_rows = _tabular_rows(report)
    hierarchy = _is_hierarchy_report(report)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = _sheet_title(meta)

    header_block = _header_rows(report)
    for line in header_block:
        sheet.append(line if line else [""])

    header_row_idx = sheet.max_row + 1
    sheet.append(headers)

    header_font = Font(bold=True, color="64748B")
    header_fill = PatternFill("solid", fgColor=HEADER_FILL)
    for col_idx in range(1, len(headers) + 1):
        cell = sheet.cell(row=header_row_idx, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        align = _column_alignment(columns[col_idx - 1])
        cell.alignment = Alignment(horizontal=align if align != "left" else "left", vertical="center")

    for row_idx, row_values in enumerate(data_rows):
        source_row = source_rows[row_idx] if row_idx < len(source_rows) else {}
        row_type = str(source_row.get("row_type") or "detail")
        is_bold = row_type in ("section_header", "group_header", "section_total", "grand_total")
        row_fill = None
        if row_type in ("section_header", "group_header"):
            row_fill = PatternFill("solid", fgColor=SECTION_FILL)
        elif row_type in ("section_total", "grand_total"):
            row_fill = PatternFill("solid", fgColor=TOTAL_FILL)

        excel_row_idx = sheet.max_row + 1
        for col_idx, (col_def, raw_value) in enumerate(zip(columns, row_values, strict=False), start=1):
            col_id = col_def.get("id", "")
            cell = sheet.cell(row=excel_row_idx, column=col_idx)
            align = _column_alignment(col_def)

            if col_id in MONEY_COLUMN_IDS:
                decimal_value = _parse_decimal(raw_value)
                if decimal_value is not None:
                    cell.value = float(decimal_value)
                    cell.number_format = MONEY_FORMAT
                else:
                    cell.value = raw_value if raw_value not in (None, "") else None
            elif col_id in DATE_COLUMN_IDS and raw_value:
                cell.value = str(raw_value)
                cell.number_format = DATE_FORMAT
            else:
                cell.value = raw_value if raw_value not in (None, "") else None

            cell.alignment = Alignment(horizontal=align if align != "left" else "left", vertical="center")
            if is_bold:
                cell.font = Font(bold=True)
            if row_fill is not None:
                cell.fill = row_fill

    for col_idx, col_def in enumerate(columns, start=1):
        letter = get_column_letter(col_idx)
        max_len = len(str(col_def.get("label", "")))
        for row in sheet.iter_rows(min_row=header_row_idx, min_col=col_idx, max_col=col_idx):
            value = row[0].value
            if value is not None:
                max_len = max(max_len, len(str(value)))
        sheet.column_dimensions[letter].width = min(max(max_len + 2, 10), 48)

    sheet.freeze_panes = sheet.cell(row=header_row_idx + 1, column=1)

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def build_hierarchy_report_pdf_bytes(report: dict[str, Any]) -> bytes:
    """QuickBooks-style hierarchy PDF matching the on-screen preview layout."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

    register_pdf_fonts()
    meta = report.get("meta") or {}
    columns = report.get("columns") or []
    source_rows = report.get("rows") or []

    company = meta.get("company_name") or ""
    title = meta.get("title") or "Report"
    period = _period_label(meta)

    page_width = A4[0] - 72
    money_cols = [idx for idx, col in enumerate(columns) if _column_alignment(col) == "right"]
    if money_cols:
        money_width = page_width * 0.28
        label_width = page_width - money_width * len(money_cols)
        col_widths = [label_width if idx not in money_cols else money_width for idx in range(len(columns))]
    else:
        col_widths = [page_width / max(len(columns), 1)] * max(len(columns), 1)

    header_cells = [
        pdf_cell_paragraph(col["label"], bold=True, align=_column_alignment(col), font_size=7)
        for col in columns
    ]
    table_data: list[list[Any]] = [header_cells]
    row_types: list[str] = ["header"]

    for row in source_rows:
        row_type = str(row.get("row_type") or "detail")
        is_bold = row_type in ("section_header", "group_header", "section_total", "grand_total")
        cells = []
        for col in columns:
            col_id = col["id"]
            raw = _format_cell(row, col_id, hierarchy=True)
            align = _column_alignment(col)
            cells.append(pdf_cell_paragraph(raw, bold=is_bold, align=align, font_size=8))
        table_data.append(cells)
        row_types.append(row_type)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=48,
        bottomMargin=36,
    )
    story: list[Any] = []
    if company:
        story.append(pdf_title_paragraph(company, bold=True, font_size=10))
    story.append(pdf_title_paragraph(title, font_size=14))
    if period:
        story.append(pdf_title_paragraph(period, font_size=8, text_color="#64748b"))
    story.append(Spacer(1, 8))

    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    style_commands: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(f"#{HEADER_FILL}")),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 1), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 3),
    ]

    for row_idx, row_type in enumerate(row_types[1:], start=1):
        source_row = source_rows[row_idx - 1]
        indent = int(source_row.get("indent_level") or 0)
        if indent:
            style_commands.append(("LEFTPADDING", (0, row_idx), (0, row_idx), 4 + indent * 12))

        if row_type in ("section_header", "group_header"):
            style_commands.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor(f"#{SECTION_FILL}")))
        elif row_type in ("section_total", "grand_total"):
            style_commands.extend(
                [
                    ("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor(f"#{TOTAL_FILL}")),
                    ("LINEABOVE", (0, row_idx), (-1, row_idx), 0.5, colors.HexColor("#cbd5e1")),
                ]
            )

    table.setStyle(TableStyle(style_commands))
    story.append(table)
    doc.build(story)
    return buffer.getvalue()


def build_report_pdf_bytes(report: dict[str, Any]) -> bytes:
    if _is_hierarchy_report(report):
        return build_hierarchy_report_pdf_bytes(report)

    headers, rows, columns, _ = _tabular_rows(report)
    meta = report.get("meta") or {}
    return build_tabular_pdf_bytes(
        meta=meta,
        period_label=_period_label(meta),
        headers=headers,
        rows=rows,
        columns=columns,
    )


def export_report_response(
    report: dict[str, Any],
    export_format: str,
    *,
    collapsed_row_keys: list[str] | None = None,
) -> HttpResponse:
    """Return an HttpResponse attachment for csv, xlsx, or pdf."""
    prepared = prepare_report_for_export(report, collapsed_row_keys=collapsed_row_keys)
    fmt = (export_format or "csv").lower()
    filename = build_export_filename(prepared, fmt)

    if fmt == "xlsx":
        return xlsx_response(build_report_xlsx_bytes(prepared), filename=filename)
    if fmt == "pdf":
        return pdf_response(build_report_pdf_bytes(prepared), filename=filename)
    return csv_response(build_report_csv_text(prepared), filename=filename)
