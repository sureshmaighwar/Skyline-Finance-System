"""Shared professional PDF builder for financial reports and register exports."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any, Callable

from core.company_profile import get_company_letterhead
from core.pdf_fonts import pdf_cell_paragraph, pdf_title_paragraph, register_pdf_fonts

HEADER_FILL = "F1F5F9"
SECTION_FILL = "F8FAFC"
TOTAL_FILL = "F1F5F9"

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
        "total_balance",
        "current",
        "1_30",
        "31_60",
        "61_90",
        "91_and_over",
    }
)

WIDE_TEXT_COLUMN_IDS = frozenset(
    {
        "memo",
        "description",
        "label",
        "account_name",
        "name",
        "customer_name",
        "vendor_name",
        "supplier_name",
    }
)

DATE_COLUMN_IDS = frozenset({"entry_date", "invoice_date", "due_date", "bill_date", "payment_date", "date"})


def column_alignment(col: dict[str, Any]) -> str:
    col_id = str(col.get("id") or "")
    label = str(col.get("label") or "")
    if col.get("align") == "right" or col_id in MONEY_COLUMN_IDS:
        return "right"
    if col.get("align") == "center":
        return "center"
    if label in {"Debit", "Credit", "Amount", "Balance"}:
        return "right"
    return "left"


def _should_use_landscape(columns: list[dict[str, Any]], *, force: bool = False) -> bool:
    if force:
        return True
    if len(columns) > 6:
        return True
    return any(str(col.get("id") or "") in WIDE_TEXT_COLUMN_IDS for col in columns)


def _compute_column_widths(columns: list[dict[str, Any]], page_width: float) -> list[float]:
    """Assign proportional widths by column type."""
    if not columns:
        return [page_width]

    weights: list[float] = []
    for col in columns:
        col_id = str(col.get("id") or col.get("label") or "")
        label = str(col.get("label") or col_id)
        if col_id in MONEY_COLUMN_IDS or label in {"Debit", "Credit", "Amount", "Balance"}:
            weights.append(1.1)
        elif col_id in DATE_COLUMN_IDS or label in {"Date", "Recorded At"}:
            weights.append(0.9)
        elif col_id in WIDE_TEXT_COLUMN_IDS or label in {"Memo", "Description", "Name", "Category"}:
            weights.append(2.4)
        elif col_id in {"account_code", "code", "reference", "source", "journal_no"}:
            weights.append(1.0)
        else:
            weights.append(1.3)

    total = sum(weights) or 1.0
    return [page_width * (weight / total) for weight in weights]


def _footer_canvas_factory(company: str, *, basis_footer: str = "") -> Callable[..., None]:
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def _draw_footer(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColorRGB(0.39, 0.45, 0.55)
        footer_y = 24
        canvas.drawString(doc.leftMargin, footer_y, company or "Financial Report")
        center_text = basis_footer or f"Generated {generated}"
        canvas.drawCentredString(doc.pagesize[0] / 2, footer_y, center_text)
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, footer_y, f"Page {doc.page}")
        canvas.restoreState()

    return _draw_footer


def _append_header_story(
    story: list[Any],
    *,
    company: str,
    title: str,
    period: str = "",
    extra_lines: list[str] | None = None,
    address_lines: list[str] | None = None,
    basis_label: str = "",
) -> None:
    from reportlab.platypus import Spacer

    if company:
        story.append(pdf_title_paragraph(company, bold=True, font_size=10))
    for line in address_lines or []:
        if line:
            story.append(pdf_title_paragraph(line, font_size=8, text_color="#64748b"))
    story.append(pdf_title_paragraph(title, font_size=14))
    if period:
        story.append(pdf_title_paragraph(period, font_size=8, text_color="#64748b"))
    if basis_label:
        story.append(pdf_title_paragraph(f"{basis_label} basis", font_size=8, text_color="#64748b"))
    for line in extra_lines or []:
        if line:
            story.append(pdf_title_paragraph(line, font_size=8, text_color="#64748b"))
    story.append(Spacer(1, 8))


def _base_table_style_commands(row_types: list[str], source_rows: list[dict[str, Any]] | None = None) -> list[tuple[Any, ...]]:
    from reportlab.lib import colors

    commands: list[tuple[Any, ...]] = [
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

    if not source_rows:
        return commands

    for row_idx, row_type in enumerate(row_types[1:], start=1):
        source_row = source_rows[row_idx - 1] if row_idx - 1 < len(source_rows) else {}
        indent = int(source_row.get("indent_level") or 0)
        if indent:
            commands.append(("LEFTPADDING", (0, row_idx), (0, row_idx), 4 + indent * 12))
        if row_type in ("section_header", "group_header"):
            commands.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor(f"#{SECTION_FILL}")))
        elif row_type in ("section_total", "grand_total"):
            commands.extend(
                [
                    ("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor(f"#{TOTAL_FILL}")),
                    ("LINEABOVE", (0, row_idx), (-1, row_idx), 0.5, colors.HexColor("#cbd5e1")),
                ]
            )
    return commands


def build_tabular_report_pdf_bytes(
    *,
    company: str,
    title: str,
    period: str = "",
    headers: list[str],
    rows: list[list[Any]],
    columns: list[dict[str, Any]] | None = None,
    extra_header_lines: list[str] | None = None,
    totals_lines: list[str] | None = None,
    landscape: bool | None = None,
    address_lines: list[str] | None = None,
    basis_label: str = "",
    basis_footer: str = "",
) -> bytes:
    """Render a tabular financial report PDF with auto layout and footers."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape as landscape_page
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

    register_pdf_fonts()
    col_defs = columns or [{"id": h, "label": h} for h in headers]
    use_landscape = _should_use_landscape(col_defs) if landscape is None else landscape
    pagesize = landscape_page(A4) if use_landscape else A4
    page_width = pagesize[0] - 72
    col_widths = _compute_column_widths(col_defs, page_width)

    header_cells = [
        pdf_cell_paragraph(
            col_defs[idx].get("label", headers[idx]),
            bold=True,
            align=column_alignment(col_defs[idx]),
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
                    align=column_alignment(col_defs[col_idx]) if col_idx < len(col_defs) else "left",
                    font_size=8,
                )
                for col_idx, cell in enumerate(row)
            ]
        )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=36,
        rightMargin=36,
        topMargin=48,
        bottomMargin=42,
    )
    story: list[Any] = []
    _append_header_story(
        story,
        company=company,
        title=title,
        period=period,
        extra_lines=extra_header_lines,
        address_lines=address_lines,
        basis_label=basis_label,
    )

    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle(_base_table_style_commands(["header"] + ["detail"] * len(rows))))
    story.append(table)

    if totals_lines:
        story.append(Spacer(1, 10))
        for line in totals_lines:
            story.append(pdf_title_paragraph(line, bold=True, font_size=9, align="right"))

    doc.build(
        story,
        onFirstPage=_footer_canvas_factory(company, basis_footer=basis_footer),
        onLaterPages=_footer_canvas_factory(company, basis_footer=basis_footer),
    )
    return buffer.getvalue()


def build_hierarchy_report_pdf_bytes(
    *,
    company: str,
    title: str,
    period: str = "",
    columns: list[dict[str, Any]],
    source_rows: list[dict[str, Any]],
    format_cell: Callable[[dict[str, Any], str], Any],
    address_lines: list[str] | None = None,
    basis_label: str = "",
    basis_footer: str = "",
) -> bytes:
    """Render hierarchy report PDF (balance sheet, P&L) with section styling."""
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

    register_pdf_fonts()
    page_width = A4[0] - 72
    money_cols = [idx for idx, col in enumerate(columns) if column_alignment(col) == "right"]
    if money_cols:
        money_width = page_width * 0.28
        label_width = page_width - money_width * len(money_cols)
        col_widths = [label_width if idx not in money_cols else money_width for idx in range(len(columns))]
    else:
        col_widths = [page_width / max(len(columns), 1)] * max(len(columns), 1)

    header_cells = [
        pdf_cell_paragraph(col["label"], bold=True, align=column_alignment(col), font_size=7) for col in columns
    ]
    table_data: list[list[Any]] = [header_cells]
    row_types: list[str] = ["header"]

    for row in source_rows:
        row_type = str(row.get("row_type") or "detail")
        is_bold = row_type in ("section_header", "group_header", "section_total", "grand_total")
        cells = []
        for col in columns:
            raw = format_cell(row, col["id"])
            cells.append(pdf_cell_paragraph(raw, bold=is_bold, align=column_alignment(col), font_size=8))
        table_data.append(cells)
        row_types.append(row_type)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=48,
        bottomMargin=42,
    )
    story: list[Any] = []
    _append_header_story(
        story,
        company=company,
        title=title,
        period=period,
        address_lines=address_lines,
        basis_label=basis_label,
    )

    table = Table(table_data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle(_base_table_style_commands(row_types, source_rows)))
    story.append(table)
    doc.build(
        story,
        onFirstPage=_footer_canvas_factory(company, basis_footer=basis_footer),
        onLaterPages=_footer_canvas_factory(company, basis_footer=basis_footer),
    )
    return buffer.getvalue()


def build_register_pdf_bytes(
    *,
    account_code: str,
    account_name: str,
    period: str,
    starting_balance: str,
    ending_balance: str,
    headers: list[str],
    rows: list[list[Any]],
    company: str = "",
) -> bytes:
    """Landscape register PDF with memo-friendly column widths."""
    columns = [
        {
            "id": h.lower().replace(" ", "_").replace("/", "_"),
            "label": h,
            "align": "right" if h in {"Debit", "Credit", "Amount", "Balance"} else "left",
        }
        for h in headers
    ]
    memo_idx = next((i for i, h in enumerate(headers) if h == "Memo"), None)
    if memo_idx is not None:
        columns[memo_idx]["id"] = "memo"

    extra = [
        f"Account: {account_code} {account_name}",
        f"Starting Balance: {starting_balance}",
        f"Ending Balance: {ending_balance}",
    ]
    return build_tabular_report_pdf_bytes(
        company=company,
        title=f"Account Register — {account_code} {account_name}",
        period=period,
        headers=headers,
        rows=rows,
        columns=columns,
        extra_header_lines=extra,
        landscape=True,
    )
