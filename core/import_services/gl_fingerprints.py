"""Fingerprint builders used by the GL all-accounts importer."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any

from core.import_services.base import normalize_header
from core.import_services.gl_transaction_router import qb_gl_memo_marker


def _hash(parts: list[str]) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def build_stable_payload_signature(payload: dict[str, Any]) -> str:
    """Build a stable hash for row-level audit fields only."""
    normalized = [
        str(payload.get("entry_date") or "").strip(),
        normalize_header(str(payload.get("tx_type") or payload.get("transaction_type") or "")),
        str(payload.get("number") or payload.get("num") or "").strip(),
        str(payload.get("amount") or "").strip(),
        " ".join(str(payload.get("description") or payload.get("memo") or "").split()),
        str(payload.get("split") or payload.get("split_account") or "").strip(),
        str(payload.get("distribution_account") or payload.get("section_account") or "").strip(),
    ]
    return _hash(normalized)


def build_raw_row_fingerprint(
    organization_id: int,
    source_file_hash: str,
    sheet_name: str,
    source_row_number: int,
    stable_payload_signature: str,
) -> str:
    """Fingerprint one exact source row in one workbook version."""
    return _hash(
        [
            str(organization_id),
            source_file_hash.strip(),
            sheet_name.strip(),
            str(source_row_number),
            stable_payload_signature.strip(),
        ]
    )


def build_business_event_fingerprint(
    *,
    organization_id: int,
    entry_date: str,
    tx_type: str,
    number: str,
    amount: Decimal | str,
    supplier_id: int | None,
    project_id: int | None,
    primary_account_code: str,
    split_account_code: str,
    memo_hash_prefix: str = "",
) -> str:
    """Fingerprint the business event (document-level dedup key)."""
    amount_decimal = abs(Decimal(str(amount or "0"))).quantize(Decimal("0.01"))
    return _hash(
        [
            str(organization_id),
            str(entry_date).strip(),
            normalize_header(tx_type),
            str(number or "").strip(),
            str(amount_decimal),
            str(supplier_id or ""),
            str(project_id or ""),
            str(primary_account_code or "").strip(),
            str(split_account_code or "").strip(),
            str(memo_hash_prefix or "").strip(),
        ]
    )


def build_business_event_memo_tag(**kwargs: Any) -> str:
    """Return the standard memo marker for business-event dedupe."""
    return qb_gl_memo_marker(build_business_event_fingerprint(**kwargs))
