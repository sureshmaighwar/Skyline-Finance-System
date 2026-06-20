"""Shared tabular export helpers (CSV, XLSX, PDF)."""

from __future__ import annotations

import csv
import io
from typing import Any

from django.http import HttpResponse

from core.pdf_fonts import pdf_cell_paragraph, pdf_title_paragraph, register_pdf_fonts


def build_csv_text(headers: list[str], rows: list[list[Any]]) -> str:
    """Render headers and rows as CSV text with UTF-8 BOM."""
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def build_xlsx_bytes(headers: list[str], rows: list[list[Any]]) -> bytes:
    """Render headers and rows as an XLSX workbook."""
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise ValueError("XLSX export requires openpyxl on the server.") from exc

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Export"
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def build_tabular_pdf_bytes(
    *,
    title: str = "",
    headers: list[str],
    rows: list[list[Any]],
    meta: dict[str, Any] | None = None,
    period_label: str = "",
    columns: list[dict[str, Any]] | None = None,
) -> bytes:
    """Render a professional A4 PDF table with Unicode font support."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

    register_pdf_fonts()
    meta = meta or {}
    company = meta.get("company_name") or ""
    report_title = title or meta.get("title") or "Financial Report"
    period = period_label or ""

    page_width = A4[0] - 72
    col_defs = columns or [{"id": h, "label": h} for h in headers]
    money_indexes = [idx for idx, col in enumerate(col_defs) if col.get("id") in {
        "balance", "amount", "debit", "credit", "open_balance",
    } or col.get("align") == "right"]
    if money_indexes:
        money_width = page_width * 0.18
        other_count = len(headers) - len(money_indexes)
        other_width = (page_width - money_width * len(money_indexes)) / max(other_count, 1)
        col_widths = [other_width if idx not in money_indexes else money_width for idx in range(len(headers))]
    else:
        col_widths = [page_width / max(len(headers), 1)] * max(len(headers), 1)

    header_cells = [
        pdf_cell_paragraph(
            col_defs[idx].get("label", headers[idx]),
            bold=True,
            align=_align_for_column(col_defs[idx]),
            font_size=7,
        )
        for idx in range(len(headers))
    ]
    table_data: list[list[Any]] = [header_cells]
    for row in rows:
        table_data.append(
            [
                pdf_cell_paragraph(
                    cell,
                    align=_align_for_column(col_defs[col_idx]) if col_idx < len(col_defs) else "left",
                    font_size=8,
                )
                for col_idx, cell in enumerate(row)
            ]
        )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=48, bottomMargin=36)
    story: list[Any] = []
    if company:
        story.append(pdf_title_paragraph(company, bold=True, font_size=10))
    story.append(pdf_title_paragraph(report_title, font_size=14))
    if period:
        story.append(pdf_title_paragraph(period, font_size=8, text_color="#64748b"))
    story.append(Spacer(1, 8))

    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    return buffer.getvalue()


def _align_for_column(col: dict[str, Any]) -> str:
    if col.get("align") == "right":
        return "right"
    if col.get("align") == "center":
        return "center"
    return "left"


def _attachment_disposition(filename: str) -> str:
    """Build Content-Disposition with ASCII fallback and RFC 5987 filename*."""
    from urllib.parse import quote

    safe = filename.replace('"', "")
    encoded = quote(safe)
    return f'attachment; filename="{safe}"; filename*=UTF-8\'\'{encoded}'


def csv_response(csv_text: str, *, filename: str) -> HttpResponse:
    response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = _attachment_disposition(filename)
    return response


def xlsx_response(xlsx_bytes: bytes, *, filename: str) -> HttpResponse:
    response = HttpResponse(
        xlsx_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = _attachment_disposition(filename)
    return response


def pdf_response(pdf_bytes: bytes, *, filename: str) -> HttpResponse:
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = _attachment_disposition(filename)
    return response
