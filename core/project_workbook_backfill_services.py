"""Backfill project links and GL display cache from GL all-accounts workbook RawLedgerRow staging."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Iterator

from core.import_services.account_resolve import clear_bank_account_cache, resolve_bank_account
from core.import_services.gl_transaction_router import prefetch_gl_import_state
from core.models import BankRegisterEntry, CustomerProject, ImportRun, RawLedgerRow
from core.project_backfill_services import (
    _matches_project_filter,
    _process_gl_project_row,
    clear_register_lookup,
    prefetch_gl_scan_state,
)
from core.project_gl_index_services import (
    default_gl_csv_dir,
    gl_economic_event_key,
    gl_route_row_to_transaction,
    project_gl_cache_dir,
    save_project_gl_cache,
)
from core.project_services import resolve_project_from_gl

_TWO = Decimal("0.01")


def build_workbook_route_row(
    raw_row: RawLedgerRow,
    register: BankRegisterEntry | None,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Convert staged workbook row + register mirror into GL route-row shape."""
    entry_date = raw_row.entry_date.isoformat() if raw_row.entry_date else (payload.get("Date") or "")
    amount = str(register.amount) if register and register.amount is not None else str(payload.get("Amount") or "")
    side = register.side if register else ""
    bank_account_id = register.bank_account_id if register else None
    bank_code = ""
    if register and register.bank_account_id:
        bank_code = register.bank_account.code if register.bank_account else ""
    elif payload.get("Distribution Account"):
        account = resolve_bank_account(str(payload.get("Distribution Account") or ""))
        if account:
            bank_account_id = account.id
            bank_code = account.code

    return {
        "transaction_type": payload.get("Transaction Type") or raw_row.transaction_type or "",
        "bank_account_id": bank_account_id,
        "bank_account_code": bank_code,
        "section_account": raw_row.source_sheet_name or "",
        "entry_date": entry_date,
        "amount": amount,
        "side": side,
        "num": payload.get("Num") or "",
        "number": payload.get("Num") or "",
        "entry_name": payload.get("Name") or "",
        "name": payload.get("Name") or "",
        "memo": payload.get("Memo/Description") or "",
        "split_account_raw": payload.get("Split") or "",
        "distribution_account": payload.get("Distribution Account") or "",
        "customer": payload.get("Customer") or "",
        "supplier": payload.get("Supplier") or "",
        "project": payload.get("Customer") or "",
        "unit": payload.get("Customer") or "",
    }


def iter_workbook_route_rows(
    import_run_id: int,
    *,
    project_filter: str = "",
) -> Iterator[tuple[RawLedgerRow, dict[str, Any]]]:
    """Yield (raw_row, route_row) pairs from staged workbook rows with project columns."""
    register_by_fp = {
        row.raw_row_fingerprint: row
        for row in BankRegisterEntry.objects.filter(import_run_id=import_run_id).select_related("bank_account")
        if row.raw_row_fingerprint
    }
    filter_token = project_filter.strip().lower()
    qs = RawLedgerRow.objects.filter(import_run_id=import_run_id).order_by("id")
    for raw_row in qs.iterator(chunk_size=500):
        payload = raw_row.raw_payload or {}
        route_row = build_workbook_route_row(raw_row, register_by_fp.get(raw_row.raw_row_fingerprint), payload)
        if filter_token and not _matches_project_filter(route_row, filter_token):
            continue
        yield raw_row, route_row


def rebuild_project_gl_caches_from_workbook(
    import_run_id: int,
    *,
    project_ref: str = "",
    project_ids: list[int] | None = None,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Build per-project GL JSON caches from RawLedgerRow Customer column (workbook-native)."""
    project_filter = project_ref.strip().lower()
    allowed_ids: set[int] | None = set(project_ids) if project_ids else None
    if allowed_ids is None and project_filter:
        allowed_ids = {
            project.id
            for project in CustomerProject.objects.filter(is_active=True)
            if project_filter in (project.external_ref or "").lower()
            or project_filter in project.name.lower()
            or (project_filter.isdigit() and f"unit {project_filter}" in project.name.lower())
        }

    project_rows: dict[int, list[dict[str, Any]]] = defaultdict(list)
    seen_per_project: dict[int, set[tuple[str, str, str]]] = defaultdict(set)
    project_names: dict[int, str] = {}
    rows_scanned = 0

    for _raw_row, route_row in iter_workbook_route_rows(import_run_id, project_filter=project_ref):
        rows_scanned += 1
        project = resolve_project_from_gl(
            name=str(route_row.get("entry_name") or ""),
            customer_col=str(route_row.get("customer") or ""),
            memo=str(route_row.get("memo") or ""),
            project_col=str(route_row.get("project") or ""),
            unit_col=str(route_row.get("unit") or ""),
        )
        if not project or not project.is_active:
            continue
        if allowed_ids is not None and project.id not in allowed_ids:
            continue

        key = gl_economic_event_key(route_row)
        if key in seen_per_project[project.id]:
            continue
        seen_per_project[project.id].add(key)
        project_names[project.id] = project.name
        project_rows[project.id].append(gl_route_row_to_transaction(route_row, project_id=project.id))

    stats: dict[str, Any] = {"projects_indexed": 0, "total_rows": 0, "rows_scanned": rows_scanned, "details": []}
    for project_id in sorted(project_rows.keys()):
        rows = project_rows[project_id]
        rows.sort(key=lambda row: (row["date"], row["type"], row["number"], row["id"]))
        stats["projects_indexed"] += 1
        stats["total_rows"] += len(rows)
        stats["details"].append(
            {
                "project_id": project_id,
                "name": project_names.get(project_id, ""),
                "count": len(rows),
            }
        )
        if progress:
            progress(f"Workbook GL cache: project {project_id} {project_names.get(project_id, '')} → {len(rows)} rows")
        if not dry_run:
            project = CustomerProject.objects.filter(pk=project_id).first()
            if project:
                save_project_gl_cache(project, rows)

    if progress:
        progress(f"Workbook GL cache dir: {project_gl_cache_dir()}")
    return stats


def backfill_project_links_from_workbook(
    import_run_id: int,
    *,
    project_ref: str = "",
    dry_run: bool = True,
    progress: Callable[[str], None] | None = None,
    skip_gl_index: bool = False,
    csv_dir: Path | None = None,
) -> dict[str, Any]:
    """Link project_id on documents/register from RawLedgerRow staging; optionally rebuild GL caches."""
    try:
        ImportRun.objects.get(pk=import_run_id)
    except ImportRun.DoesNotExist:
        return {"error": f"Import run {import_run_id} not found", "updated_lines": 0}

    prefetch_gl_scan_state()
    known_keys, doc_index = prefetch_gl_import_state()
    project_filter = project_ref.strip().lower()
    projects_touched: set[int] = set()
    stats: dict[str, Any] = {
        "import_run_id": import_run_id,
        "rows_scanned": 0,
        "rows_with_project": 0,
        "matched_documents": 0,
        "register_rows_matched": 0,
        "register_rows_tagged": 0,
        "updated_lines": 0,
        "skipped_no_match": 0,
        "skipped_no_document": 0,
        "skipped_no_register": 0,
        "conflicts": [],
    }

    register_by_fp = {
        row.raw_row_fingerprint: row
        for row in BankRegisterEntry.objects.filter(import_run_id=import_run_id).select_related("bank_account")
        if row.raw_row_fingerprint
    }

    if progress:
        progress(f"Scanning RawLedgerRow for import run #{import_run_id}...")

    for raw_row in RawLedgerRow.objects.filter(import_run_id=import_run_id).order_by("id").iterator(chunk_size=500):
        payload = raw_row.raw_payload or {}
        route_row = build_workbook_route_row(raw_row, register_by_fp.get(raw_row.raw_row_fingerprint), payload)
        stats["rows_scanned"] += 1
        if project_filter and not _matches_project_filter(route_row, project_filter):
            continue

        project = resolve_project_from_gl(
            name=str(route_row.get("entry_name") or ""),
            customer_col=str(route_row.get("customer") or ""),
            memo=str(route_row.get("memo") or ""),
            project_col=str(route_row.get("project") or ""),
            unit_col=str(route_row.get("unit") or ""),
        )
        if not project:
            continue
        if project_filter:
            ref_ok = project.external_ref and project.external_ref.lower() == project_filter
            name_ok = project.name.lower() == project_filter or project_filter in project.name.lower()
            if not (ref_ok or name_ok):
                continue

        stats["rows_with_project"] += 1
        projects_touched.add(project.id)
        _process_gl_project_row(
            route_row,
            project,
            known_keys=known_keys,
            doc_index=doc_index,
            dry_run=dry_run,
            stats=stats,
        )

    stats["conflicts"] = stats["conflicts"][:25]
    stats["dry_run"] = dry_run

    if not skip_gl_index and (projects_touched or project_ref or not dry_run):
        workbook_index = rebuild_project_gl_caches_from_workbook(
            import_run_id,
            project_ref=project_ref,
            project_ids=sorted(projects_touched) if projects_touched else None,
            dry_run=dry_run,
            progress=progress,
        )
        if dry_run:
            stats["workbook_gl_index_preview"] = workbook_index
        else:
            stats["workbook_gl_index"] = workbook_index

        # Also refresh CSV-based cache when QB-Data GL CSVs are available.
        csv_path = csv_dir or default_gl_csv_dir()
        if csv_path.is_dir():
            from core.project_gl_index_services import rebuild_project_gl_caches_single_pass

            csv_index = rebuild_project_gl_caches_single_pass(
                csv_path,
                project_ref=project_ref,
                project_ids=sorted(projects_touched) if projects_touched else None,
                dry_run=dry_run,
                progress=progress,
            )
            if dry_run:
                stats["gl_index_preview"] = csv_index
            else:
                stats["gl_index"] = csv_index

    clear_register_lookup()
    clear_bank_account_cache()
    return stats


def count_workbook_project_rows(import_run_id: int, project_ref: str) -> dict[str, Any]:
    """Count workbook rows whose Customer column resolves to a project ref."""
    project = None
    ref = (project_ref or "").strip()
    if ref:
        project = CustomerProject.objects.filter(is_active=True).filter(
            models_q_for_ref(ref)
        ).first()
    count = 0
    for _raw_row, route_row in iter_workbook_route_rows(import_run_id, project_filter=project_ref):
        resolved = resolve_project_from_gl(
            name=str(route_row.get("entry_name") or ""),
            customer_col=str(route_row.get("customer") or ""),
            memo=str(route_row.get("memo") or ""),
            project_col=str(route_row.get("project") or ""),
            unit_col=str(route_row.get("unit") or ""),
        )
        if not resolved:
            continue
        if project and resolved.id != project.id:
            continue
        count += 1
    return {
        "import_run_id": import_run_id,
        "project_ref": ref,
        "project_id": project.id if project else None,
        "project_name": project.name if project else "",
        "workbook_customer_rows": count,
    }


def models_q_for_ref(ref: str):
    from django.db.models import Q

    if ref.isdigit():
        return Q(external_ref__iexact=ref) | Q(name__icontains=f"Unit {ref}")
    return Q(name__icontains=ref) | Q(external_ref__iexact=ref)
