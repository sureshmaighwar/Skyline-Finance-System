"""Idempotent backfill of missing GL-linked bills and bill payments."""

from __future__ import annotations

import gc
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator

from django.db import transaction

from core.import_services.account_history import preview_rows, suggested_mapping
from core.import_services.base import load_tabular_rows
from core.import_services.gl_transaction_router import (
    build_gl_row_fingerprint_from_row,
    open_bill_identity_key,
    prefetch_gl_import_keys_by_type,
    prefetch_open_bill_identity_keys,
    resolve_supplier,
    route_gl_row,
)

GL_FILE_GLOB = "SkyLine Tours_General Ledger*.csv"
_GL_NAME_PREFIX = "skyline tours_general ledger"
DEFAULT_CACHE_FILENAME = ".gl_backfill_candidates.jsonl"

CANONICAL_GL_FILENAMES = [
    "SkyLine Tours_General Ledger_Jan-June.csv",
    "SkyLine Tours_General Ledger_July-August-2025.csv",
    "SkyLine Tours_General LedgerSeptember 2025.csv",
    "SkyLine Tours_General LedgerOctober 2025.csv",
    "SkyLine Tours_General LedgerNovember 2025.csv",
    "SkyLine Tours_General LedgerDecember 2025.csv",
    "SkyLine Tours_General LedgerApril 1-15.csv",
    "SkyLine Tours_General LedgerApril 16-30.csv",
]

# Chronological slots: canonical filename + compact-name substrings for fuzzy match.
_GL_PERIOD_SLOTS: list[tuple[str, tuple[str, ...]]] = [
    ("SkyLine Tours_General Ledger_Jan-June.csv", ("janjune", "janjun")),
    ("SkyLine Tours_General Ledger_July-August-2025.csv", ("julyaugust", "julaug")),
    ("SkyLine Tours_General LedgerSeptember 2025.csv", ("september", "sep2025")),
    ("SkyLine Tours_General LedgerOctober 2025.csv", ("october", "oct2025")),
    ("SkyLine Tours_General LedgerNovember 2025.csv", ("november", "nov2025")),
    ("SkyLine Tours_General LedgerDecember 2025.csv", ("december", "dec2025")),
    ("SkyLine Tours_General LedgerApril 1-15.csv", ("april115", "april1-15")),
    ("SkyLine Tours_General LedgerApril 16-30.csv", ("april1630", "april16-30")),
]

_COMBINED_JAN_JUNE_RE = re.compile(r"jan(?:uary)?.*june", re.IGNORECASE)
_COMBINED_JAN_JUNE_YEAR_RE = re.compile(r"jan(?:uary)?.*june.*?(\d{4})", re.IGNORECASE)
_MONTHLY_SUBSET_RE = re.compile(
    r"generalledger(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?)(\d{4})(?:csv)?$",
    re.IGNORECASE,
)
_MONTH_NUM_BY_TOKEN: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
}


def default_cache_path(csv_dir: Path) -> Path:
    """Default JSONL cache path for scan → confirm without re-reading GL CSVs."""
    return csv_dir / DEFAULT_CACHE_FILENAME


def _compact_filename(name: str) -> str:
    """Lowercase alphanumeric-only form for fuzzy GL filename matching."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _is_combined_jan_june(name: str) -> bool:
    return bool(_COMBINED_JAN_JUNE_RE.search(name.replace("_", " ")))


def _is_monthly_subset_file(name: str) -> bool:
    """True for single-month GL exports (JAN2026, FEB2026, etc.), not Jan-June combined."""
    if _is_combined_jan_june(name):
        return False
    return bool(_MONTHLY_SUBSET_RE.search(_compact_filename(name)))


def _monthly_file_year_month(name: str) -> tuple[int, int] | None:
    """Return (year, month) for monthly GL filenames like JAN2026 or MARCH.2026csv."""
    compact = _compact_filename(name)
    match = _MONTHLY_SUBSET_RE.search(compact)
    if not match:
        return None
    token = match.group(1).lower()
    year = int(match.group(2))
    month = _MONTH_NUM_BY_TOKEN.get(token)
    if not month:
        return None
    return year, month


def _combined_jan_june_years(name: str) -> set[int]:
    """Years covered by a combined Jan-June export (explicit year or none)."""
    years: set[int] = set()
    for match in _COMBINED_JAN_JUNE_YEAR_RE.finditer(name.replace("_", " ")):
        years.add(int(match.group(1)))
    compact = _compact_filename(name)
    compact_match = re.search(r"jan(?:uary)?june?(\d{4})", compact)
    if compact_match:
        years.add(int(compact_match.group(1)))
    return years


def _monthly_overlaps_combined(monthly_name: str, combined_paths: list[Path]) -> bool:
    """True when a monthly file duplicates months already in a combined Jan-June export."""
    period = _monthly_file_year_month(monthly_name)
    if not period:
        return False
    year, month = period
    if month > 6:
        return False
    for combined in combined_paths:
        covered_years = _combined_jan_june_years(combined.name)
        if not covered_years:
            continue
        if year in covered_years:
            return True
    return False


def _discover_gl_csv_files(csv_dir: Path) -> list[Path]:
    """All General Ledger CSV exports, including typo extensions like MARCH.2026csv."""
    discovered: dict[str, Path] = {}
    for path in csv_dir.glob(GL_FILE_GLOB):
        discovered[path.name.lower()] = path
    for path in csv_dir.iterdir():
        if not path.is_file():
            continue
        lower = path.name.lower()
        if not lower.startswith(_GL_NAME_PREFIX):
            continue
        if lower.endswith(".csv") or _is_monthly_subset_file(path.name) or _is_combined_jan_june(path.name):
            discovered[lower] = path
    return sorted(discovered.values(), key=lambda item: item.name.lower())


def _match_period_file(
    all_files: list[Path],
    canonical: str,
    fuzzy_hints: tuple[str, ...],
    used: set[Path],
) -> Path | None:
    """Pick one file for a chronological GL period slot."""
    for path in all_files:
        if path.name == canonical and path not in used:
            return path
    for path in all_files:
        if path in used:
            continue
        compact = _compact_filename(path.name)
        for hint in fuzzy_hints:
            if hint in compact:
                return path
    return None


def resolve_gl_csv_paths(csv_dir: Path) -> list[Path]:
    """Return GL CSV paths in chronological order without overlapping monthly subsets."""
    all_files = _discover_gl_csv_files(csv_dir)
    if not all_files:
        return []

    used: set[Path] = set()
    resolved: list[Path] = []
    for canonical, fuzzy_hints in _GL_PERIOD_SLOTS:
        match = _match_period_file(all_files, canonical, fuzzy_hints, used)
        if match:
            resolved.append(match)
            used.add(match)

    combined_in_resolved = [path for path in resolved if _is_combined_jan_june(path.name)]

    if resolved:
        for path in all_files:
            if path in used:
                continue
            if not _is_monthly_subset_file(path.name):
                continue
            if _monthly_overlaps_combined(path.name, combined_in_resolved):
                continue
            resolved.append(path)
            used.add(path)
        return resolved

    # Canonical exact names (legacy path when period slots miss).
    canonical_paths = [csv_dir / name for name in CANONICAL_GL_FILENAMES if (csv_dir / name).is_file()]
    if canonical_paths:
        combined_in_resolved = [path for path in canonical_paths if _is_combined_jan_june(path.name)]
        used = set(canonical_paths)
        resolved = list(canonical_paths)
        for path in all_files:
            if path in used:
                continue
            if not _is_monthly_subset_file(path.name):
                continue
            if _monthly_overlaps_combined(path.name, combined_in_resolved):
                continue
            resolved.append(path)
        return resolved

    # Last resort: all GL files minus monthly subset only when same-year Jan-June combined exists.
    combined_files = [path for path in all_files if _is_combined_jan_june(path.name)]
    if combined_files:
        return [
            path
            for path in all_files
            if not _is_monthly_subset_file(path.name) or not _monthly_overlaps_combined(path.name, combined_files)
        ]
    return all_files


def _backfill_options(*, import_filename: str = "General Ledger.csv") -> dict[str, Any]:
    return {
        "create_linked_documents": True,
        "import_ap_sections": True,
        "bank_sections_only": True,
        "skip_duplicates": False,
        "update_existing": False,
        "update_coa_balances": False,
        "strict_balance_check": False,
        "allow_balance_mismatch": True,
        "is_general_ledger": True,
        "import_filename": import_filename,
        "ap_backfill_scan": True,
    }


def _route_row_from_preview(preview_row: dict[str, Any]) -> dict[str, Any]:
    return {
        "transaction_type": preview_row.get("transaction_type"),
        "bank_account_code": preview_row.get("bank_account_code") or preview_row.get("section_account") or "",
        "bank_account_id": preview_row.get("bank_account_id"),
        "section_account": preview_row.get("section_account") or "",
        "entry_date": preview_row.get("entry_date"),
        "amount": preview_row.get("amount"),
        "side": preview_row.get("side"),
        "num": preview_row.get("num") or preview_row.get("number"),
        "number": preview_row.get("number") or preview_row.get("num"),
        "split_account_id": preview_row.get("split_account_id"),
        "split_account_raw": preview_row.get("split_account_raw") or preview_row.get("split"),
        "entry_name": preview_row.get("entry_name") or preview_row.get("name"),
        "memo": preview_row.get("memo"),
        "supplier": preview_row.get("supplier"),
        "customer": preview_row.get("customer"),
        "project": preview_row.get("project"),
        "errors": preview_row.get("errors") or [],
        "idempotency_key": preview_row.get("idempotency_key") or "",
    }


def _gl_ap_already_imported(target: str, key: str, keys_by_type: dict[str, frozenset[str]]) -> bool:
    if not key:
        return False
    if target == "bill":
        return key in keys_by_type.get("bill", frozenset())
    if target == "bill_payment":
        return key in keys_by_type.get("bill_payment", frozenset())
    return False


def _backfill_sort_key(row: dict[str, Any]) -> tuple[str, int, str]:
    """Bills before bill payments on the same date."""
    target = str(row.get("_target") or "")
    target_order = 0 if target == "bill" else 1
    return (str(row.get("entry_date") or ""), target_order, str(row.get("num") or ""))


def _candidate_from_preview_row(
    row: dict[str, Any],
    csv_path: Path,
    keys_by_type: dict[str, frozenset[str]],
    *,
    open_bill_identities: frozenset[str] | None = None,
) -> dict[str, Any] | None:
    target = str(row.get("target_document") or "")
    if target not in {"bill", "bill_payment"}:
        return None
    if row.get("action") != "create":
        return None
    if row.get("errors"):
        return None
    route_row = _route_row_from_preview(row)
    key = str(route_row.get("idempotency_key") or build_gl_row_fingerprint_from_row(route_row))
    route_row["idempotency_key"] = key
    if _gl_ap_already_imported(target, key, keys_by_type):
        return None
    if target == "bill" and open_bill_identities is not None:
        supplier = resolve_supplier(
            str(route_row.get("entry_name") or ""),
            str(route_row.get("supplier") or ""),
        )
        if supplier:
            try:
                entry_date = date.fromisoformat(str(route_row.get("entry_date") or "")[:10])
                amount = Decimal(str(route_row.get("amount") or "0"))
            except (ValueError, InvalidOperation):
                entry_date = None
                amount = Decimal("0")
            if entry_date and amount > 0:
                identity = open_bill_identity_key(supplier_id=supplier.id, bill_date=entry_date, amount=amount)
                if identity in open_bill_identities:
                    return None
    route_row["_source_file"] = csv_path.name
    route_row["_target"] = target
    return route_row


def _scan_single_gl_file(
    csv_path: Path,
    keys_by_type: dict[str, frozenset[str]],
    *,
    open_bill_identities: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Scan one GL file and return missing bill/bill_payment candidates (in-memory)."""
    all_keys = frozenset().union(*keys_by_type.values()) if keys_by_type else frozenset()
    file_bytes = csv_path.read_bytes()
    try:
        headers, rows = load_tabular_rows(file_bytes, csv_path.name, entity="account_history")
        mapping = suggested_mapping(headers)
        batch_options = _backfill_options(import_filename=csv_path.name)
        batch_options["gl_known_keys"] = all_keys
        preview = preview_rows(rows, headers, mapping, batch_options)
        staged = preview.get("parsed_rows") or []
        candidates: list[dict[str, Any]] = []
        for row in staged:
            candidate = _candidate_from_preview_row(
                row,
                csv_path,
                keys_by_type,
                open_bill_identities=open_bill_identities,
            )
            if candidate:
                candidates.append(candidate)
        return candidates
    finally:
        del file_bytes
        gc.collect()


def _write_candidate_line(cache_file, candidate: dict[str, Any]) -> None:
    cache_file.write(json.dumps(candidate, default=str) + "\n")


def _iter_candidates_from_cache(cache_path: Path) -> Iterator[dict[str, Any]]:
    with cache_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            yield json.loads(line)


class _ScanTally:
    __slots__ = ("bills", "bill_payments", "total")

    def __init__(self) -> None:
        self.bills = 0
        self.bill_payments = 0
        self.total = 0

    def add(self, candidate: dict[str, Any]) -> None:
        self.total += 1
        if candidate.get("_target") == "bill":
            self.bills += 1
        elif candidate.get("_target") == "bill_payment":
            self.bill_payments += 1


def _scan_gl_ap_candidates(
    csv_paths: list[Path],
    keys_by_type: dict[str, frozenset[str]],
    *,
    progress: Any | None = None,
    cache_path: Path | None = None,
    retain_in_memory: bool = False,
    open_bill_identities: frozenset[str] | None = None,
) -> tuple[list[dict[str, Any]] | None, _ScanTally, Path | None]:
    """Scan GL files once; optionally spill candidates to JSONL instead of RAM."""
    all_keys = frozenset().union(*keys_by_type.values()) if keys_by_type else frozenset()
    tally = _ScanTally()
    candidates: list[dict[str, Any]] | None = [] if retain_in_memory else None
    cache_handle = None
    written_cache: Path | None = None

    if cache_path is not None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_handle = cache_path.open("w", encoding="utf-8")
        written_cache = cache_path

    try:
        for index, csv_path in enumerate(csv_paths, start=1):
            if progress:
                progress(f"  [{index}/{len(csv_paths)}] Scanning {csv_path.name}...")
            file_bytes = csv_path.read_bytes()
            try:
                headers, rows = load_tabular_rows(file_bytes, csv_path.name, entity="account_history")
                mapping = suggested_mapping(headers)
                batch_options = _backfill_options(import_filename=csv_path.name)
                batch_options["gl_known_keys"] = all_keys
                preview = preview_rows(rows, headers, mapping, batch_options)
                staged = preview.get("parsed_rows") or []
                for row in staged:
                    candidate = _candidate_from_preview_row(
                        row,
                        csv_path,
                        keys_by_type,
                        open_bill_identities=open_bill_identities,
                    )
                    if not candidate:
                        continue
                    tally.add(candidate)
                    if cache_handle is not None:
                        _write_candidate_line(cache_handle, candidate)
                    elif candidates is not None:
                        candidates.append(candidate)
            finally:
                del file_bytes
                del rows
                del preview
                gc.collect()
    finally:
        if cache_handle is not None:
            cache_handle.close()

    if not retain_in_memory:
        candidates = None
    elif candidates is not None:
        candidates.sort(key=_backfill_sort_key)

    return candidates, tally, written_cache


def _classify_skip_reason(message: str | None, *, target: str = "") -> str:
    """Normalize route/backfill skip messages into stable reason codes."""
    msg = (message or "").lower()
    if "no_open_bills" in msg:
        return "no_open_bills"
    if "bill already imported" in msg:
        return "bill_no_exists"
    if "duplicate of transaction list" in msg:
        return "supplier_tx_dedup"
    if "duplicate or zero payment" in msg:
        return "payment_duplicate"
    if "already imported" in msg or "already exists" in msg:
        return "gl_fingerprint_exists"
    if target == "bill_payment" and "duplicate" in msg:
        return "payment_duplicate"
    return "other"


def _skip_sample_row(row: dict[str, Any], message: str | None) -> dict[str, Any]:
    return {
        "file": row.get("_source_file"),
        "target": row.get("_target"),
        "date": row.get("entry_date"),
        "name": row.get("entry_name"),
        "num": row.get("num"),
        "message": message,
    }


def _record_skip(
    stats: dict[str, Any],
    reason: str,
    row: dict[str, Any],
    message: str | None,
) -> None:
    stats["skipped"] += 1
    by_reason: dict[str, int] = stats.setdefault("skipped_by_reason", {})
    by_reason[reason] = by_reason.get(reason, 0) + 1
    samples: dict[str, list[dict[str, Any]]] = stats.setdefault("skip_samples_by_reason", {})
    bucket = samples.setdefault(reason, [])
    if len(bucket) < 10:
        bucket.append(_skip_sample_row(row, message))


def _apply_gl_row(
    row: dict[str, Any],
    user,
    *,
    live_bill_keys: set[str],
    live_payment_keys: set[str],
    deferred_payment: bool = False,
) -> Any:
    """Route one GL candidate inside a DB transaction."""
    key = str(row.get("idempotency_key") or "")
    target = str(row.get("_target") or "")
    if _gl_ap_already_imported(
        target,
        key,
        {"bill": frozenset(live_bill_keys), "bill_payment": frozenset(live_payment_keys)},
    ):
        return None, "gl_fingerprint_exists", "GL fingerprint already imported"

    with transaction.atomic():
        result = route_gl_row(
            row,
            user,
            known_keys=frozenset(live_bill_keys | live_payment_keys),
            update_existing=False,
            skip_duplicates=False,
            deferred_payment_match=deferred_payment,
        )
    return result, None, None


def collect_missing_gl_ap_documents(
    csv_paths: list[Path],
    *,
    known_keys: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Scan GL files and return bill/bill_payment rows not yet in DB."""
    _ = known_keys
    keys_by_type = prefetch_gl_import_keys_by_type()
    open_bill_identities = prefetch_open_bill_identity_keys()
    candidates, _, _ = _scan_gl_ap_candidates(
        csv_paths,
        keys_by_type,
        retain_in_memory=True,
        open_bill_identities=open_bill_identities,
    )
    return candidates or []


def _consume_route_result(
    result: Any,
    row: dict[str, Any],
    stats: dict[str, Any],
    *,
    live_bill_keys: set[str],
    live_payment_keys: set[str],
    creates_done: int,
    progress: Any | None,
) -> tuple[int, str | None]:
    """Apply route result to stats/key sets. Returns (creates_done, defer_reason)."""
    key = str(row.get("idempotency_key") or "")
    target = str(row.get("_target") or "")

    if result.status == "created":
        if key:
            if result.document_type == "bill":
                live_bill_keys.add(key)
            elif result.document_type == "bill_payment":
                live_payment_keys.add(key)
        if result.document_type == "bill":
            stats["bills_created"] += 1
        elif result.document_type == "bill_payment":
            stats["bill_payments_created"] += 1
        creates_done += 1
        if progress and creates_done % 25 == 0:
            progress(
                f"  Progress: {creates_done} created "
                f"({stats['bills_created']} bills, {stats['bill_payments_created']} payments)..."
            )
        return creates_done, None

    if result.status == "skipped":
        reason = _classify_skip_reason(result.message, target=target)
        if reason == "no_open_bills" and target == "bill_payment":
            return creates_done, "no_open_bills"
        _record_skip(stats, reason, row, result.message)
        return creates_done, None

    stats["errors"] += 1
    if len(stats["error_samples"]) < 20:
        stats["error_samples"].append(_skip_sample_row(row, result.message))
    return creates_done, None


def _empty_stats(
    *,
    files_scanned: int,
    file_names: list[str],
    candidates: int,
    limit: int | None,
    cache_path: Path | None = None,
) -> dict[str, Any]:
    return {
        "files_scanned": files_scanned,
        "files_scanned_names": file_names,
        "candidates": candidates,
        "candidates_processed": 0,
        "limit": limit,
        "cache_path": str(cache_path) if cache_path else "",
        "bills_created": 0,
        "bill_payments_created": 0,
        "skipped": 0,
        "skipped_by_reason": {},
        "skip_samples_by_reason": {},
        "payments_deferred_retry": 0,
        "errors": 0,
        "error_samples": [],
    }


def _confirm_candidates(
    candidate_rows: Iterator[dict[str, Any]],
    user,
    stats: dict[str, Any],
    *,
    live_bill_keys: set[str],
    live_payment_keys: set[str],
    limit: int | None,
    progress: Any | None,
) -> None:
    """Two-pass confirm: chronological bills/payments, then deferred payment retry."""
    creates_done = 0
    deferred_payments: list[dict[str, Any]] = []

    chronological_rows: list[dict[str, Any]] = []
    for row in candidate_rows:
        if row.get("_target") in {"bill", "bill_payment"}:
            chronological_rows.append(row)
    chronological_rows.sort(key=_backfill_sort_key)

    if limit is not None and limit > 0:
        chronological_rows = chronological_rows[:limit]

    if progress:
        progress(f"Pass 1/2: chronological {len(chronological_rows)} row(s)...")
    for row in chronological_rows:
        stats["candidates_processed"] = int(stats.get("candidates_processed") or 0) + 1
        result, pre_reason, pre_message = _apply_gl_row(
            row,
            user,
            live_bill_keys=live_bill_keys,
            live_payment_keys=live_payment_keys,
        )
        if pre_reason:
            _record_skip(stats, pre_reason, row, pre_message)
            continue
        creates_done, defer_reason = _consume_route_result(
            result,
            row,
            stats,
            live_bill_keys=live_bill_keys,
            live_payment_keys=live_payment_keys,
            creates_done=creates_done,
            progress=progress,
        )
        if defer_reason == "no_open_bills" and row.get("_target") == "bill_payment":
            deferred_payments.append(row)

    if deferred_payments:
        if progress:
            progress(f"Pass 2/2: retrying {len(deferred_payments)} deferred bill payment(s)...")
        for row in deferred_payments:
            result, pre_reason, pre_message = _apply_gl_row(
                row,
                user,
                live_bill_keys=live_bill_keys,
                live_payment_keys=live_payment_keys,
                deferred_payment=True,
            )
            if pre_reason:
                _record_skip(stats, pre_reason, row, pre_message)
                continue
            if result.status == "created":
                stats["payments_deferred_retry"] += 1
            creates_done, defer_reason = _consume_route_result(
                result,
                row,
                stats,
                live_bill_keys=live_bill_keys,
                live_payment_keys=live_payment_keys,
                creates_done=creates_done,
                progress=progress,
            )
            if defer_reason == "no_open_bills":
                _record_skip(stats, "no_open_bills", row, result.message)


def backfill_gl_ap_documents(
    csv_paths: list[Path],
    user,
    *,
    confirm: bool = False,
    limit: int | None = None,
    progress: Any | None = None,
    cache_path: Path | None = None,
    confirm_from_cache: Path | None = None,
    max_files: int | None = None,
) -> dict[str, Any]:
    """Create missing GL bills and bill payments only (no deletes)."""
    if max_files is not None and max_files > 0:
        csv_paths = csv_paths[:max_files]

    if confirm_from_cache is not None:
        confirm = True

    if progress:
        progress("Loading existing GL fingerprints from database...")
    keys_by_type = prefetch_gl_import_keys_by_type()
    open_bill_identities = prefetch_open_bill_identity_keys()
    bill_keys = keys_by_type.get("bill", frozenset())
    payment_keys = keys_by_type.get("bill_payment", frozenset())
    all_keys = frozenset().union(*keys_by_type.values()) if keys_by_type else frozenset()
    if progress:
        progress(
            f"Found {len(all_keys)} GL-linked documents "
            f"({len(bill_keys)} bills, {len(payment_keys)} bill payments)."
        )

    tally = _ScanTally()
    candidates: list[dict[str, Any]] | None = None
    written_cache: Path | None = None

    if confirm_from_cache is not None:
        if not confirm_from_cache.is_file():
            raise FileNotFoundError(f"Candidate cache not found: {confirm_from_cache}")
        if progress:
            progress(f"Confirming from cache (no GL re-scan): {confirm_from_cache}")
        for row in _iter_candidates_from_cache(confirm_from_cache):
            tally.add(row)
        written_cache = confirm_from_cache
    else:
        if confirm and cache_path is None and csv_paths:
            cache_path = default_cache_path(csv_paths[0].parent)
        spill_to_cache = cache_path is not None or confirm
        retain = not spill_to_cache
        candidates, tally, written_cache = _scan_gl_ap_candidates(
            csv_paths,
            keys_by_type,
            progress=progress,
            cache_path=cache_path if spill_to_cache else None,
            retain_in_memory=retain,
            open_bill_identities=open_bill_identities,
        )
        if written_cache and progress:
            progress(f"Candidate cache written: {written_cache} ({tally.total} row(s))")

    stats = _empty_stats(
        files_scanned=len(csv_paths),
        file_names=[path.name for path in csv_paths],
        candidates=tally.total,
        limit=limit,
        cache_path=written_cache,
    )

    if not confirm:
        stats["dry_run"] = True
        stats["bills_pending"] = tally.bills
        stats["bill_payments_pending"] = tally.bill_payments
        return stats

    live_bill_keys: set[str] = set(bill_keys)
    live_payment_keys: set[str] = set(payment_keys)

    if confirm_from_cache is not None or written_cache is not None:
        source_cache = confirm_from_cache or written_cache
        assert source_cache is not None
        _confirm_candidates(
            _iter_candidates_from_cache(source_cache),
            user,
            stats,
            live_bill_keys=live_bill_keys,
            live_payment_keys=live_payment_keys,
            limit=limit,
            progress=progress,
        )
    elif candidates is not None:
        _confirm_candidates(
            iter(candidates),
            user,
            stats,
            live_bill_keys=live_bill_keys,
            live_payment_keys=live_payment_keys,
            limit=limit,
            progress=progress,
        )
    elif tally.total == 0:
        if progress:
            progress("No missing GL AP candidates to confirm.")
    else:
        raise RuntimeError(
            "GL backfill confirm requires candidate cache or in-memory candidates "
            f"({tally.total} missing row(s) were tallied)."
        )

    stats["dry_run"] = False
    return stats

