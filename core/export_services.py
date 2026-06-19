"""Shared tabular export helpers (CSV, XLSX, PDF)."""

from __future__ import annotations

import csv
import io
from typing import Any

from django.http import HttpResponse


def build_csv_text(headers: list[str], rows: list[list[Any]]) -> str:
    """Render headers and rows as CSV text."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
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


def build_tabular_pdf_bytes(*, title: str, headers: list[str], rows: list[list[Any]]) -> bytes:
    """Render a simple A4 PDF table via ReportLab."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    story = [Paragraph(title, styles["Title"]), Spacer(1, 12)]
    table_data: list[list[str]] = [headers]
    for row in rows:
        table_data.append([str(cell) if cell is not None else "" for cell in row])
    table = Table(table_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    return buffer.getvalue()


def csv_response(csv_text: str, *, filename: str) -> HttpResponse:
    response = HttpResponse(csv_text, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def xlsx_response(xlsx_bytes: bytes, *, filename: str) -> HttpResponse:
    response = HttpResponse(
        xlsx_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def pdf_response(pdf_bytes: bytes, *, filename: str) -> HttpResponse:
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
