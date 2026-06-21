"""Diagnostics for project transaction parity (Unit 108, etc.)."""

from __future__ import annotations

from typing import Any

from django.db.models import Q

from core.models import (
    BillCategoryLine,
    BillItemLine,
    BankRegisterEntry,
    CustomerProject,
    ExpenseLine,
    JournalEntryLine,
)
from core.project_gl_index_services import load_project_gl_cache
from core.project_services import (
    _collect_document_line_transactions,
    _collect_gl_index_transactions,
    _collect_invoice_payment_transactions,
    _collect_invoice_transactions,
    _collect_register_project_transactions,
    _project_transaction_dedup_key,
    list_project_transactions,
    resolve_project_ref_token,
)


def _find_project(project_ref: str) -> CustomerProject | None:
    ref = (project_ref or "").strip()
    if not ref:
        return None
    if ref.isdigit():
        hit = CustomerProject.objects.filter(external_ref__iexact=ref, is_active=True).first()
        if hit:
            return hit
        hit = CustomerProject.objects.filter(name__icontains=f"Unit {ref}", is_active=True).first()
        if hit:
            return hit
    return CustomerProject.objects.filter(
        Q(name__icontains=ref) | Q(external_ref__iexact=ref),
        is_active=True,
    ).first()


def _count_project_line_conflicts(project_id: int) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for model, label in (
        (ExpenseLine, "expense"),
        (JournalEntryLine, "journal"),
        (BillCategoryLine, "bill_cat"),
        (BillItemLine, "bill_item"),
    ):
        for line in model.objects.filter(project_id=project_id).select_related()[:500]:
            conflicts.append({"kind": label, "line_id": line.id, "project_id": project_id})
    return conflicts[:25]


def diagnose_project_transactions(project_ref: str = "") -> dict[str, Any]:
    """Break down transaction sources for one project ref (e.g. 108)."""
    project = _find_project(project_ref)
    if not project:
        return {"error": f"No active project found for ref '{project_ref}'"}

    project_id = project.id
    doc_rows = _collect_document_line_transactions(project_id)
    invoice_rows = _collect_invoice_transactions(project)
    payment_rows = _collect_invoice_payment_transactions(project)
    reg_rows = _collect_register_project_transactions(project)
    gl_rows = _collect_gl_index_transactions(project)
    gl_cache = load_project_gl_cache(project_id)

    merged = list_project_transactions(project_id, limit=10000)
    merged_count = merged["count"]

    seen: set[tuple[str, str, str]] = set()
    gl_only_after_dedup = 0
    for row in doc_rows + invoice_rows + payment_rows + reg_rows + gl_rows:
        seen.add(_project_transaction_dedup_key(row))
    for gl_row in gl_rows:
        key = _project_transaction_dedup_key(gl_row)
        if key not in {_project_transaction_dedup_key(r) for r in doc_rows + invoice_rows + payment_rows + reg_rows}:
            gl_only_after_dedup += 1

    return {
        "project_id": project_id,
        "project_name": project.name,
        "project_ref": resolve_project_ref_token(project),
        "document_lines": len(doc_rows),
        "invoice_rows": len(invoice_rows),
        "invoice_payment_rows": len(payment_rows),
        "register_tagged": len(reg_rows),
        "gl_index_loaded": len(gl_rows),
        "gl_cache_file_rows": len(gl_cache),
        "merged_api_count": merged_count,
        "gl_only_after_dedup_estimate": gl_only_after_dedup,
        "sample_conflicts": _count_project_line_conflicts(project_id),
    }
