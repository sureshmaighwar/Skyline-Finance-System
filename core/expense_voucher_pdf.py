"""QuickBooks-style expense voucher PDF."""

from __future__ import annotations

import io
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

from core.company_profile import get_company_letterhead
from core.expense_services import get_expense_detail
from core.pdf_fonts import pdf_cell_paragraph, pdf_title_paragraph, register_pdf_fonts


def _money_label(amount: str, currency_code: str) -> str:
    code = (currency_code or "EGP").upper()
    prefix = "E£" if code == "EGP" else f"{code} "
    return f"{prefix}{amount}"


def generate_expense_pdf(expense_id: int, *, account_balance: str | None = None) -> bytes:
    """Build a single expense voucher PDF matching QuickBooks layout."""
    register_pdf_fonts()
    data = get_expense_detail(expense_id)
    head = get_company_letterhead()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    story: list[Any] = []

    story.append(pdf_title_paragraph(head.name, font_size=14, bold=True, align="center"))
    for line in head.address_lines():
        story.append(pdf_cell_paragraph(line, font_size=9, align="center"))
    story.append(Spacer(1, 8))
    story.append(pdf_title_paragraph("Expense Voucher", font_size=12, bold=True, align="center"))
    story.append(Spacer(1, 12))

    payee = data.get("supplier_label") or data.get("payee_label") or "—"
    payment_account = data.get("payment_account_label") or "—"
    balance_note = f"Balance {account_balance}" if account_balance else ""
    meta_rows = [
        [pdf_cell_paragraph("Payment To", bold=True), pdf_cell_paragraph(payee)],
        [pdf_cell_paragraph("Date", bold=True), pdf_cell_paragraph(data.get("payment_date") or "—")],
        [pdf_cell_paragraph("Reference No", bold=True), pdf_cell_paragraph(data.get("ref_no") or "—")],
        [
            pdf_cell_paragraph("Payment account", bold=True),
            pdf_cell_paragraph(f"{payment_account} {balance_note}".strip()),
        ],
    ]
    meta_table = Table(meta_rows, colWidths=[35 * mm, 135 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 10))

    currency_code = data.get("currency_code") or "EGP"
    table_data: list[list[Any]] = [
        [
            pdf_cell_paragraph("Account/Item", bold=True),
            pdf_cell_paragraph("Description", bold=True),
            pdf_cell_paragraph(f"Amount ({currency_code})", bold=True, align="right"),
        ]
    ]
    for line in data.get("lines") or []:
        account_label = line.get("chart_account_label") or line.get("category_label") or "—"
        description = line.get("description") or line.get("line_memo") or ""
        amount = line.get("amount") or "0.00"
        table_data.append(
            [
                pdf_cell_paragraph(account_label),
                pdf_cell_paragraph(description),
                pdf_cell_paragraph(amount, align="right"),
            ]
        )
    if len(table_data) == 1:
        table_data.append(
            [
                pdf_cell_paragraph("—"),
                pdf_cell_paragraph(data.get("memo") or "—"),
                pdf_cell_paragraph(data.get("total") or "0.00", align="right"),
            ]
        )

    lines_table = Table(table_data, colWidths=[55 * mm, 75 * mm, 40 * mm])
    lines_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(lines_table)
    story.append(Spacer(1, 10))

    if data.get("memo"):
        story.append(pdf_cell_paragraph(f"Memo: {data['memo']}", font_size=9))
        story.append(Spacer(1, 8))

    total = data.get("total") or "0.00"
    total_table = Table(
        [
            [
                pdf_cell_paragraph(""),
                pdf_cell_paragraph("TOTAL", bold=True, align="right"),
                pdf_cell_paragraph(_money_label(total, currency_code), bold=True, align="right"),
            ],
            [
                pdf_cell_paragraph(""),
                pdf_cell_paragraph("TOTAL DUE", bold=True, align="right"),
                pdf_cell_paragraph(_money_label(total, currency_code), bold=True, align="right"),
            ],
        ],
        colWidths=[90 * mm, 35 * mm, 45 * mm],
    )
    total_table.setStyle(TableStyle([("LINEABOVE", (1, 0), (-1, 0), 1, colors.black)]))
    story.append(total_table)
    story.append(Spacer(1, 24))
    story.append(pdf_cell_paragraph("Signature: --------------------------", font_size=10))
    story.append(Spacer(1, 8))
    story.append(pdf_cell_paragraph(head.footer_timestamp(), font_size=8, align="center"))

    doc.build(story)
    return buffer.getvalue()
