"""Backfill project_id on GL-linked document lines from QuickBooks GL CSV project/unit columns."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.import_services.account_history import (
    _build_effective_mapping,
    _expand_section_rows,
    _is_footer_or_total_row,
    _is_gl_section_or_noise_row,
    _parse_date,
    _resolve_amount_and_side,
    suggested_mapping,
)
from core.import_services.account_resolve import (
    clear_bank_account_cache,
    prefetch_bank_accounts,
    resolve_bank_account,
    resolve_split_account,
)
from core.import_services.base import load_tabular_rows, parse_decimal, row_value
from core.import_services.gl_backfill import resolve_gl_csv_paths
from core.import_services.gl_transaction_router import find_gl_import_match, prefetch_gl_import_state
from core.models import BankRegisterEntry, BillCategoryLine, BillItemLine, CustomerProject, ExpenseLine, JournalEntryLine
from core.project_services import resolve_project_from_gl, resolve_project_ref_token
from core.register_metadata import merge_qb_extra

_TWO = Decimal("0.01")
_REGISTER_SOURCE_TO_DOC = {
    BankRegisterEntry.SOURCE_EXPENSE: "expense",
    BankRegisterEntry.SOURCE_JOURNAL: "journal_entry",
    BankRegisterEntry.SOURCE_INVOICE_PAYMENT: "invoice_payment",
}

# In-memory register index for bulk GL scans (see prefetch_register_lookup).
_RegisterLookupKey = tuple[int, Any, str, Decimal]
_register_lookup: dict[_RegisterLookupKey, list[BankRegisterEntry]] | None = None
_register_loose_lookup: dict[tuple[int, Any, Decimal], list[BankRegisterEntry]] | None = None


def clear_register_lookup() -> None:
    """Clear prefetched register lookups (e.g. after tests)."""
    global _register_lookup, _register_loose_lookup
    _register_lookup = None
    _register_loose_lookup = None


def prefetch_register_lookup() -> int:
    """Build in-memory index of register rows for fast GL row matching."""
    global _register_lookup, _register_loose_lookup
    exact: dict[_RegisterLookupKey, list[BankRegisterEntry]] = defaultdict(list)
    loose: dict[tuple[int, Any, Decimal], list[BankRegisterEntry]] = defaultdict(list)
    for entry in BankRegisterEntry.objects.all().order_by("id"):
        amount = entry.amount.quantize(_TWO) if entry.amount is not None else None
        if amount is None:
            continue
        exact[(int(entry.bank_account_id), entry.entry_date, entry.side, amount)].append(entry)
        loose[(int(entry.bank_account_id), entry.entry_date, amount)].append(entry)
    _register_lookup = dict(exact)
    _register_loose_lookup = dict(loose)
    return len(_register_lookup)


def prefetch_gl_scan_state() -> tuple[int, int]:
    """Prefetch bank accounts and register rows for bulk GL CSV processing."""
    account_count = prefetch_bank_accounts()
    register_count = prefetch_register_lookup()
    return account_count, register_count


def _row_quick_text(row: dict[str, Any]) -> str:
    parts = (
        row.get("project"),
        row.get("unit"),
        row.get("entry_name"),
        row.get("name"),
        row.get("memo"),
        row.get("customer"),
    )
    return " ".join(str(part or "") for part in parts).lower()


def _matches_project_filter(row: dict[str, Any], project_filter: str) -> bool:
    if not project_filter:
        return True
    text = _row_quick_text(row)
    ref = project_filter.strip().lower()
    if ref in text:
        return True
    if ref.isdigit():
        return f"unit {ref}" in text or f"fill {ref}" in text or f"fill #{ref}" in text
    return False


def _iter_gl_route_rows(csv_path: Path) -> Iterator[dict[str, Any]]:
    """Lightweight GL row parser — skips full preview_rows (much faster for backfill)."""
    file_bytes = csv_path.read_bytes()
    headers, rows = load_tabular_rows(file_bytes, csv_path.name, entity="account_history")
    rows = _expand_section_rows(rows, headers)
    effective_mapping = _build_effective_mapping(headers, rows, suggested_mapping(headers))
    account_cache: dict[str, Any] = {}
    split_cache: dict[str, tuple[Any, str | None]] = {}

    def get_account(label: str):
        key = (label or "").strip()
        if not key:
            return None
        if key not in account_cache:
            account_cache[key] = resolve_bank_account(key)
        return account_cache[key]

    def get_split_account(label: str) -> tuple[Any, str | None]:
        key = (label or "").strip()
        if not key:
            return None, None
        if key not in split_cache:
            split_cache[key] = resolve_split_account(key)
        return split_cache[key]

    for row in rows:
        section = row_value(row, effective_mapping, "section_account") or row.get("__section_account__", "")
        entry_date_raw = row_value(row, effective_mapping, "entry_date")
        side, amount_raw = _resolve_amount_and_side(row, effective_mapping)
        tx_type_name = row_value(row, effective_mapping, "transaction_type")
        memo = row_value(row, effective_mapping, "memo")
        name = row_value(row, effective_mapping, "name")
        split_raw = row_value(row, effective_mapping, "split")
        supplier_col = row_value(row, effective_mapping, "supplier")
        customer_col = row_value(row, effective_mapping, "customer")
        num = row_value(row, effective_mapping, "num") or row_value(row, effective_mapping, "number")
        unit_col = row_value(row, effective_mapping, "unit")
        project_col = row_value(row, effective_mapping, "project")

        if _is_gl_section_or_noise_row(
            row=row,
            headers=headers,
            effective_mapping=effective_mapping,
            entry_date_raw=entry_date_raw,
            tx_type_name=tx_type_name,
        ):
            continue
        if _is_footer_or_total_row(
            date_raw=entry_date_raw,
            amount_raw=amount_raw,
            tx_type=tx_type_name,
            memo=memo,
        ):
            continue
        if not entry_date_raw and amount_raw is None and not tx_type_name:
            continue

        entry_date = _parse_date(entry_date_raw)
        bank_account = get_account(section)
        split_account, _ = get_split_account(split_raw) if split_raw else (None, None)

        yield {
            "transaction_type": tx_type_name,
            "bank_account_code": bank_account.code if bank_account else "",
            "bank_account_id": bank_account.id if bank_account else None,
            "entry_date": entry_date.isoformat() if entry_date else entry_date_raw,
            "amount": str(amount_raw) if amount_raw is not None else "",
            "side": side or "",
            "num": num,
            "number": num,
            "split_account_id": split_account.id if split_account else None,
            "split_account_raw": split_raw,
            "entry_name": name,
            "name": name,
            "memo": memo,
            "supplier": supplier_col,
            "customer": customer_col,
            "project": project_col,
            "unit": unit_col,
        }


def _register_side_candidates(route_row: dict[str, Any]) -> list[str]:
    """Try GL side first, then flipped side (Payment/Invoice legs often invert)."""
    side = str(route_row.get("side") or SIDE_DEBIT)
    if side not in {SIDE_DEBIT, SIDE_CREDIT}:
        side = SIDE_DEBIT
    other = SIDE_CREDIT if side == SIDE_DEBIT else SIDE_DEBIT
    return [side, other]


def _register_candidates_for_side(
    *,
    bank_account_id: int,
    entry_date,
    amount: Decimal,
    side: str,
) -> list[BankRegisterEntry]:
    if _register_lookup is not None:
        exact = _register_lookup.get((bank_account_id, entry_date, side, amount), [])
        if exact:
            return list(exact)
        low = amount - _TWO
        high = amount + _TWO
        tolerance: list[BankRegisterEntry] = []
        for key, candidates in _register_lookup.items():
            if (
                key[0] == bank_account_id
                and key[1] == entry_date
                and key[2] == side
                and low <= key[3] <= high
            ):
                tolerance.extend(candidates)
        return tolerance

    exact = list(
        BankRegisterEntry.objects.filter(
            bank_account_id=bank_account_id,
            entry_date=entry_date,
            side=side,
            amount=amount,
        ).order_by("id")
    )
    if exact:
        return exact
    low = amount - _TWO
    high = amount + _TWO
    return list(
        BankRegisterEntry.objects.filter(
            bank_account_id=bank_account_id,
            entry_date=entry_date,
            side=side,
            amount__gte=low,
            amount__lte=high,
        ).order_by("id")
    )


def _pick_register_candidate(candidates: list[BankRegisterEntry], route_row: dict[str, Any]) -> BankRegisterEntry | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    memo_hint = str(route_row.get("memo") or route_row.get("entry_name") or "").strip().lower()
    num_hint = str(route_row.get("num") or route_row.get("number") or "").strip().lower()
    if memo_hint or num_hint:
        for candidate in candidates:
            hay = f"{candidate.memo or ''} {candidate.entry_name or ''} {candidate.ref_number or ''}".lower()
            if memo_hint and (memo_hint[:40] in hay or hay[:40] in memo_hint):
                return candidate
            if num_hint and num_hint in hay:
                return candidate
    return candidates[0]


def _find_register_for_gl_row(route_row: dict[str, Any]) -> BankRegisterEntry | None:
    """Match imported register mirror by bank account, date, amount, side (with tolerance + flip)."""
    bank_account_id = route_row.get("bank_account_id")
    if not bank_account_id:
        return None
    entry_date = _parse_date(str(route_row.get("entry_date") or ""))
    amount = parse_decimal(str(route_row.get("amount") or ""))
    if not entry_date or amount is None:
        return None
    amount = amount.quantize(_TWO)

    for side in _register_side_candidates(route_row):
        candidates = _register_candidates_for_side(
            bank_account_id=int(bank_account_id),
            entry_date=entry_date,
            amount=amount,
            side=side,
        )
        picked = _pick_register_candidate(candidates, route_row)
        if picked:
            return picked

    memo_hint = str(route_row.get("memo") or route_row.get("entry_name") or "").strip().lower()
    if memo_hint:
        if _register_loose_lookup is not None:
            loose = list(_register_loose_lookup.get((int(bank_account_id), entry_date, amount), []))
        else:
            loose = list(
                BankRegisterEntry.objects.filter(
                    bank_account_id=int(bank_account_id),
                    entry_date=entry_date,
                    amount=amount,
                ).order_by("id")
            )
        picked = _pick_register_candidate(loose, route_row)
        if picked:
            return picked
    return None


def _tag_register_project(register: BankRegisterEntry, project, *, dry_run: bool) -> bool:
    """Persist project_id/project_ref/project_raw on register qb_extra for project transaction list."""
    ref_token = resolve_project_ref_token(project)
    extra = dict(register.qb_extra or {})
    already = (
        extra.get("project_id") == project.id
        and str(extra.get("project_ref") or "") == ref_token
        and extra.get("project_raw") == project.name
    )
    if already:
        return False
    if dry_run:
        return True
    merged = merge_qb_extra(
        register.qb_extra,
        {
            "project_id": project.id,
            "project_ref": ref_token,
            "project_raw": project.name,
        },
    )
    BankRegisterEntry.objects.filter(pk=register.pk).update(qb_extra=merged)
    if not (project.external_ref or "").strip() and ref_token and ref_token.isdigit():
        CustomerProject.objects.filter(pk=project.id, external_ref="").update(external_ref=ref_token)
        CustomerProject.objects.filter(pk=project.id, external_ref__isnull=True).update(external_ref=ref_token)
    return True


def _register_document_type(register: BankRegisterEntry) -> tuple[str, int] | tuple[None, None]:
    if not register.source_id:
        return None, None
    doc_type = _REGISTER_SOURCE_TO_DOC.get(register.source_type or "")
    if not doc_type:
        return None, None
    return doc_type, int(register.source_id)


def _apply_project_to_document(
    *,
    document_type: str,
    document_id: int,
    project_id: int,
    customer_id: int | None,
    split_account_id: int | None = None,
    dry_run: bool,
) -> tuple[int, list[str]]:
    """Set project_id on line models for a matched GL document."""
    updated = 0
    conflicts: list[str] = []

    if document_type == "expense":
        lines = list(ExpenseLine.objects.filter(expense_id=document_id))
        for line in lines:
            if line.project_id and line.project_id != project_id:
                conflicts.append(f"expense:{document_id} line {line.id} has project {line.project_id}")
                continue
            if line.project_id == project_id:
                continue
            if not dry_run:
                line.project_id = project_id
                if customer_id and not line.customer_id:
                    line.customer_id = customer_id
                line.save(update_fields=["project_id", "customer_id"])
            updated += 1
        return updated, conflicts

    if document_type == "journal_entry":
        lines = list(JournalEntryLine.objects.filter(journal_entry_id=document_id))
        if split_account_id:
            target_lines = [line for line in lines if line.bank_account_id == split_account_id]
        else:
            target_lines = [line for line in lines if not line.project_id]
        if not target_lines:
            target_lines = [line for line in lines if not line.project_id]
        for line in target_lines:
            if line.project_id and line.project_id != project_id:
                conflicts.append(f"journal:{document_id} line {line.id} has project {line.project_id}")
                continue
            if line.project_id == project_id:
                continue
            if not dry_run:
                line.project_id = project_id
                if customer_id and not line.customer_id:
                    line.customer_id = customer_id
                line.save(update_fields=["project_id", "customer_id"])
            updated += 1
        return updated, conflicts

    if document_type == "bill":
        for model in (BillCategoryLine, BillItemLine):
            lines = list(model.objects.filter(bill_id=document_id))
            for line in lines:
                if line.project_id and line.project_id != project_id:
                    conflicts.append(f"bill:{document_id} line {line.id} has project {line.project_id}")
                    continue
                if line.project_id == project_id:
                    continue
                if not dry_run:
                    line.project_id = project_id
                    if customer_id and hasattr(line, "customer_id") and not line.customer_id:
                        line.customer_id = customer_id
                    line.save(update_fields=["project_id"] + (["customer_id"] if hasattr(line, "customer_id") else []))
                updated += 1
        return updated, conflicts

    return 0, conflicts


def _process_gl_project_row(
    route_row: dict[str, Any],
    project,
    *,
    known_keys,
    doc_index,
    dry_run: bool,
    stats: dict[str, Any],
) -> None:
    """Link project on fingerprint-matched docs and/or register mirrors."""
    line_updates = 0
    conflicts: list[str] = []

    match = find_gl_import_match(route_row, known_keys=known_keys, doc_index=doc_index)
    linkable_doc_types = {"expense", "journal_entry", "bill", "invoice", "invoice_payment"}
    if match and match.document_type in linkable_doc_types:
        stats["matched_documents"] += 1
        if match.document_type in {"expense", "journal_entry", "bill"}:
            updated, row_conflicts = _apply_project_to_document(
                document_type=match.document_type,
                document_id=match.document_id,
                project_id=project.id,
                customer_id=project.customer_id,
                split_account_id=route_row.get("split_account_id"),
                dry_run=dry_run,
            )
            line_updates += updated
            conflicts.extend(row_conflicts)

    register = _find_register_for_gl_row(route_row)
    if register:
        stats["register_rows_matched"] += 1
        if _tag_register_project(register, project, dry_run=dry_run):
            stats["register_rows_tagged"] += 1
        doc_type, doc_id = _register_document_type(register)
        if doc_type in {"expense", "journal_entry", "bill"} and doc_id:
            updated, row_conflicts = _apply_project_to_document(
                document_type=doc_type,
                document_id=doc_id,
                project_id=project.id,
                customer_id=project.customer_id,
                split_account_id=route_row.get("split_account_id"),
                dry_run=dry_run,
            )
            line_updates += updated
            conflicts.extend(row_conflicts)
    elif not match:
        stats["skipped_no_register"] += 1

    if not match and not register:
        stats["skipped_no_document"] += 1
    elif match and match.document_type not in linkable_doc_types:
        stats["skipped_no_match"] += 1

    stats["updated_lines"] += line_updates
    stats["conflicts"].extend(conflicts[:3])


def backfill_project_links_from_gl(
    csv_dir: Path,
    *,
    project_ref: str = "",
    dry_run: bool = True,
    progress=None,
    skip_gl_index: bool = False,
) -> dict[str, Any]:
    """Scan GL CSVs and link project_id / register project tags from Customer/Memo/Name columns."""
    csv_paths = resolve_gl_csv_paths(csv_dir)
    if not csv_paths:
        return {"error": f"No GL CSV files found in {csv_dir}", "updated_lines": 0}

    prefetch_gl_scan_state()
    known_keys, doc_index = prefetch_gl_import_state()
    project_filter = project_ref.strip().lower()
    projects_touched: set[int] = set()
    stats: dict[str, Any] = {
        "files_scanned": 0,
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

    for csv_path in csv_paths:
        stats["files_scanned"] += 1
        if progress:
            progress(f"Scanning {csv_path.name}...")
        for route_row in _iter_gl_route_rows(csv_path):
            stats["rows_scanned"] += 1
            if not _matches_project_filter(route_row, project_filter):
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
        from core.project_gl_index_services import rebuild_project_gl_caches_single_pass

        index_stats = rebuild_project_gl_caches_single_pass(
            csv_dir,
            project_ref=project_ref,
            project_ids=sorted(projects_touched) if projects_touched else None,
            dry_run=dry_run,
            progress=progress,
        )
        if dry_run:
            stats["gl_index_preview"] = index_stats
        else:
            stats["gl_index"] = index_stats

    clear_register_lookup()
    clear_bank_account_cache()

    return stats
