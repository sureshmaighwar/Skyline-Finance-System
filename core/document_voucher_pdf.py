"""Shared QuickBooks-style voucher PDF builders for accounting documents."""

from __future__ import annotations

import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle

from core.company_profile import get_document_letterhead
from core.pdf_fonts import pdf_cell_paragraph, pdf_title_paragraph, register_pdf_fonts


def _money_label(amount: str, currency_code: str) -> str:
    code = (currency_code or "EGP").upper()
    prefix = "E£" if code == "EGP" else f"{code} "
    return f"{prefix}{amount}"


def _build_voucher_pdf(
    doc_type: str,
    *,
    meta_rows: list[list[Any]],
    line_headers: list[str],
    line_rows: list[list[Any]],
    footer_note: str = "",
) -> bytes:
    register_pdf_fonts()
    head = get_document_letterhead(doc_type)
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
    story.append(pdf_title_paragraph(head.document_title, font_size=12, bold=True, align="center"))
    story.append(Spacer(1, 12))

    meta_table = Table(meta_rows, colWidths=[40 * mm, 130 * mm])
    meta_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(meta_table)
    story.append(Spacer(1, 10))

    table_data: list[list[Any]] = [[pdf_cell_paragraph(label, bold=True) for label in line_headers]]
    table_data.extend(line_rows)
    line_table = Table(table_data, repeatRows=1)
    line_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(line_table)
    if footer_note:
        story.append(Spacer(1, 8))
        story.append(pdf_cell_paragraph(footer_note, font_size=8, align="center"))
    story.append(Spacer(1, 8))
    story.append(pdf_cell_paragraph(head.footer_timestamp(), font_size=8, align="center"))
    doc.build(story)
    return buffer.getvalue()


def generate_bill_pdf(bill_id: int) -> bytes:
    from core.accounting_docs_services import get_bill

    data = get_bill(bill_id)
    currency_code = data.get("currency_code") or "EGP"
    meta_rows = [
        [pdf_cell_paragraph("Supplier", bold=True), pdf_cell_paragraph(data.get("supplier_label") or "—")],
        [pdf_cell_paragraph("Bill No", bold=True), pdf_cell_paragraph(str(data.get("bill_no") or bill_id))],
        [pdf_cell_paragraph("Bill Date", bold=True), pdf_cell_paragraph(data.get("bill_date") or "—")],
        [pdf_cell_paragraph("Due Date", bold=True), pdf_cell_paragraph(data.get("due_date") or "—")],
    ]
    line_rows: list[list[Any]] = []
    for ln in data.get("category_lines") or []:
        account = ln.get("description") or "Category line"
        line_rows.append(
            [
                pdf_cell_paragraph(account),
                pdf_cell_paragraph(ln.get("line_memo") or ""),
                pdf_cell_paragraph(_money_label(ln.get("amount") or "0", currency_code), align="right"),
            ]
        )
    for ln in data.get("item_lines") or []:
        line_rows.append(
            [
                pdf_cell_paragraph(ln.get("description") or "Item"),
                pdf_cell_paragraph(ln.get("line_memo") or ""),
                pdf_cell_paragraph(_money_label(ln.get("amount") or "0", currency_code), align="right"),
            ]
        )
    if not line_rows:
        line_rows.append([pdf_cell_paragraph("—"), pdf_cell_paragraph(""), pdf_cell_paragraph("—", align="right")])
    return _build_voucher_pdf(
        "bill",
        meta_rows=meta_rows,
        line_headers=["Account/Item", "Description", f"Amount ({currency_code})"],
        line_rows=line_rows,
        footer_note=f"Total: {_money_label(data.get('total') or '0', currency_code)}",
    )


def generate_journal_pdf(entry_id: int) -> bytes:
    from core.accounting_docs_services import get_journal_entry

    data = get_journal_entry(entry_id)
    currency_code = data.get("currency_code") or "EGP"
    meta_rows = [
        [pdf_cell_paragraph("Journal No", bold=True), pdf_cell_paragraph(str(data.get("journal_no") or entry_id))],
        [pdf_cell_paragraph("Date", bold=True), pdf_cell_paragraph(data.get("journal_date") or "—")],
        [pdf_cell_paragraph("Memo", bold=True), pdf_cell_paragraph(data.get("memo") or "—")],
    ]
    line_rows = []
    for ln in data.get("lines") or []:
        line_rows.append(
            [
                pdf_cell_paragraph(ln.get("bank_account_label") or "—"),
                pdf_cell_paragraph(ln.get("description") or ""),
                pdf_cell_paragraph(_money_label(ln.get("debit") or "0", currency_code), align="right"),
                pdf_cell_paragraph(_money_label(ln.get("credit") or "0", currency_code), align="right"),
            ]
        )
    return _build_voucher_pdf(
        "journal",
        meta_rows=meta_rows,
        line_headers=["Account", "Description", "Debit", "Credit"],
        line_rows=line_rows or [[pdf_cell_paragraph("—"), pdf_cell_paragraph(""), pdf_cell_paragraph("0", align="right"), pdf_cell_paragraph("0", align="right")]],
    )


def generate_transfer_pdf(transfer_id: int) -> bytes:
    from core.accounting_docs_services import get_transfer

    data = get_transfer(transfer_id)
    currency_code = data.get("currency_code") or "EGP"
    meta_rows = [
        [pdf_cell_paragraph("Date", bold=True), pdf_cell_paragraph(data.get("transfer_date") or "—")],
        [pdf_cell_paragraph("From", bold=True), pdf_cell_paragraph(data.get("from_account_label") or "—")],
        [pdf_cell_paragraph("To", bold=True), pdf_cell_paragraph(data.get("to_account_label") or "—")],
        [pdf_cell_paragraph("Amount", bold=True), pdf_cell_paragraph(_money_label(data.get("amount") or "0", currency_code))],
        [pdf_cell_paragraph("Memo", bold=True), pdf_cell_paragraph(data.get("memo") or "—")],
    ]
    return _build_voucher_pdf(
        "transfer",
        meta_rows=meta_rows,
        line_headers=["Field", "Value"],
        line_rows=[
            [pdf_cell_paragraph("Transfer amount"), pdf_cell_paragraph(_money_label(data.get("amount") or "0", currency_code), align="right")],
        ],
    )


def generate_bill_payment_pdf(payment_id: int) -> bytes:
    from core.accounting_docs_services import get_bill_payment

    data = get_bill_payment(payment_id)
    currency_code = data.get("currency_code") or "EGP"
    meta_rows = [
        [pdf_cell_paragraph("Payment Date", bold=True), pdf_cell_paragraph(data.get("payment_date") or "—")],
        [pdf_cell_paragraph("Payment Account", bold=True), pdf_cell_paragraph(data.get("payment_account_label") or "—")],
        [pdf_cell_paragraph("Memo", bold=True), pdf_cell_paragraph(data.get("memo") or "—")],
    ]
    line_rows = []
    for ln in data.get("lines") or []:
        line_rows.append(
            [
                pdf_cell_paragraph(str(ln.get("bill_no") or ln.get("bill_id") or "—")),
                pdf_cell_paragraph(_money_label(ln.get("payment_amount") or "0", currency_code), align="right"),
                pdf_cell_paragraph(_money_label(ln.get("credit_applied") or "0", currency_code), align="right"),
            ]
        )
    return _build_voucher_pdf(
        "bill_payment",
        meta_rows=meta_rows,
        line_headers=["Bill", "Payment", "Credit Applied"],
        line_rows=line_rows or [[pdf_cell_paragraph("—"), pdf_cell_paragraph("0", align="right"), pdf_cell_paragraph("0", align="right")]],
        footer_note=f"Total: {_money_label(data.get('total_amount') or '0', currency_code)}",
    )


def generate_receive_payment_pdf(payment_id: int) -> bytes:
    from core import invoice_services as invoices

    data = invoices.get_invoice_payment(payment_id)
    currency_code = data.get("currency_code") or "EGP"
    meta_rows = [
        [pdf_cell_paragraph("Customer", bold=True), pdf_cell_paragraph(data.get("customer_label") or "—")],
        [pdf_cell_paragraph("Payment Date", bold=True), pdf_cell_paragraph(data.get("payment_date") or "—")],
        [pdf_cell_paragraph("Deposit Account", bold=True), pdf_cell_paragraph(data.get("deposit_account_label") or "—")],
        [pdf_cell_paragraph("Reference", bold=True), pdf_cell_paragraph(data.get("ref_no") or "—")],
    ]
    line_rows = []
    for ln in data.get("lines") or []:
        line_rows.append(
            [
                pdf_cell_paragraph(str(ln.get("invoice_no") or ln.get("invoice_id") or "—")),
                pdf_cell_paragraph(_money_label(ln.get("payment_amount") or "0", currency_code), align="right"),
            ]
        )
    return _build_voucher_pdf(
        "receive_payment",
        meta_rows=meta_rows,
        line_headers=["Invoice", "Payment"],
        line_rows=line_rows or [[pdf_cell_paragraph("—"), pdf_cell_paragraph("0", align="right")]],
        footer_note=f"Amount received: {_money_label(data.get('amount_received') or '0', currency_code)}",
    )
