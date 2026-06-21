"""Import QuickBooks Projects from Excel exports (Projects1-4.xlsx)."""

from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction
from django.db.models import Q

from core.import_services.base import MAX_IMPORT_ROWS, preview_error_rows, preview_slice, summarize_preview_rows
from core.models import Currency, Customer, CustomerProject

ENTITY = "projects"

SYSTEM_FIELDS = [
    {"key": "project_name", "label": "Project name", "required": True},
    {"key": "customer_name", "label": "Customer", "required": True},
    {"key": "external_ref", "label": "File / unit ref", "required": False},
    {"key": "status", "label": "Status", "required": False},
    {"key": "start_date", "label": "Start date", "required": False},
    {"key": "end_date", "label": "End date", "required": False},
    {"key": "budget_amount", "label": "Budget", "required": False},
    {"key": "reported_income", "label": "Income", "required": False},
    {"key": "reported_costs", "label": "Costs", "required": False},
    {"key": "reported_profit", "label": "Profit", "required": False},
    {"key": "notes", "label": "Notes", "required": False},
]

FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "project_name": ("project", "project name", "name"),
    "customer_name": ("customer", "customer name"),
    "external_ref": ("file", "file #", "unit", "ref", "external ref", "file / unit ref"),
    "status": ("status", "project status"),
    "start_date": ("start date", "start"),
    "end_date": ("end date", "end"),
    "budget_amount": ("budget", "budget amount"),
    "reported_income": ("income", "revenue", "total income"),
    "reported_costs": ("costs", "cost", "total costs", "expenses"),
    "reported_profit": ("profit", "net profit", "margin amount"),
    "notes": ("notes", "memo", "description"),
}


def suggested_mapping(headers: list[str]) -> dict[str, str | None]:
    from core.import_services.base import build_suggested_mapping

    return build_suggested_mapping(headers, FIELD_ALIASES)


def _normalize_header(value: str) -> str:
    from core.import_services.base import normalize_header

    return normalize_header(value)


def load_projects_rows(file_bytes: bytes) -> tuple[list[str], list[dict[str, str]]]:
    """Load rows from xlsx/csv projects export."""
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError("openpyxl required for Projects xlsx import") from exc

    if file_bytes[:2] == b"PK":
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        raw_rows = list(ws.iter_rows(values_only=True))
        if not raw_rows:
            return [], []
        headers = [str(cell or "").strip() for cell in raw_rows[0]]
        rows: list[dict[str, str]] = []
        for raw in raw_rows[1 : MAX_IMPORT_ROWS + 1]:
            if not raw or not any(raw):
                continue
            row_dict = {headers[i]: str(raw[i] or "").strip() for i in range(min(len(headers), len(raw)))}
            rows.append(row_dict)
        return headers, rows

    import csv

    text = file_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = reader.fieldnames or []
    rows = [{k: str(v or "").strip() for k, v in row.items()} for row in list(reader)[:MAX_IMPORT_ROWS]]
    return list(headers), rows


def _cell(row: dict[str, str], mapping: dict[str, str | None], key: str) -> str:
    col = mapping.get(key)
    if not col:
        return ""
    return str(row.get(col) or "").strip()


def _parse_date(raw: str) -> date | None:
    raw = (raw or "").strip()
    if not raw:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _parse_decimal(raw: str) -> Decimal | None:
    raw = (raw or "").strip().replace(",", "").replace("E£", "").replace("$", "")
    if not raw:
        return None
    try:
        return Decimal(raw).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _normalize_status(raw: str) -> str:
    value = (raw or "").strip().lower().replace(" ", "_")
    if value in {"completed", "complete", "done"}:
        return CustomerProject.STATUS_COMPLETED
    if value in {"cancelled", "canceled"}:
        return CustomerProject.STATUS_CANCELLED
    return CustomerProject.STATUS_IN_PROGRESS


def _resolve_customer(name: str) -> tuple[Customer | None, list[str]]:
    errors: list[str] = []
    clean = (name or "").strip()
    if not clean:
        return None, ["Customer name is required."]
    row = Customer.objects.filter(Q(name__iexact=clean) | Q(display_name__iexact=clean)).first()
    if row:
        return row, errors
    currency = Currency.objects.filter(code="EGP", is_active=True).first()
    if not currency:
        currency = Currency.objects.filter(is_active=True).order_by("code").first()
    if not currency:
        return None, ["No active currency for new customer."]
    row = Customer.objects.create(
        name=clean[:255],
        display_name=clean[:255],
        currency_id=currency.id,
        is_active=True,
    )
    return row, errors


def _parse_row(row: dict[str, str], mapping: dict[str, str | None], source_row: int) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    project_name = _cell(row, mapping, "project_name")
    customer_name = _cell(row, mapping, "customer_name")
    if not project_name:
        errors.append("Project name is required.")
    customer, customer_errors = _resolve_customer(customer_name)
    errors.extend(customer_errors)
    external_ref = _cell(row, mapping, "external_ref")
    status = _normalize_status(_cell(row, mapping, "status"))
    start_date = _parse_date(_cell(row, mapping, "start_date"))
    end_date = _parse_date(_cell(row, mapping, "end_date"))
    budget = _parse_decimal(_cell(row, mapping, "budget_amount"))
    reported_income = _parse_decimal(_cell(row, mapping, "reported_income"))
    reported_costs = _parse_decimal(_cell(row, mapping, "reported_costs"))
    reported_profit = _parse_decimal(_cell(row, mapping, "reported_profit"))
    notes = _cell(row, mapping, "notes")
    action = "create"
    existing = None
    if customer and project_name:
        existing = CustomerProject.objects.filter(customer_id=customer.id, name__iexact=project_name).first()
        if not existing and external_ref:
            existing = CustomerProject.objects.filter(external_ref__iexact=external_ref).first()
        if existing:
            action = "update"
    return {
        "project_name": project_name,
        "customer_id": customer.id if customer else None,
        "customer_name": (customer.display_name or customer.name) if customer else customer_name,
        "external_ref": external_ref,
        "status": status,
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "budget_amount": str(budget) if budget is not None else None,
        "reported_income": str(reported_income) if reported_income is not None else None,
        "reported_costs": str(reported_costs) if reported_costs is not None else None,
        "reported_profit": str(reported_profit) if reported_profit is not None else None,
        "notes": notes,
        "source_row": source_row,
        "action": action,
        "existing_id": existing.id if existing else None,
        "errors": errors,
        "warnings": warnings,
    }


def preview_rows(
    rows: list[dict[str, str]],
    headers: list[str],
    mapping: dict[str, str | None],
    options: dict[str, Any],
) -> dict[str, Any]:
    parsed = [_parse_row(row, mapping, idx + 2) for idx, row in enumerate(rows)]
    effective_mapping = mapping or suggested_mapping(headers)
    return {
        "entity": ENTITY,
        "system_fields": SYSTEM_FIELDS,
        "suggested_mapping": suggested_mapping(headers),
        "column_mapping": effective_mapping,
        "rows": preview_slice(parsed),
        "error_rows": preview_error_rows(parsed),
        "total_rows": len(parsed),
        "summary": summarize_preview_rows(parsed),
        "parsed_rows": parsed,
    }


@transaction.atomic
def commit_rows(parsed_rows: list[dict[str, Any]], options: dict[str, Any], user) -> dict[str, Any]:
    import_balances = options.get("import_balances", True) is not False
    created = updated = skipped = errors = 0
    for row in parsed_rows:
        if row.get("errors"):
            errors += 1
            continue
        if row.get("action") == "skip":
            skipped += 1
            continue
        payload = {
            "customer_id": row["customer_id"],
            "name": row["project_name"],
            "status": row.get("status") or CustomerProject.STATUS_IN_PROGRESS,
            "start_date": _parse_date(row.get("start_date") or ""),
            "end_date": _parse_date(row.get("end_date") or ""),
            "notes": row.get("notes") or "",
            "external_ref": row.get("external_ref") or "",
            "is_active": True,
        }
        if import_balances:
            payload.update(
                {
                    "budget_amount": _parse_decimal(row.get("budget_amount") or ""),
                    "reported_income": _parse_decimal(row.get("reported_income") or ""),
                    "reported_costs": _parse_decimal(row.get("reported_costs") or ""),
                    "reported_profit": _parse_decimal(row.get("reported_profit") or ""),
                }
            )
        existing_id = row.get("existing_id")
        balance_fields = {"reported_income", "reported_costs", "reported_profit", "budget_amount"}
        if existing_id:
            proj = CustomerProject.objects.get(pk=existing_id)
            for field, value in payload.items():
                if field == "customer_id":
                    proj.customer_id = value
                elif field in balance_fields and not import_balances:
                    continue
                elif value is not None or field in {"notes", "external_ref", *balance_fields}:
                    setattr(proj, field, value)
            proj.save()
            updated += 1
        else:
            CustomerProject.objects.create(**payload)
            created += 1
    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "entity": ENTITY,
    }


def template_csv() -> str:
    return (
        "Project name,Customer,File / unit ref,Status,Start date,End date,Income,Costs,Profit,Notes\n"
        "Unit 108,Cash customer EGP,108,in progress,01/01/2025,,5000,3000,2000,\n"
    )
