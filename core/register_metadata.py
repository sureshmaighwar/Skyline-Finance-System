"""QuickBooks register row metadata: import capture and display enrichment."""

from __future__ import annotations

import re
from typing import Any

from core.models import (
    BankRegisterEntry,
    BankTransfer,
    Bill,
    BillCategoryLine,
    BillPayment,
    Expense,
    InvoicePayment,
    JournalEntry,
)

_QB_EXTRA_KEYS = (
    "customer_raw",
    "supplier_raw",
    "project_raw",
    "product_raw",
    "quantity",
    "rate",
    "sales_rep",
    "service_date",
    "tax_code",
    "tax_amount",
    "transfer_account_label",
    "bill_nos",
    "invoice_no",
    "attachment_note",
)


def parse_unit_label_from_import_row(row: dict[str, Any]) -> str:
    """Resolve rental unit label from dedicated column or QB name text."""
    for key in ("unit", "unit_label"):
        raw = str(row.get(key) or "").strip()
        if raw:
            return raw[:255]
    for key in ("entry_name", "name", "customer", "customer_raw", "project", "project_raw", "memo"):
        text = str(row.get(key) or "").strip()
        if not text:
            continue
        match = re.search(r"Unit\s*(\d+)", text, re.IGNORECASE)
        if match:
            return f"Unit{match.group(1)}"
        if text.lower().startswith("cash customer"):
            return text[:255]
    return ""


def build_qb_extra_from_import_row(row: dict[str, Any]) -> dict[str, str]:
    """Build JSON-safe qb_extra dict from parsed import row."""
    extra: dict[str, str] = {}
    unit_label = parse_unit_label_from_import_row(row)
    if unit_label:
        extra["unit_label"] = unit_label

    mapping = {
        "customer_raw": ("customer",),
        "supplier_raw": ("supplier",),
        "project_raw": ("project", "project_raw"),
        "product_raw": ("product_service", "product", "product_raw"),
        "quantity": ("quantity",),
        "rate": ("rate",),
        "sales_rep": ("sales_rep",),
        "service_date": ("service_date",),
        "tax_code": ("tax_code",),
        "tax_amount": ("tax_amount",),
        "transfer_account_label": ("split_account_raw", "split_account", "split"),
        "bill_nos": ("bill_nos", "num", "number"),
        "invoice_no": ("invoice_no", "num", "number"),
        "attachment_note": ("attachment_note",),
    }
    for target, sources in mapping.items():
        for source in sources:
            value = str(row.get(source) or "").strip()
            if value:
                extra[target] = value[:500]
                break
    return extra


def import_ref_number(row: dict[str, Any]) -> str:
    """Extract document/reference number from import row."""
    for key in ("num", "number", "ref_no", "ref_number"):
        value = str(row.get(key) or "").strip()
        if value:
            return value[:50]
    return ""


def register_create_kwargs_from_import_row(row: dict[str, Any]) -> dict[str, Any]:
    """Extra BankRegisterEntry fields to persist at import time."""
    ref_number = import_ref_number(row)
    unit_label = parse_unit_label_from_import_row(row)
    qb_extra = build_qb_extra_from_import_row(row)
    out: dict[str, Any] = {}
    if ref_number:
        out["ref_number"] = ref_number
    if unit_label:
        out["unit_label"] = unit_label
    if qb_extra:
        out["qb_extra"] = qb_extra
    raw_row_fingerprint = str(row.get("raw_row_fingerprint") or "").strip()
    if raw_row_fingerprint:
        out["raw_row_fingerprint"] = raw_row_fingerprint[:64]
    return out


def sync_register_import_metadata(row: dict[str, Any], source_type: str, source_id: int) -> None:
    """Apply GL import metadata onto the register mirror for a linked document."""
    register = BankRegisterEntry.objects.filter(source_type=source_type, source_id=source_id).first()
    if not register:
        return
    meta_kwargs = register_create_kwargs_from_import_row(row)
    update_fields: list[str] = []
    if meta_kwargs.get("ref_number"):
        register.ref_number = meta_kwargs["ref_number"]
        update_fields.append("ref_number")
    if meta_kwargs.get("unit_label"):
        register.unit_label = meta_kwargs["unit_label"]
        update_fields.append("unit_label")
    if meta_kwargs.get("qb_extra"):
        register.qb_extra = merge_qb_extra(getattr(register, "qb_extra", None), meta_kwargs["qb_extra"])
        update_fields.append("qb_extra")
    if meta_kwargs.get("raw_row_fingerprint") and not getattr(register, "raw_row_fingerprint", ""):
        register.raw_row_fingerprint = meta_kwargs["raw_row_fingerprint"]
        update_fields.append("raw_row_fingerprint")
    if update_fields:
        register.save(update_fields=update_fields)


def merge_qb_extra(existing: dict[str, Any] | None, incoming: dict[str, Any]) -> dict[str, Any]:
    """Merge import metadata without dropping prior keys."""
    base = dict(existing or {})
    for key, value in incoming.items():
        if value not in (None, ""):
            base[key] = value
    return base


def _empty_display_fields() -> dict[str, Any]:
    return {
        "ref_no": "",
        "supplier_label": "",
        "customer_label": "",
        "unit_display": "",
        "project_label": "",
        "product_display": "",
        "quantity": "",
        "rate": "",
        "sales_rep": "",
        "service_date": "",
        "tax_code": "",
        "tax_amount": "",
        "transfer_account_label": "",
        "bill_nos": "",
        "invoice_no": "",
        "attachment_count": 0,
        "linked_doc_label": "",
        "linked_doc_path": "",
    }


def _fields_from_qb_extra(qb_extra: dict[str, Any] | None) -> dict[str, Any]:
    extra = qb_extra or {}
    out = _empty_display_fields()
    out["ref_no"] = str(extra.get("bill_nos") or extra.get("invoice_no") or "")
    out["supplier_label"] = str(extra.get("supplier_raw") or "")
    out["customer_label"] = str(extra.get("customer_raw") or "")
    out["unit_display"] = str(extra.get("unit_label") or "")
    out["project_label"] = str(extra.get("project_raw") or "")
    out["product_display"] = str(extra.get("product_raw") or "")
    out["quantity"] = str(extra.get("quantity") or "")
    out["rate"] = str(extra.get("rate") or "")
    out["sales_rep"] = str(extra.get("sales_rep") or "")
    out["service_date"] = str(extra.get("service_date") or "")
    out["tax_code"] = str(extra.get("tax_code") or "")
    out["tax_amount"] = str(extra.get("tax_amount") or "")
    out["transfer_account_label"] = str(extra.get("transfer_account_label") or "")
    out["bill_nos"] = str(extra.get("bill_nos") or "")
    out["invoice_no"] = str(extra.get("invoice_no") or "")
    if extra.get("attachment_note"):
        out["attachment_count"] = 1
    return out


def build_register_enrichment_map(entries: list[BankRegisterEntry]) -> dict[int, dict[str, Any]]:
    """Batch-load linked document display fields for register rows."""
    if not entries:
        return {}

    by_source: dict[tuple[str, int], list[BankRegisterEntry]] = {}
    for entry in entries:
        if not entry.source_id:
            continue
        key = (entry.source_type, int(entry.source_id))
        by_source.setdefault(key, []).append(entry)

    enrichment: dict[int, dict[str, Any]] = {}
    for entry in entries:
        base = _fields_from_qb_extra(getattr(entry, "qb_extra", None) or {})
        ref_number = getattr(entry, "ref_number", "") or ""
        if ref_number:
            base["ref_no"] = ref_number
        if entry.unit_label:
            base["unit_display"] = entry.unit_label
        enrichment[entry.id] = base

    expense_ids = [sid for (st, sid) in by_source if st == BankRegisterEntry.SOURCE_EXPENSE]
    if expense_ids:
        expenses = {
            row.id: row
            for row in Expense.objects.filter(pk__in=expense_ids)
            .select_related("supplier", "payee_room")
            .prefetch_related("lines__chart_account", "lines__project", "lines__project_room", "attachments")
        }
        for expense_id, expense in expenses.items():
            fields = _empty_display_fields()
            fields["ref_no"] = str(expense.ref_no)
            fields["supplier_label"] = expense.supplier.display_name if expense.supplier_id else ""
            if expense.payee_room_id and expense.payee_room:
                fields["customer_label"] = expense.payee_room.room_number or expense.payee_room.room_name or ""
            first_line = expense.lines.order_by("sort_order", "id").first()
            if first_line:
                if first_line.project_id and first_line.project:
                    fields["project_label"] = first_line.project.name
                elif first_line.project_room_id and first_line.project_room:
                    fields["project_label"] = (
                        first_line.project_room.room_number or first_line.project_room.room_name or ""
                    )
            fields["attachment_count"] = expense.attachments.count()
            fields["linked_doc_label"] = f"Expense #{expense.ref_no}"
            fields["linked_doc_path"] = f"/dashboard/accounting-team/expenses/{expense.id}"
            for entry in by_source.get((BankRegisterEntry.SOURCE_EXPENSE, expense_id), []):
                enrichment[entry.id] = {**enrichment.get(entry.id, {}), **{k: v for k, v in fields.items() if v}}

    journal_ids = [sid for (st, sid) in by_source if st == BankRegisterEntry.SOURCE_JOURNAL]
    if journal_ids:
        journals = {
            row.id: row
            for row in JournalEntry.objects.filter(pk__in=journal_ids).prefetch_related(
                "lines__bank_account", "lines__customer", "lines__project"
            )
        }
        for journal_id, journal in journals.items():
            for entry in by_source.get((BankRegisterEntry.SOURCE_JOURNAL, journal_id), []):
                fields = _empty_display_fields()
                fields["ref_no"] = str(journal.journal_no)
                offset = journal.lines.exclude(bank_account_id=entry.bank_account_id).first()
                if offset is None:
                    offset = journal.lines.first()
                if offset:
                    if offset.customer_id and offset.customer:
                        fields["customer_label"] = offset.customer.display_name
                    if offset.project_id and offset.project:
                        fields["project_label"] = offset.project.name
                fields["linked_doc_label"] = f"Journal #{journal.journal_no}"
                fields["linked_doc_path"] = f"/dashboard/accounting-team/journal-entries/{journal.id}"
                enrichment[entry.id] = {**enrichment.get(entry.id, {}), **{k: v for k, v in fields.items() if v}}

    transfer_ids = [sid for (st, sid) in by_source if st == BankRegisterEntry.SOURCE_TRANSFER]
    if transfer_ids:
        from decimal import Decimal

        from core.fx_services import format_register_cross_rate_display, format_fx_rate_display
        from core.register_posting_services import _currency_id_by_code, transfer_register_fx_fields

        currency_by_code = _currency_id_by_code()
        transfers = {
            row.id: row
            for row in BankTransfer.objects.filter(pk__in=transfer_ids).select_related(
                "from_account",
                "from_account__currency",
                "to_account",
                "to_account__currency",
                "currency",
            )
        }
        for transfer_id, transfer in transfers.items():
            for entry in by_source.get((BankRegisterEntry.SOURCE_TRANSFER, transfer_id), []):
                fields = _empty_display_fields()
                fields["ref_no"] = str(transfer.id)
                counterparty = (
                    transfer.to_account
                    if transfer.from_account_id == entry.bank_account_id
                    else transfer.from_account
                )
                if counterparty:
                    fields["transfer_account_label"] = f"{counterparty.code} {counterparty.name}"
                fields["linked_doc_label"] = f"Transfer #{transfer.id}"
                fields["linked_doc_path"] = f"/dashboard/accounting-team/transfers/{transfer.id}"
                account = entry.bank_account
                account_code = account.currency.code if account.currency_id else "EGP"
                ex_rate = Decimal(str(transfer.exchange_rate)) if transfer.exchange_rate else None
                transfer_code = transfer.currency.code if transfer.currency_id else account_code
                fx_cur, fx_rate = transfer_register_fx_fields(
                    leg_account=account,
                    counter_account=counterparty,
                    transfer_currency_code=transfer_code,
                    exchange_rate=ex_rate,
                    currency_by_code=currency_by_code,
                )
                entry_code = account_code
                if fx_cur:
                    from core.models import Currency

                    cur = Currency.objects.filter(pk=fx_cur).only("code").first()
                    if cur:
                        entry_code = cur.code
                if fx_rate and fx_rate > 0:
                    cross = format_register_cross_rate_display(
                        entry_code=entry_code,
                        account_code=account_code,
                        exchange_rate=fx_rate,
                    )
                    if cross:
                        fields["rate"] = cross
                    elif entry_code == account_code:
                        fields["rate"] = f"1 {account_code} = {format_fx_rate_display(fx_rate)} EGP"
                merged = enrichment.get(entry.id, {})
                if fields["transfer_account_label"]:
                    merged["transfer_account_label"] = fields["transfer_account_label"]
                merged.update({k: v for k, v in fields.items() if v and k != "transfer_account_label"})
                enrichment[entry.id] = merged

    payment_ids = [sid for (st, sid) in by_source if st == BankRegisterEntry.SOURCE_BILL_PAYMENT]
    if payment_ids:
        payments = {
            row.id: row
            for row in BillPayment.objects.filter(pk__in=payment_ids).prefetch_related("lines__bill__supplier")
        }
        for payment_id, payment in payments.items():
            fields = _empty_display_fields()
            supplier_lines = list(payment.lines.all())
            if supplier_lines and supplier_lines[0].bill.supplier_id:
                fields["supplier_label"] = supplier_lines[0].bill.supplier.display_name
            bill_nos = [ln.bill.bill_no for ln in supplier_lines if ln.bill.bill_no]
            if bill_nos:
                fields["ref_no"] = bill_nos[0]
                fields["bill_nos"] = ", ".join(bill_nos[:5])
            for line in supplier_lines[:3]:
                cat = (
                    BillCategoryLine.objects.filter(bill_id=line.bill_id, project_id__isnull=False)
                    .select_related("project")
                    .first()
                )
                if cat and cat.project_id and cat.project:
                    fields["project_label"] = cat.project.name
                    break
            fields["linked_doc_label"] = fields["ref_no"] or f"Bill Payment #{payment.id}"
            fields["linked_doc_path"] = "/dashboard/accounting-team/pay-bills"
            for entry in by_source.get((BankRegisterEntry.SOURCE_BILL_PAYMENT, payment_id), []):
                enrichment[entry.id] = {**enrichment.get(entry.id, {}), **{k: v for k, v in fields.items() if v}}

    invoice_payment_ids = [sid for (st, sid) in by_source if st == BankRegisterEntry.SOURCE_INVOICE_PAYMENT]
    if invoice_payment_ids:
        invoice_payments = {
            row.id: row
            for row in InvoicePayment.objects.filter(pk__in=invoice_payment_ids)
            .select_related("customer_room")
            .prefetch_related("lines__invoice__lines__product_service")
        }
        for payment_id, payment in invoice_payments.items():
            fields = _empty_display_fields()
            fields["ref_no"] = payment.reference_no or ""
            if payment.customer_room_id and payment.customer_room:
                fields["customer_label"] = payment.customer_room.room_number or payment.customer_room.room_name or ""
            elif payment.customer_unit_label:
                fields["customer_label"] = payment.customer_unit_label
            invoice_nos = [ln.invoice.invoice_no for ln in payment.lines.all() if ln.invoice.invoice_no]
            if invoice_nos:
                fields["invoice_no"] = ", ".join(invoice_nos[:5])
                if not fields["ref_no"]:
                    fields["ref_no"] = invoice_nos[0]
            first_invoice_line = None
            for ln in payment.lines.all():
                first_invoice_line = ln.invoice.lines.first()
                if first_invoice_line:
                    break
            if first_invoice_line:
                if first_invoice_line.product_service_id and first_invoice_line.product_service:
                    fields["product_display"] = first_invoice_line.product_service.name
                fields["quantity"] = str(first_invoice_line.qty or "")
                fields["rate"] = str(first_invoice_line.rate or "")
            fields["linked_doc_label"] = payment.reference_no or f"Payment #{payment.id}"
            fields["linked_doc_path"] = f"/dashboard/accounting-team/receive-payment/{payment.id}"
            for entry in by_source.get((BankRegisterEntry.SOURCE_INVOICE_PAYMENT, payment_id), []):
                enrichment[entry.id] = {**enrichment.get(entry.id, {}), **{k: v for k, v in fields.items() if v}}

    return enrichment
