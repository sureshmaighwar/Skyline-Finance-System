"""GL CSV economic-event index for project transaction display (no register mirror required)."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from django.conf import settings

from core.import_services.gl_backfill import resolve_gl_csv_paths
from core.models import CustomerProject
from core.project_backfill_services import (
    _find_register_for_gl_row,
    _iter_gl_route_rows,
    _matches_project_filter,
    clear_bank_account_cache,
    clear_register_lookup,
    prefetch_gl_scan_state,
)
from core.project_services import resolve_project_from_gl, resolve_project_ref_token

_DEFAULT_CSV_DIR = Path(r"C:\Users\sures\Downloads\Documents\DATA")


def project_gl_cache_dir() -> Path:
    configured = getattr(settings, "PROJECT_GL_CACHE_DIR", None)
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR) / "data" / "project_gl_cache"


def default_gl_csv_dir() -> Path:
    configured = getattr(settings, "PROJECT_GL_CSV_DIR", None)
    if configured:
        return Path(configured)
    return _DEFAULT_CSV_DIR


def gl_economic_event_key(row: dict[str, Any]) -> tuple[str, str, str]:
    """Dedup key aligned with list_project_transactions cross-source merge."""
    num = str(row.get("num") or row.get("number") or "").strip()
    tx_type = (row.get("transaction_type") or row.get("type") or "").strip().lower()
    return (
        str(row.get("entry_date") or row.get("date") or "")[:10],
        num if num else tx_type,
        str(row.get("amount") or "").strip(),
    )


def _safe_gl_row_id(project_id: int, key: tuple[str, str, str]) -> str:
    slug = "-".join(re.sub(r"[^a-zA-Z0-9]+", "-", part).strip("-") or "x" for part in key)
    return f"gl-{project_id}-{slug}"[:160]


def gl_route_row_to_transaction(route_row: dict[str, Any], *, project_id: int) -> dict[str, Any]:
    """Convert parsed GL route row to project transaction list shape."""
    key = gl_economic_event_key(route_row)
    tx_type = str(route_row.get("transaction_type") or "GL").strip()
    num = str(route_row.get("num") or route_row.get("number") or "").strip()
    name = str(route_row.get("entry_name") or route_row.get("name") or "").strip()
    if not name:
        name = str(route_row.get("customer") or "").strip()
    return {
        "id": _safe_gl_row_id(project_id, key),
        "date": key[0],
        "type": tx_type or "GL",
        "number": num,
        "name": name,
        "memo": str(route_row.get("memo") or "").strip(),
        "amount": key[2],
        "currency_code": "EGP",
        "status": "Posted",
        "source": "gl",
        "source_id": None,
    }


def _project_matches_row(project: CustomerProject, route_row: dict[str, Any]) -> bool:
    resolved = resolve_project_from_gl(
        name=str(route_row.get("entry_name") or ""),
        customer_col=str(route_row.get("customer") or ""),
        memo=str(route_row.get("memo") or ""),
        project_col=str(route_row.get("project") or ""),
        unit_col=str(route_row.get("unit") or ""),
    )
    return resolved is not None and resolved.id == project.id


def iter_project_gl_route_rows(
    project: CustomerProject,
    csv_dir: Path,
    *,
    project_filter: str = "",
) -> Iterator[dict[str, Any]]:
    """Yield GL CSV rows that resolve to the given project."""
    ref_token = resolve_project_ref_token(project)
    filter_token = (project_filter or ref_token or project.name).strip().lower()
    for csv_path in resolve_gl_csv_paths(csv_dir):
        for route_row in _iter_gl_route_rows(csv_path):
            if filter_token and not _matches_project_filter(route_row, filter_token):
                continue
            if not _project_matches_row(project, route_row):
                continue
            yield route_row


def build_project_gl_index(
    project: CustomerProject,
    csv_dir: Path | None = None,
    *,
    project_filter: str = "",
    unmatched_register_only: bool = True,
) -> list[dict[str, Any]]:
    """Scan GL CSVs; return deduped rows with no register mirror (AR/AP legs, etc.)."""
    csv_dir = csv_dir or default_gl_csv_dir()
    if not csv_dir.is_dir():
        return []

    seen: set[tuple[str, str, str]] = set()
    rows: list[dict[str, Any]] = []
    for route_row in iter_project_gl_route_rows(project, csv_dir, project_filter=project_filter):
        if unmatched_register_only and _find_register_for_gl_row(route_row):
            continue
        key = gl_economic_event_key(route_row)
        if key in seen:
            continue
        seen.add(key)
        rows.append(gl_route_row_to_transaction(route_row, project_id=project.id))
    rows.sort(key=lambda row: (row["date"], row["type"], row["number"], row["id"]))
    return rows


def save_project_gl_cache(project: CustomerProject, rows: list[dict[str, Any]]) -> Path:
    cache_dir = project_gl_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{project.id}.json"
    payload = {
        "project_id": project.id,
        "project_ref": resolve_project_ref_token(project),
        "project_name": project.name,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(rows),
        "rows": rows,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_project_gl_cache(project_id: int) -> list[dict[str, Any]]:
    path = project_gl_cache_dir() / f"{project_id}.json"
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return list(payload.get("rows") or [])


def collect_gl_project_transactions(
    project: CustomerProject,
    *,
    csv_dir: Path | None = None,
    use_cache: bool = True,
    rebuild: bool = False,
    project_filter: str = "",
) -> list[dict[str, Any]]:
    """Load cached GL index or rebuild from CSV dir."""
    if use_cache and not rebuild:
        cached = load_project_gl_cache(project.id)
        if cached:
            return cached
    rows = build_project_gl_index(project, csv_dir, project_filter=project_filter)
    if rows:
        save_project_gl_cache(project, rows)
    return rows


def _project_passes_ref_filter(project: CustomerProject, project_ref: str) -> bool:
    ref = project_ref.strip().lower()
    if not ref:
        return True
    ref_ok = project.external_ref and project.external_ref.lower() == ref
    name_ok = project.name.lower() == ref or ref in project.name.lower()
    return ref_ok or name_ok


def rebuild_project_gl_caches_single_pass(
    csv_dir: Path,
    *,
    project_ref: str = "",
    project_ids: list[int] | None = None,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
    unmatched_register_only: bool = True,
) -> dict[str, Any]:
    """Single GL scan: bucket rows by project and write JSON caches (fast bulk rebuild)."""
    csv_paths = resolve_gl_csv_paths(csv_dir)
    if not csv_paths:
        return {"projects_indexed": 0, "total_rows": 0, "details": []}

    prefetch_gl_scan_state()
    project_filter = project_ref.strip().lower()

    allowed_ids: set[int] | None = None
    if project_ids:
        allowed_ids = set(project_ids)
    elif project_ref.strip():
        allowed_ids = {
            project.id
            for project in CustomerProject.objects.filter(is_active=True).filter(
                models_q_for_project_ref(project_ref.strip())
            )
        }

    project_rows: dict[int, list[dict[str, Any]]] = defaultdict(list)
    seen_per_project: dict[int, set[tuple[str, str, str]]] = defaultdict(set)
    project_names: dict[int, str] = {}
    total_files = len(csv_paths)

    for file_idx, csv_path in enumerate(csv_paths, start=1):
        if progress:
            progress(f"GL index: file {file_idx}/{total_files} {csv_path.name}...")
        for route_row in _iter_gl_route_rows(csv_path):
            if project_filter and not _matches_project_filter(route_row, project_filter):
                continue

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
            if project_filter and not _project_passes_ref_filter(project, project_ref):
                continue

            if unmatched_register_only and _find_register_for_gl_row(route_row):
                continue

            key = gl_economic_event_key(route_row)
            if key in seen_per_project[project.id]:
                continue
            seen_per_project[project.id].add(key)
            project_names[project.id] = project.name
            project_rows[project.id].append(
                gl_route_row_to_transaction(route_row, project_id=project.id)
            )

    stats: dict[str, Any] = {"projects_indexed": 0, "total_rows": 0, "details": []}
    for project_id in sorted(project_rows.keys()):
        rows = project_rows[project_id]
        rows.sort(key=lambda row: (row["date"], row["type"], row["number"], row["id"]))
        count = len(rows)
        stats["projects_indexed"] += 1
        stats["total_rows"] += count
        name = project_names.get(project_id, str(project_id))
        stats["details"].append({"project_id": project_id, "name": name, "count": count})
        if progress:
            progress(f"GL index: cached project {name} ({count} rows)")
        if not dry_run and rows:
            project = CustomerProject.objects.filter(pk=project_id).first()
            if project:
                save_project_gl_cache(project, rows)

    clear_register_lookup()
    clear_bank_account_cache()
    return stats


def rebuild_project_gl_caches(
    csv_dir: Path,
    *,
    project_ref: str = "",
    project_ids: list[int] | None = None,
    dry_run: bool = False,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Rebuild GL display index for scoped projects (single-pass implementation)."""
    return rebuild_project_gl_caches_single_pass(
        csv_dir,
        project_ref=project_ref,
        project_ids=project_ids,
        dry_run=dry_run,
        progress=progress,
    )


def rebuild_project_gl_cache_for_ref(
    csv_dir: Path,
    *,
    project_ref: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Rebuild GL display index for one project ref or all active projects."""
    return rebuild_project_gl_caches(csv_dir, project_ref=project_ref, dry_run=dry_run)


def models_q_for_project_ref(project_ref: str):
    from django.db.models import Q

    ref = project_ref.strip()
    filters = Q(name__icontains=ref) | Q(external_ref__iexact=ref)
    if ref.isdigit():
        filters |= Q(name__icontains=f"Unit {ref}") | Q(external_ref__iexact=ref)
    return filters
