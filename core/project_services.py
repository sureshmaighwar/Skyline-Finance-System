"""QuickBooks-style project (CustomerProject) services."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q, Sum

from core.models import (
    Bill,
    BillCategoryLine,
    BillItemLine,
    BankRegisterEntry,
    Customer,
    CustomerProject,
    ExpenseLine,
    Invoice,
    InvoiceLine,
    InvoicePayment,
    InvoicePaymentLine,
    JournalEntry,
    JournalEntryLine,
)


def _quantize(value: Decimal | str | int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def resolve_project_ref_token(project: CustomerProject) -> str:
    """Stable ref for register qb_extra — uses external_ref or extracts from name (e.g. Unit 108 → 108)."""
    import re

    ref = (project.external_ref or "").strip()
    if ref:
        return ref
    name = (project.name or "").strip()
    unit_match = re.search(r"\bunit\s+(\d+)\b", name, re.I)
    if unit_match:
        return unit_match.group(1)
    fill_match = re.search(r"(?:fill|فايل)\s*#?\s*(\w+)", name, re.I)
    if fill_match:
        return fill_match.group(1).rstrip("#")
    if name.isdigit():
        return name
    return str(project.id)


def classify_project_kind(project: CustomerProject) -> str:
    """Classify a project as ``unit`` or ``file`` from its name/external_ref.

    There is no DB flag for this; the distinction is name-based. A project is a
    ``unit`` when its name or ref contains the word ``unit``; a ``file`` when it
    contains ``file``/``فايل`` (including ``*FILE``/``#FILE`` suffixes). Anything
    that matches neither defaults to ``file``.
    """
    import re

    haystack = f"{(project.name or '').strip()} {(project.external_ref or '').strip()}"
    if re.search(r"\bunit\b", haystack, re.I):
        return "unit"
    if re.search(r"file|فايل", haystack, re.I):
        return "file"
    return "file"


def _project_search_filter(term: str) -> Q:
    """Search projects, keeping unit/ref number lookups exact.

    A bare unit number is treated the same as ``unit <number>`` so searching for
    ``2`` finds Unit 2 / external ref 2 without also matching Unit 102.
    """
    import re

    raw = (term or "").strip()
    if not raw:
        return Q()

    unit_match = re.fullmatch(r"(?:unit|unit#|unit##)\s*#?\s*(\d+[a-zA-Z]?)", raw, re.I)
    bare_ref_match = re.fullmatch(r"\d+[a-zA-Z]?", raw)
    if unit_match or bare_ref_match:
        token = (unit_match.group(1) if unit_match else raw).strip()
        escaped = re.escape(token)
        unit_regex = rf"(^|[^0-9A-Za-z])unit\s*#*\s*{escaped}([^0-9A-Za-z]|$)"
        file_regex = rf"(^|[^0-9A-Za-z]){escaped}([^0-9A-Za-z]|$)"
        ref_regex = rf"^{escaped}$"
        return (
            Q(name__iregex=unit_regex)
            | Q(name__iregex=file_regex)
            | Q(external_ref__iregex=ref_regex)
            | Q(name__iexact=token)
        )

    return (
        Q(name__icontains=raw)
        | Q(external_ref__icontains=raw)
        | Q(customer__name__icontains=raw)
        | Q(customer__display_name__icontains=raw)
    )


def _reported_project_summary(row: CustomerProject) -> dict[str, Any] | None:
    """QuickBooks snapshot from Projects xlsx import (when any reported field is set)."""
    if row.reported_income is None and row.reported_costs is None and row.reported_profit is None:
        return None
    income = _quantize(row.reported_income or Decimal("0"))
    costs = _quantize(row.reported_costs or Decimal("0"))
    profit = _quantize(row.reported_profit if row.reported_profit is not None else income - costs)
    margin = Decimal("0")
    if income > 0:
        margin = _quantize((profit / income) * Decimal("100"))
    return {
        "income": str(income),
        "costs": str(costs),
        "profit": str(profit),
        "profit_margin_pct": str(margin),
        "summary_source": "quickbooks_import",
    }


def serialize_project(row: CustomerProject, *, include_summary: bool = False) -> dict[str, Any]:
    customer = row.customer
    data: dict[str, Any] = {
        "id": row.id,
        "name": row.name,
        "customer_id": row.customer_id,
        "customer_name": (customer.display_name or customer.name) if customer else "",
        "customer_currency_code": customer.currency.code if customer and customer.currency_id else None,
        "status": row.status,
        "start_date": row.start_date.isoformat() if row.start_date else None,
        "end_date": row.end_date.isoformat() if row.end_date else None,
        "notes": row.notes or "",
        "external_ref": row.external_ref or "",
        "budget_amount": str(row.budget_amount) if row.budget_amount is not None else None,
        "reported_income": str(row.reported_income) if row.reported_income is not None else None,
        "reported_costs": str(row.reported_costs) if row.reported_costs is not None else None,
        "reported_profit": str(row.reported_profit) if row.reported_profit is not None else None,
        "is_active": row.is_active,
        "room_id": row.room_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if include_summary:
        live = project_summary(row.id)
        reported = _reported_project_summary(row)
        data["live_income"] = live["income"]
        data["live_costs"] = live["costs"]
        data["live_profit"] = live["profit"]
        data["live_profit_margin_pct"] = live["profit_margin_pct"]
        data["computed_income"] = live["income"]
        data["computed_cost"] = live["costs"]
        data["computed_profit"] = live["profit"]
        data["income"] = live["income"]
        data["costs"] = live["costs"]
        data["profit"] = live["profit"]
        data["profit_margin_pct"] = live["profit_margin_pct"]
        if reported:
            data["reference_income"] = reported["income"]
            data["reference_costs"] = reported["costs"]
            data["reference_profit"] = reported["profit"]
            live_is_blank = (
                _quantize(Decimal(str(live["income"]))) == Decimal("0.00")
                and _quantize(Decimal(str(live["costs"]))) == Decimal("0.00")
                and _quantize(Decimal(str(live["profit"]))) == Decimal("0.00")
            )
            if live_is_blank:
                data["income"] = reported["income"]
                data["costs"] = reported["costs"]
                data["profit"] = reported["profit"]
                data["profit_margin_pct"] = reported["profit_margin_pct"]
                data["computed_income"] = reported["income"]
                data["computed_cost"] = reported["costs"]
                data["computed_profit"] = reported["profit"]
            data["summary_source"] = "quickbooks_import" if live_is_blank else "transactions"
        else:
            data["summary_source"] = "transactions"
            data["reference_income"] = None
            data["reference_costs"] = None
            data["reference_profit"] = None
    return data


def _project_invoice_label_filters(project: CustomerProject) -> Q:
    """Q filter for invoices/payments whose customer_unit_label matches this project."""
    import re

    ref_token = resolve_project_ref_token(project)
    name = (project.name or "").strip()
    external_ref = (project.external_ref or "").strip()
    label_filters = Q()
    if name:
        label_filters |= Q(customer_unit_label__iexact=name)
    if ref_token:
        escaped = re.escape(ref_token)
        label_filters |= Q(customer_unit_label__iregex=rf"^{escaped}$")
        if ref_token.isdigit():
            label_filters |= Q(customer_unit_label__iregex=rf"(^|[^0-9A-Za-z])unit\s*#*\s*{escaped}([^0-9A-Za-z]|$)")
    if external_ref and external_ref not in {name, ref_token}:
        label_filters |= Q(customer_unit_label__iexact=external_ref)
    return label_filters


def _invoice_income_for_project(project: CustomerProject) -> Decimal:
    """Sum invoice line amounts whose customer unit label matches this project."""
    label_filters = _project_invoice_label_filters(project)
    if not label_filters:
        return Decimal("0.00")
    invoice_ids = Invoice.objects.filter(label_filters).values_list("id", flat=True)
    totals = InvoiceLine.objects.filter(invoice_id__in=invoice_ids).aggregate(total=Sum("amount"))
    return _quantize(totals["total"] or Decimal("0"))


def _matched_project_invoice_ids(project: CustomerProject) -> list[int]:
    """Invoice PKs whose customer_unit_label matches this project."""
    label_filters = _project_invoice_label_filters(project)
    if not label_filters:
        return []
    return list(Invoice.objects.filter(label_filters).values_list("id", flat=True))


def project_summary(project_id: int) -> dict[str, Any]:
    """Roll up income (credits + invoices) vs costs (debits + AP docs) linked to project."""
    project = CustomerProject.objects.filter(pk=project_id).first()
    lines = JournalEntryLine.objects.filter(
        project_id=project_id,
        journal_entry__voided_at__isnull=True,
    )
    totals = lines.aggregate(total_debit=Sum("debit"), total_credit=Sum("credit"))
    costs = _quantize(totals["total_debit"] or Decimal("0"))
    income = _quantize(totals["total_credit"] or Decimal("0"))
    if project:
        income = _quantize(income + _invoice_income_for_project(project))
    profit = _quantize(income - costs)
    margin = Decimal("0")
    if income > 0:
        margin = _quantize((profit / income) * Decimal("100"))
    bill_costs = BillCategoryLine.objects.filter(project_id=project_id).aggregate(total=Sum("amount"))
    bill_items = BillItemLine.objects.filter(project_id=project_id).aggregate(total=Sum("amount"))
    expense_costs = ExpenseLine.objects.filter(project_id=project_id).aggregate(total=Sum("amount"))
    ap_costs = _quantize(
        Decimal(str(bill_costs["total"] or "0"))
        + Decimal(str(bill_items["total"] or "0"))
        + Decimal(str(expense_costs["total"] or "0"))
    )
    total_costs = _quantize(costs + ap_costs)
    total_profit = _quantize(income - total_costs)
    total_margin = Decimal("0")
    if income > 0:
        total_margin = _quantize((total_profit / income) * Decimal("100"))
    return {
        "income": str(income),
        "costs": str(total_costs),
        "profit": str(total_profit),
        "profit_margin_pct": str(total_margin),
        "journal_costs": str(costs),
        "bill_costs": str(ap_costs),
        "expense_costs": str(_quantize(expense_costs["total"] or Decimal("0"))),
    }


def list_projects(
    *,
    search: str = "",
    status: str = "",
    customer_id: int | None = None,
    is_active: str | None = None,
    ordering: str = "name",
    page: int = 1,
    limit: int = 50,
) -> dict[str, Any]:
    qs = CustomerProject.objects.select_related("customer", "customer__currency").order_by("name")
    if search.strip():
        qs = qs.filter(_project_search_filter(search))
    if status:
        qs = qs.filter(status=status)
    if customer_id:
        qs = qs.filter(customer_id=customer_id)
    if is_active in ("true", "false"):
        qs = qs.filter(is_active=(is_active == "true"))
    allowed = {"name", "-name", "start_date", "-start_date", "status", "-status"}
    if ordering in allowed:
        qs = qs.order_by(ordering, "id")
    total = qs.count()
    start = (page - 1) * limit
    rows = [serialize_project(row, include_summary=True) for row in qs[start : start + limit]]
    return {
        "count": total,
        "page": page,
        "limit": limit,
        "total_pages": max((total + limit - 1) // limit, 1),
        "results": rows,
    }


def list_projects_dropdown(*, q: str = "", limit: int = 300) -> list[dict[str, Any]]:
    """Lightweight project list for customer dropdowns (no expensive live summary)."""
    qs = (
        CustomerProject.objects.filter(is_active=True)
        .select_related("customer")
        .order_by("name")
    )
    term = (q or "").strip()
    if term:
        qs = qs.filter(_project_search_filter(term))
    rows: list[dict[str, Any]] = []
    for row in qs[:limit]:
        customer = row.customer
        rows.append(
            {
                "id": row.id,
                "name": row.name,
                "customer_name": (customer.display_name or customer.name) if customer else "",
                "ref_token": resolve_project_ref_token(row),
                "is_unit": classify_project_kind(row) == "unit",
            }
        )
    return rows


def get_project(project_id: int) -> dict[str, Any]:
    row = CustomerProject.objects.select_related("customer", "customer__currency").get(pk=project_id)
    return serialize_project(row, include_summary=True)


@transaction.atomic
def create_project(payload: dict[str, Any]) -> dict[str, Any]:
    customer = Customer.objects.filter(pk=payload["customer_id"], is_active=True).first()
    if not customer:
        raise ValueError("Valid active customer is required.")
    row = CustomerProject.objects.create(
        customer=customer,
        name=payload["name"][:255],
        status=payload.get("status") or CustomerProject.STATUS_IN_PROGRESS,
        start_date=payload.get("start_date"),
        end_date=payload.get("end_date"),
        notes=(payload.get("notes") or "")[:5000],
        external_ref=(payload.get("external_ref") or "")[:100],
        budget_amount=payload.get("budget_amount"),
        room_id=payload.get("room_id") or None,
        is_active=payload.get("is_active", True),
    )
    return serialize_project(row, include_summary=True)


@transaction.atomic
def update_project(project_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    row = CustomerProject.objects.select_related("customer").get(pk=project_id)
    if "customer_id" in payload and payload["customer_id"]:
        if not Customer.objects.filter(pk=payload["customer_id"], is_active=True).exists():
            raise ValueError("Valid active customer is required.")
        row.customer_id = payload["customer_id"]
    for field in ("name", "status", "start_date", "end_date", "notes", "external_ref", "budget_amount", "room_id", "is_active"):
        if field in payload:
            setattr(row, field, payload[field])
    row.save()
    return serialize_project(row, include_summary=True)


@transaction.atomic
def delete_project(project_id: int) -> None:
    row = CustomerProject.objects.get(pk=project_id)
    in_use = (
        JournalEntryLine.objects.filter(project_id=project_id).exists()
        or BillCategoryLine.objects.filter(project_id=project_id).exists()
        or BillItemLine.objects.filter(project_id=project_id).exists()
        or ExpenseLine.objects.filter(project_id=project_id).exists()
    )
    if in_use:
        row.is_active = False
        row.save(update_fields=["is_active"])
        return
    row.delete()


def _normalize_project_tx_type_bucket(type_label: str) -> str:
    """Collapse payment/invoice aliases for cross-source dedup."""
    normalized = (type_label or "").strip().lower().replace("_", " ")
    if normalized in {"payment", "receive payment", "invoice payment", "invoice_payment"}:
        return "payment"
    if normalized in {"invoice", "sales receipt"}:
        return "invoice"
    return normalized


def _project_transaction_dedup_key(row: dict[str, Any]) -> tuple[str, str, str]:
    """Cross-source dedup aligned with GL economic-event keys where applicable."""
    if str(row.get("source") or "").lower() == "gl":
        from core.project_gl_index_services import gl_economic_event_key

        return gl_economic_event_key(
            {
                "entry_date": row.get("date"),
                "date": row.get("date"),
                "num": row.get("number"),
                "number": row.get("number"),
                "transaction_type": row.get("type"),
                "type": row.get("type"),
                "amount": row.get("amount"),
            }
        )
    num = str(row.get("number") or "").strip()
    type_bucket = _normalize_project_tx_type_bucket(str(row.get("type") or ""))
    return (
        str(row.get("date") or "")[:10],
        num if num else type_bucket,
        str(row.get("amount") or "").strip(),
    )


def _posting_flag(status: str) -> str:
    """Map a row status to QuickBooks-style Posting (Yes/No)."""
    normalized = (status or "").strip().lower()
    if normalized in {"draft", "unposted", "void", "voided", "cancelled", "canceled"}:
        return "No"
    return "Yes"


def _account_full_name(account: Any) -> str:
    """Render ``<code> <name>`` for an account, or blank when missing."""
    if not account:
        return ""
    code = (getattr(account, "code", "") or "").strip()
    name = (getattr(account, "name", "") or "").strip()
    return f"{code} {name}".strip()


def _collect_document_line_transactions(project_id: int) -> list[dict[str, Any]]:
    """Source A — expense/bill/journal lines with explicit project_id."""
    rows: list[dict[str, Any]] = []
    project_filter = {"project_id": project_id}

    for ln in JournalEntryLine.objects.filter(
        **project_filter,
        journal_entry__voided_at__isnull=True,
    ).select_related("journal_entry", "journal_entry__currency", "bank_account"):
        je = ln.journal_entry
        amount = ln.debit if ln.debit > 0 else ln.credit
        rows.append(
            {
                "id": f"je-{ln.id}",
                "date": je.journal_date.isoformat(),
                "type": "Journal Entry",
                "number": str(je.journal_no),
                "name": ln.description or je.memo or "",
                "memo": je.memo or "",
                "amount": str(_quantize(amount)),
                "currency_code": je.currency.code if je.currency_id else "EGP",
                "status": "Posted" if je.is_posted else "Draft",
                "posting": _posting_flag("Posted" if je.is_posted else "Draft"),
                "account_full_name": _account_full_name(ln.bank_account),
                "source": "journal",
                "source_id": je.id,
            }
        )

    for ln in ExpenseLine.objects.filter(**project_filter).select_related(
        "expense", "expense__currency", "expense__supplier", "chart_account"
    ):
        expense = ln.expense
        rows.append(
            {
                "id": f"exp-{ln.id}",
                "date": expense.payment_date.isoformat(),
                "type": "Expense",
                "number": expense.ref_no or "",
                "name": (
                    expense.supplier.display_name
                    if expense.supplier_id
                    else (ln.description or expense.memo or "")
                ),
                "memo": ln.description or expense.memo or "",
                "amount": str(_quantize(ln.amount)),
                "currency_code": expense.currency.code if expense.currency_id else "EGP",
                "status": "Posted",
                "posting": "Yes",
                "account_full_name": _account_full_name(ln.chart_account),
                "source": "expense",
                "source_id": expense.id,
            }
        )

    for ln in BillCategoryLine.objects.filter(**project_filter).select_related(
        "bill", "bill__currency", "bill__supplier", "chart_account"
    ):
        bill = ln.bill
        rows.append(
            {
                "id": f"bill-cat-{ln.id}",
                "date": bill.bill_date.isoformat(),
                "type": "Bill",
                "number": bill.bill_no or "",
                "name": bill.supplier.display_name if bill.supplier_id else "",
                "memo": ln.description or bill.memo or "",
                "amount": str(_quantize(ln.amount)),
                "currency_code": bill.currency.code if bill.currency_id else "EGP",
                "status": bill.status,
                "posting": _posting_flag(bill.status),
                "account_full_name": _account_full_name(ln.chart_account),
                "source": "bill",
                "source_id": bill.id,
            }
        )

    for ln in BillItemLine.objects.filter(**project_filter).select_related(
        "bill", "bill__currency", "bill__supplier"
    ):
        bill = ln.bill
        rows.append(
            {
                "id": f"bill-item-{ln.id}",
                "date": bill.bill_date.isoformat(),
                "type": "Bill",
                "number": bill.bill_no or "",
                "name": bill.supplier.display_name if bill.supplier_id else "",
                "memo": ln.description or bill.memo or "",
                "amount": str(_quantize(ln.amount)),
                "currency_code": bill.currency.code if bill.currency_id else "EGP",
                "status": bill.status,
                "posting": _posting_flag(bill.status),
                "account_full_name": _account_full_name(getattr(ln, "chart_account", None)),
                "source": "bill",
                "source_id": bill.id,
            }
        )
    return rows


def _collect_invoice_transactions(project: CustomerProject) -> list[dict[str, Any]]:
    """Source A2 — invoices matched by customer_unit_label (rental revenue rows)."""
    label_filters = _project_invoice_label_filters(project)
    if not label_filters:
        return []
    ar_name_cache: dict[int | None, str] = {}

    def _ar_full_name(currency_id: int | None) -> str:
        if currency_id not in ar_name_cache:
            try:
                from core.register_posting_services import resolve_ar_account

                ar_name_cache[currency_id] = _account_full_name(resolve_ar_account(currency_id))
            except Exception:
                ar_name_cache[currency_id] = ""
        return ar_name_cache[currency_id]

    rows: list[dict[str, Any]] = []
    for invoice in Invoice.objects.filter(label_filters).select_related("currency").prefetch_related("lines"):
        line_total = sum(_quantize(ln.amount) for ln in invoice.lines.all())
        amount = line_total if line_total > 0 else _quantize(invoice.total or Decimal("0"))
        rows.append(
            {
                "id": f"inv-{invoice.id}",
                "date": invoice.invoice_date.isoformat(),
                "type": "Invoice",
                "number": invoice.invoice_no or "",
                "name": invoice.customer_unit_label or "",
                "memo": invoice.memo or "",
                "amount": str(amount),
                "currency_code": invoice.currency.code if invoice.currency_id else "EGP",
                "status": invoice.status,
                "posting": _posting_flag(invoice.status),
                "account_full_name": _ar_full_name(invoice.currency_id),
                "source": "invoice",
                "source_id": invoice.id,
            }
        )
    return rows


def _collect_invoice_payment_transactions(project: CustomerProject) -> list[dict[str, Any]]:
    """Source A3 — receive-payment rows for project invoices or matching unit label."""
    invoice_ids = _matched_project_invoice_ids(project)
    label_filters = _project_invoice_label_filters(project)
    payment_ids: set[int] = set()
    if invoice_ids:
        payment_ids.update(
            InvoicePaymentLine.objects.filter(invoice_id__in=invoice_ids).values_list(
                "invoice_payment_id", flat=True
            )
        )
    if label_filters:
        payment_ids.update(InvoicePayment.objects.filter(label_filters).values_list("id", flat=True))

    rows: list[dict[str, Any]] = []
    for payment in InvoicePayment.objects.filter(id__in=payment_ids).select_related(
        "currency", "deposit_account"
    ):
        amount = _quantize(payment.amount_received or payment.amount_applied or Decimal("0"))
        rows.append(
            {
                "id": f"invpay-{payment.id}",
                "date": payment.payment_date.isoformat(),
                "type": "Payment",
                "number": payment.reference_no or "",
                "name": payment.customer_unit_label or "",
                "memo": payment.memo or "",
                "amount": str(amount),
                "currency_code": payment.currency.code if payment.currency_id else "EGP",
                "status": "Posted",
                "posting": "Yes",
                "account_full_name": _account_full_name(payment.deposit_account),
                "source": "invoice_payment",
                "source_id": payment.id,
            }
        )
    return rows


def _collect_register_project_transactions(project: CustomerProject) -> list[dict[str, Any]]:
    """Source B — register rows tagged with project_ref or linked to project-tagged docs."""
    from core.bank_services import _register_entry_actions
    from core.register_metadata import build_register_enrichment_map

    project_id = project.id
    ref_token = resolve_project_ref_token(project)
    external_ref = (project.external_ref or "").strip()
    register_ids: set[int] = set()
    registers: list[BankRegisterEntry] = []

    tag_filters = (
        Q(qb_extra__project_id=project_id)
        | Q(qb_extra__project_ref=ref_token)
        | Q(qb_extra__project_raw__iexact=project.name)
    )
    if external_ref and external_ref != ref_token:
        tag_filters |= Q(qb_extra__project_ref=external_ref)

    for reg in BankRegisterEntry.objects.filter(tag_filters).select_related(
        "transaction_type", "bank_account", "bank_account__currency"
    ):
            if reg.id not in register_ids:
                register_ids.add(reg.id)
                registers.append(reg)

    expense_ids = ExpenseLine.objects.filter(project_id=project_id).values_list("expense_id", flat=True).distinct()
    journal_ids = (
        JournalEntryLine.objects.filter(project_id=project_id, journal_entry__voided_at__isnull=True)
        .values_list("journal_entry_id", flat=True)
        .distinct()
    )
    invoice_ids = _matched_project_invoice_ids(project)
    payment_ids: list[int] = []
    if invoice_ids:
        payment_ids = list(
            InvoicePaymentLine.objects.filter(invoice_id__in=invoice_ids).values_list(
                "invoice_payment_id", flat=True
            ).distinct()
        )
    label_filters = _project_invoice_label_filters(project)
    if label_filters:
        payment_ids.extend(
            InvoicePayment.objects.filter(label_filters).values_list("id", flat=True)
        )
    payment_ids = list(set(payment_ids))

    linked_filters = Q(source_type=BankRegisterEntry.SOURCE_EXPENSE, source_id__in=expense_ids) | Q(
        source_type=BankRegisterEntry.SOURCE_JOURNAL,
        source_id__in=journal_ids,
    )
    if payment_ids:
        linked_filters |= Q(
            source_type=BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
            source_id__in=payment_ids,
        )
    if expense_ids or journal_ids or payment_ids:
        for reg in BankRegisterEntry.objects.filter(linked_filters).select_related(
            "transaction_type", "bank_account", "bank_account__currency"
        ):
            if reg.id not in register_ids:
                register_ids.add(reg.id)
                registers.append(reg)

    enrichment_map = build_register_enrichment_map(registers)
    rows: list[dict[str, Any]] = []
    for register in registers:
        extra = enrichment_map.get(register.id) or {}
        actions = _register_entry_actions(register)
        rows.append(
            {
                "id": f"reg-{register.id}",
                "date": register.entry_date.isoformat(),
                "type": register.transaction_type.name if register.transaction_type_id else "Register",
                "number": extra.get("ref_no") or register.ref_number or "",
                "name": register.entry_name or extra.get("unit_display") or extra.get("customer_label") or "",
                "memo": register.memo or "",
                "amount": str(_quantize(register.amount)),
                "currency_code": register.bank_account.currency.code if register.bank_account_id else "EGP",
                "status": "Posted",
                "posting": "Yes",
                "account_full_name": _account_full_name(register.bank_account),
                "source": register.source_type or "register",
                "source_id": register.source_id or register.id,
                "source_edit_path": actions.get("source_edit_path"),
            }
        )
    return rows


def _collect_gl_index_transactions(project: CustomerProject) -> list[dict[str, Any]]:
    """Source C — GL CSV economic events (includes AR/AP legs without register mirror)."""
    from core.project_gl_index_services import collect_gl_project_transactions

    return collect_gl_project_transactions(project, use_cache=True)


def list_project_transactions(
    project_id: int,
    *,
    search: str = "",
    tx_type: str = "",
    date_from: str = "",
    date_to: str = "",
    ordering: str = "-date",
    page: int = 1,
    limit: int = 100,
) -> dict[str, Any]:
    """Unified transaction list — document lines, live invoices/payments, then supplemental GL cache."""
    from core.project_gl_index_services import load_project_gl_cache

    project = CustomerProject.objects.filter(pk=project_id).first()
    if not project:
        raise CustomerProject.DoesNotExist()

    rows = _collect_document_line_transactions(project_id)
    seen_keys = {_project_transaction_dedup_key(row) for row in rows}

    for invoice_row in _collect_invoice_transactions(project):
        key = _project_transaction_dedup_key(invoice_row)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        rows.append(invoice_row)

    for payment_row in _collect_invoice_payment_transactions(project):
        key = _project_transaction_dedup_key(payment_row)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        rows.append(payment_row)

    gl_cache = load_project_gl_cache(project_id)
    for gl_row in gl_cache:
        key = _project_transaction_dedup_key(gl_row)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        rows.append(gl_row)

    if date_from:
        rows = [row for row in rows if row["date"] >= date_from[:10]]
    if date_to:
        rows = [row for row in rows if row["date"] <= date_to[:10]]

    if search.strip():
        term = search.strip().lower()
        rows = [
            row
            for row in rows
            if term in (row.get("memo") or "").lower()
            or term in (row.get("name") or "").lower()
            or term in (row.get("number") or "").lower()
            or term in (row.get("type") or "").lower()
        ]
    if tx_type and tx_type.lower() not in {"all", ""}:
        normalized = tx_type.lower().replace("_", " ")
        rows = [row for row in rows if row["type"].lower() == normalized or row["source"] == normalized]

    reverse = ordering.startswith("-")
    sort_key = ordering.lstrip("-") or "date"
    allowed_sort = {"date", "amount", "type", "number", "name"}
    if sort_key not in allowed_sort:
        sort_key = "date"

    def _sort_value(row: dict[str, Any]) -> Any:
        if sort_key == "amount":
            return Decimal(str(row.get("amount") or "0"))
        return row.get(sort_key) or ""

    rows.sort(key=lambda row: (_sort_value(row), row["id"]), reverse=reverse)
    total = len(rows)
    start = (page - 1) * limit
    page_rows = rows[start : start + limit]
    return {
        "count": total,
        "page": page,
        "limit": limit,
        "total_pages": max((total + limit - 1) // limit, 1),
        "results": page_rows,
    }


def resolve_project_from_gl(
    *,
    name: str = "",
    customer_col: str = "",
    memo: str = "",
    project_col: str = "",
    unit_col: str = "",
) -> CustomerProject | None:
    """Match GL row hints to a CustomerProject — exact ref/name or explicit unit/file patterns only."""
    import re

    def _by_external_ref(value: str) -> CustomerProject | None:
        ref = value.strip()
        if not ref or len(ref) < 2:
            return None
        return CustomerProject.objects.filter(external_ref__iexact=ref, is_active=True).first()

    def _by_name_exact(value: str) -> CustomerProject | None:
        label = value.strip()
        if not label:
            return None
        return CustomerProject.objects.filter(name__iexact=label, is_active=True).first()

    def _match_direct(value: str) -> CustomerProject | None:
        text = value.strip()
        if not text:
            return None
        return _by_name_exact(text) or _by_external_ref(text)

    for direct_col in (project_col, unit_col):
        hit = _match_direct(direct_col)
        if hit:
            return hit

    texts = [text.strip() for text in (name, customer_col, memo) if text and text.strip()]

    for text in texts:
        hit = _match_direct(text)
        if hit:
            return hit

    pattern_hints: list[str] = []
    for text in texts:
        for match in re.finditer(r"(?:Fill|فايل|file|unit)\s*[#:]?\s*(\w+)", text, re.I):
            token = match.group(1).rstrip("#")
            pattern_hints.append(token)
            pattern_hints.append(f"Unit {token}")
            pattern_hints.append(f"Fill {token}")
        unit_match = re.search(r"\bunit\s+(\d+[a-zA-Z#]*)\b", text, re.I)
        if unit_match:
            unit_num = unit_match.group(1).rstrip("#")
            pattern_hints.append(unit_num)
            pattern_hints.append(f"Unit {unit_num}")
            pattern_hints.append(f"Fill {unit_num}")

    seen: set[str] = set()
    for hint in pattern_hints:
        key = hint.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        hit = _by_external_ref(hint.strip()) or _by_name_exact(hint.strip())
        if hit:
            return hit
    return None


def _extract_gl_unit_label(*values: str) -> str:
    import re

    for value in values:
        text = (value or "").strip()
        if not text:
            continue
        for pattern in (
            r"\bunit\s*[#:]?\s*(\d+[a-zA-Z#]*)\b",
            r"(?:Fill|فايل|file)\s*[#:]?\s*(\w+)",
        ):
            match = re.search(pattern, text, re.I)
            if match:
                token = match.group(1).rstrip("#").strip()
                if token:
                    return f"Unit {token}"[:255]
    return ""


def normalize_gl_customer_unit_label(
    *,
    name: str = "",
    customer_col: str = "",
    memo: str = "",
    project_col: str = "",
    unit_col: str = "",
) -> str:
    """Map GL Name/Customer columns to canonical project name for invoice unit label."""
    parsed_label = _extract_gl_unit_label(unit_col, project_col, customer_col, name, memo)
    if parsed_label:
        return parsed_label
    project = resolve_project_from_gl(
        name=name,
        customer_col=customer_col,
        memo=memo,
        project_col=project_col,
        unit_col=unit_col,
    )
    if project:
        return (project.name or project.external_ref or "")[:255]
    raw = (customer_col or name or "GL Customer").strip()
    return raw[:255]
