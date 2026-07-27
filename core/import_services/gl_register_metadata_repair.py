"""Repair/enrich register rows created by QuickBooks GL workbook imports."""

from __future__ import annotations

from typing import Any

from django.db import transaction

from core.import_services.account_resolve import clear_bank_account_cache, prefetch_bank_accounts, resolve_bank_account, resolve_split_account
from core.import_services.gl_all_accounts_router import preview_workbook_route_target
from core.import_services.gl_transaction_router import find_gl_import_match, prefetch_gl_import_state
from core.models import BankAccount, BankRegisterEntry, ImportRun, RawLedgerRow
from core.register_metadata import register_create_kwargs_from_import_row

_REGISTER_SOURCE_BY_ROUTE_TARGET = {
    "expense": BankRegisterEntry.SOURCE_EXPENSE,
    "journal_entry": BankRegisterEntry.SOURCE_JOURNAL,
    "bill": BankRegisterEntry.SOURCE_BILL,
    "vendor_credit": BankRegisterEntry.SOURCE_BILL,
    "bill_payment": BankRegisterEntry.SOURCE_BILL_PAYMENT,
    "invoice": BankRegisterEntry.SOURCE_INVOICE,
    "invoice_payment": BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
    "transfer": BankRegisterEntry.SOURCE_TRANSFER,
}


def _resolve_contra_account(
    payload: dict[str, Any],
    primary_account: BankAccount | None,
    cache: dict[tuple[str, int | None], BankAccount | None] | None = None,
) -> BankAccount | None:
    primary_id = primary_account.id if primary_account else None
    for label in (
        payload.get("Split") or "",
        payload.get("Distribution Account") or "",
        payload.get("Account") or "",
    ):
        text = str(label or "").strip()
        if not text:
            continue
        cache_key = (text.lower(), primary_id)
        if cache is not None and cache_key in cache:
            cached = cache[cache_key]
            if cached is not None:
                return cached
            continue
        account, _warning = resolve_split_account(text)
        if not account:
            account = resolve_bank_account(text)
        if account and account.id != primary_id:
            if cache is not None:
                cache[cache_key] = account
            return account
        if cache is not None:
            cache[cache_key] = None
    return None


def _build_route_row(row: RawLedgerRow, register: BankRegisterEntry, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "transaction_type": payload.get("Transaction Type") or row.transaction_type or "",
        "bank_account_id": register.bank_account_id,
        "bank_account_code": register.bank_account.code if register.bank_account_id else "",
        "section_account": row.source_sheet_name or "",
        "entry_date": register.entry_date.isoformat(),
        "amount": str(register.amount),
        "side": register.side,
        "num": payload.get("Num") or "",
        "number": payload.get("Num") or "",
        "entry_name": payload.get("Name") or register.entry_name or "",
        "name": payload.get("Name") or register.entry_name or "",
        "memo": payload.get("Memo/Description") or register.memo or "",
        "split_account_raw": payload.get("Split") or "",
        "distribution_account": payload.get("Distribution Account") or "",
        "customer": payload.get("Customer") or "",
        "supplier": payload.get("Supplier") or "",
        "project": payload.get("Customer") or "",
        "product_service": payload.get("Product/Service") or "",
        "raw_row_fingerprint": row.raw_row_fingerprint or register.raw_row_fingerprint or "",
    }


def _apply_register_updates(
    *,
    register: BankRegisterEntry,
    route_row: dict[str, Any],
    source_type: str,
    source_id: int | None,
) -> list[str]:
    changed: list[str] = []
    if source_type and register.source_type != source_type:
        register.source_type = source_type
        changed.append("source_type")
    if source_id and register.source_id != source_id:
        register.source_id = source_id
        changed.append("source_id")

    chart_account = _resolve_contra_account(
        {
            "Split": route_row.get("split_account_raw") or "",
            "Distribution Account": route_row.get("distribution_account") or "",
            "Account": "",
        },
        register.bank_account,
    )
    if chart_account and register.chart_account_id != chart_account.id:
        register.chart_account = chart_account
        changed.append("chart_account")

    meta_kwargs = register_create_kwargs_from_import_row(route_row)
    if meta_kwargs.get("ref_number") and register.ref_number != meta_kwargs["ref_number"]:
        register.ref_number = meta_kwargs["ref_number"]
        changed.append("ref_number")
    if meta_kwargs.get("unit_label") and register.unit_label != meta_kwargs["unit_label"]:
        register.unit_label = meta_kwargs["unit_label"]
        changed.append("unit_label")
    if meta_kwargs.get("qb_extra"):
        current_extra = dict(register.qb_extra or {})
        next_extra = {**current_extra, **meta_kwargs["qb_extra"]}
        if next_extra != current_extra:
            register.qb_extra = next_extra
            changed.append("qb_extra")

    if changed:
        register.save(update_fields=sorted(set(changed)))
    return changed


def repair_gl_register_import_metadata(
    *,
    import_run_id: int | None = None,
    confirm: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    """Fill missing source/chart/project metadata on GL-import register rows.

    This is safe to run after old imports. In dry-run mode it only counts rows
    that would change.
    """
    raw_qs = RawLedgerRow.objects.select_related("import_run").order_by("id")
    register_qs = BankRegisterEntry.objects.select_related("bank_account").filter(
        import_run_id__isnull=False,
        raw_row_fingerprint__isnull=False,
    )
    if import_run_id is not None:
        if not ImportRun.objects.filter(pk=import_run_id).exists():
            raise ValueError(f"ImportRun {import_run_id} not found.")
        raw_qs = raw_qs.filter(import_run_id=import_run_id)
        register_qs = register_qs.filter(import_run_id=import_run_id)

    prefetch_bank_accounts()
    try:
        register_by_fp = {row.raw_row_fingerprint: row for row in register_qs}
        known_keys, doc_index = prefetch_gl_import_state()

        scanned = matched_registers = would_update = updated = linked_documents = 0
        source_type_updates: dict[str, int] = {}
        changed_fields: dict[str, int] = {}
        samples: list[dict[str, Any]] = []
        contra_cache: dict[tuple[str, int | None], BankAccount | None] = {}

        iterator = raw_qs.iterator(chunk_size=1000)
        for row in iterator:
            if limit is not None and scanned >= limit:
                break
            scanned += 1
            register = register_by_fp.get(row.raw_row_fingerprint)
            if not register:
                continue
            matched_registers += 1
            payload = row.raw_payload or {}
            route_row = _build_route_row(row, register, payload)
            target = preview_workbook_route_target(route_row, register.bank_account)
            source_type = _REGISTER_SOURCE_BY_ROUTE_TARGET.get(target, register.source_type)
            source_id: int | None = None

            match = find_gl_import_match(route_row, known_keys=known_keys, doc_index=doc_index)
            if match:
                source_type = _REGISTER_SOURCE_BY_ROUTE_TARGET.get(match.document_type, source_type)
                source_id = match.document_id

            planned_fields: list[str] = []
            if source_type and register.source_type != source_type:
                planned_fields.append("source_type")
            if source_id and register.source_id != source_id:
                planned_fields.append("source_id")
            chart_account = _resolve_contra_account(payload, register.bank_account, contra_cache)
            if chart_account and register.chart_account_id != chart_account.id:
                planned_fields.append("chart_account")
            meta_kwargs = register_create_kwargs_from_import_row(route_row)
            if meta_kwargs.get("ref_number") and register.ref_number != meta_kwargs["ref_number"]:
                planned_fields.append("ref_number")
            if meta_kwargs.get("unit_label") and register.unit_label != meta_kwargs["unit_label"]:
                planned_fields.append("unit_label")
            if meta_kwargs.get("qb_extra"):
                current_extra = dict(register.qb_extra or {})
                next_extra = {**current_extra, **meta_kwargs["qb_extra"]}
                if next_extra != current_extra:
                    planned_fields.append("qb_extra")

            if not planned_fields:
                continue
            would_update += 1
            source_type_updates[source_type] = source_type_updates.get(source_type, 0) + 1
            for field in planned_fields:
                changed_fields[field] = changed_fields.get(field, 0) + 1
            if source_id:
                linked_documents += 1
            if len(samples) < 20:
                samples.append(
                    {
                        "register_id": register.id,
                        "raw_row_id": row.id,
                        "transaction_type": route_row["transaction_type"],
                        "target": target,
                        "source_type": source_type,
                        "source_id": source_id,
                        "fields": sorted(set(planned_fields)),
                    }
                )
            if confirm:
                with transaction.atomic():
                    changed = _apply_register_updates(
                        register=register,
                        route_row=route_row,
                        source_type=source_type,
                        source_id=source_id,
                    )
                if changed:
                    updated += 1
    finally:
        clear_bank_account_cache()

    return {
        "dry_run": not confirm,
        "import_run_id": import_run_id,
        "raw_rows_scanned": scanned,
        "matched_register_rows": matched_registers,
        "would_update": would_update,
        "updated": updated,
        "linked_documents": linked_documents,
        "source_type_updates": source_type_updates,
        "changed_fields": changed_fields,
        "samples": samples,
    }
