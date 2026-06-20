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
        if reported:
            data.update(reported)
            data["live_income"] = live["income"]
            data["live_costs"] = live["costs"]
            data["live_profit"] = live["profit"]
            data["live_profit_margin_pct"] = live["profit_margin_pct"]
        else:
            data.update(live)
            data["summary_source"] = "transactions"
    return data


def project_summary(project_id: int) -> dict[str, Any]:
    """Roll up income (credits) vs costs (debits) from journal lines linked to project."""
    lines = JournalEntryLine.objects.filter(
        project_id=project_id,
        journal_entry__voided_at__isnull=True,
    )
    totals = lines.aggregate(total_debit=Sum("debit"), total_credit=Sum("credit"))
    costs = _quantize(totals["total_debit"] or Decimal("0"))
    income = _quantize(totals["total_credit"] or Decimal("0"))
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
        term = search.strip()
        qs = qs.filter(
            Q(name__icontains=term)
            | Q(external_ref__icontains=term)
            | Q(customer__name__icontains=term)
        )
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
    return (
        str(row.get("date") or "")[:10],
        num if num else (row.get("type") or "").strip().lower(),
        str(row.get("amount") or "").strip(),
    )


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
                "source": "journal",
                "source_id": je.id,
            }
        )

    for ln in ExpenseLine.objects.filter(**project_filter).select_related(
        "expense", "expense__currency", "expense__supplier"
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
                "source": "expense",
                "source_id": expense.id,
            }
        )

    for ln in BillCategoryLine.objects.filter(**project_filter).select_related(
        "bill", "bill__currency", "bill__supplier"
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
                "source": "bill",
                "source_id": bill.id,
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
    linked_filters = Q(source_type=BankRegisterEntry.SOURCE_EXPENSE, source_id__in=expense_ids) | Q(
        source_type=BankRegisterEntry.SOURCE_JOURNAL,
        source_id__in=journal_ids,
    )
    if expense_ids or journal_ids:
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
    """Unified transaction list for project detail — document lines + tagged register rows."""
    project = CustomerProject.objects.filter(pk=project_id).first()
    if not project:
        raise CustomerProject.DoesNotExist()

    rows = _collect_document_line_transactions(project_id)
    seen_keys = {_project_transaction_dedup_key(row) for row in rows}

    for register_row in _collect_register_project_transactions(project):
        key = _project_transaction_dedup_key(register_row)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        rows.append(register_row)

    for gl_row in _collect_gl_index_transactions(project):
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
