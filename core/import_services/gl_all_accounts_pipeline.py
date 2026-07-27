"""GL all-accounts importer core pipeline.

BankRegisterEntry semantics (register-semantics-audit):
  Despite the name, BankRegisterEntry is the generic per-account ledger history table
  for every COA account (cash, bank, AP, AR, expense, equity, income) — not bank-only.
  FK bank_account -> BankAccount; source_type spans manual, journal, expense, bill_payment,
  invoice_payment, transfer. The importer creates one register row per GL source row;
  live bank_balance on the COA list is register activity only (reference_balance is QB static).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core.console_safe import console_safe

from core.import_services.account_resolve import clear_bank_account_cache, prefetch_bank_accounts, resolve_bank_account, resolve_split_account
from core.import_services.gl_all_accounts_router import preview_workbook_route_target, route_gl_row
from core.import_services.gl_fingerprints import (
    build_business_event_fingerprint,
    build_raw_row_fingerprint,
    build_stable_payload_signature,
)
from core.import_services.gl_transaction_router import prefetch_gl_import_state, prefetch_suppliers, resolve_supplier
from core.import_services.gl_workbook_parser import compute_source_file_hash, iter_workbook_rows
from core.import_services.gl_workbook_reconcile import reconcile_import_run
from core.import_services.qb_label_maps import qb_transaction_kind
from core.models import BankAccount, BankRegisterEntry, BankTransactionType, ImportRun, ImportRunAuditEvent, RawLedgerRow
from core.register_metadata import register_create_kwargs_from_import_row

BATCH_SIZE = 500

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


@dataclass(frozen=True)
class GlImportStopGoPolicy:
    count_mismatch_halt_pct: Decimal
    max_quarantine_pct: Decimal
    fatal_always_halt: tuple[str, ...]

    @classmethod
    def from_settings(cls, overrides: dict[str, Any] | None = None) -> "GlImportStopGoPolicy":
        data = overrides or {}
        return cls(
            count_mismatch_halt_pct=Decimal(
                str(data.get("halt_pct", getattr(settings, "GL_IMPORT_COUNT_MISMATCH_HALT_PCT", 1.0)))
            ),
            max_quarantine_pct=Decimal(
                str(data.get("max_quarantine_pct", getattr(settings, "GL_IMPORT_MAX_QUARANTINE_PCT", 50.0)))
            ),
            fatal_always_halt=tuple(data.get("fatal_always_halt", getattr(settings, "GL_IMPORT_FATAL_ALWAYS_HALT", ()))),
        )


class GlImportProgress:
    """Console + checkpoint progress for long GL imports."""

    def __init__(
        self,
        import_run: ImportRun,
        *,
        callback: Callable[[str], None] | None = None,
        progress_every: int = BATCH_SIZE,
    ) -> None:
        self.import_run = import_run
        self.callback = callback
        self.progress_every = max(int(progress_every or BATCH_SIZE), 1)
        self._stage = ""
        self._stage_count = 0

    def emit(self, message: str) -> None:
        if self.callback:
            self.callback(console_safe(message))

    def stage_start(self, stage: str, *, detail: str = "") -> None:
        self._stage = stage
        self._stage_count = 0
        suffix = f" — {detail}" if detail else ""
        self.emit(f"{stage}{suffix}")
        self._save_checkpoint(stage=stage, processed=0)

    def tick(self, count: int = 1) -> None:
        self._stage_count += count
        if self._stage_count % self.progress_every != 0:
            return
        self.emit(f"  {self._stage}: {self._stage_count} rows processed...")
        self._save_checkpoint(stage=self._stage, processed=self._stage_count)

    def stage_done(self, *, extra: str = "") -> None:
        suffix = f" ({extra})" if extra else ""
        self.emit(f"  {self._stage} complete — {self._stage_count} rows{suffix}")
        self._save_checkpoint(stage=self._stage, processed=self._stage_count, done=True)

    def _save_checkpoint(self, *, stage: str, processed: int, done: bool = False) -> None:
        checkpoint = dict(self.import_run.checkpoint or {})
        checkpoint.update(
            {
                "stage": stage,
                "processed": processed,
                "done": done,
                "updated_at": timezone.now().isoformat(),
            }
        )
        self.import_run.checkpoint = checkpoint
        self.import_run.save(update_fields=["checkpoint", "updated_at"])


def _parse_date(raw: str) -> date | None:
    value = (raw or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _signed_amount(raw: str) -> tuple[str, Decimal]:
    amount = Decimal(str(raw or "0")).quantize(Decimal("0.01"))
    if amount >= 0:
        return "debit", amount
    return "credit", abs(amount)


class GlAllAccountsPipeline:
    """Single importer implementation used by command and API subprocess."""

    def __init__(
        self,
        *,
        import_run: ImportRun,
        workbook_path: str | Path,
        user,
        organization_id: int,
        mode: str,
        sheet_limit: int | None = None,
        override_lock_date: bool = False,
        stop_go_overrides: dict[str, Any] | None = None,
        progress_callback: Callable[[str], None] | None = None,
        progress_every: int = BATCH_SIZE,
        routing_only: bool = False,
    ) -> None:
        self.import_run = import_run
        self.workbook_path = Path(workbook_path)
        self.user = user
        self.organization_id = organization_id
        self.mode = mode
        self.sheet_limit = sheet_limit
        self.override_lock_date = override_lock_date
        self.routing_only = routing_only
        self.policy = GlImportStopGoPolicy.from_settings(stop_go_overrides)
        self.quarantine_count = 0
        self.staged_count = 0
        self._contra_account_cache: dict[tuple[str, int | None], BankAccount | None] = {}
        self.progress = GlImportProgress(
            import_run,
            callback=progress_callback,
            progress_every=progress_every,
        )

    def _audit(self, event_type: str, *, message: str = "", payload: dict[str, Any] | None = None) -> None:
        ImportRunAuditEvent.objects.create(
            import_run=self.import_run,
            organization_id=self.organization_id,
            event_type=event_type,
            message=message,
            payload=payload or {},
            created_by=self.user,
        )

    def _resolve_primary_account(self, payload: dict[str, str]):
        for label in (
            payload.get("Distribution Account") or "",
            payload.get("Account") or "",
            payload.get("Split") or "",
        ):
            account = resolve_bank_account(label)
            if account:
                return account
        return None

    def _resolve_contra_account(self, payload: dict[str, str], primary_account: BankAccount | None) -> BankAccount | None:
        """Resolve the opposite/category account from the QB row.

        A GL all-accounts row normally stores the posting account in Distribution
        Account/Account and the other side in Split. Reports need that split kept
        on the register row; otherwise scoped P&L filters can only see the cash
        account and imported rows look like orphan manual activity.
        """
        primary_id = primary_account.id if primary_account else None
        for label in (
            payload.get("Split") or "",
            payload.get("Distribution Account") or "",
            payload.get("Account") or "",
        ):
            text = (label or "").strip()
            if not text:
                continue
            cache_key = (text.lower(), primary_id)
            if cache_key in self._contra_account_cache:
                cached = self._contra_account_cache[cache_key]
                if cached is not None:
                    return cached
                continue
            account, _warning = resolve_split_account(text)
            if not account:
                account = resolve_bank_account(text)
            if account and account.id != primary_id:
                self._contra_account_cache[cache_key] = account
                return account
            self._contra_account_cache[cache_key] = None
        return None

    def _metadata_row(
        self,
        row: RawLedgerRow,
        payload: dict[str, Any],
        *,
        register_account: BankAccount | None,
        entry_date: date | None,
        side: str,
        amount: Decimal,
    ) -> dict[str, Any]:
        return {
            "transaction_type": payload.get("Transaction Type") or "",
            "bank_account_id": register_account.id if register_account else None,
            "bank_account_code": register_account.code if register_account else "",
            "section_account": row.source_sheet_name or "",
            "entry_date": entry_date.isoformat() if entry_date else "",
            "amount": str(amount),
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
            "product_service": payload.get("Product/Service") or "",
            "raw_row_fingerprint": row.raw_row_fingerprint or "",
        }

    def _initial_source_type_for_row(
        self,
        metadata_row: dict[str, Any],
        register_account: BankAccount | None,
    ) -> str:
        target = preview_workbook_route_target(metadata_row, register_account)
        return _REGISTER_SOURCE_BY_ROUTE_TARGET.get(target, BankRegisterEntry.SOURCE_MANUAL)

    def _sync_register_route_metadata(
        self,
        register: BankRegisterEntry,
        route_row: dict[str, Any],
        result,
    ) -> None:
        """Link the staged register row to the document created by Stage 3."""
        source_type = _REGISTER_SOURCE_BY_ROUTE_TARGET.get(str(result.document_type or ""))
        if not source_type:
            return

        update_fields: list[str] = []
        if register.source_type != source_type:
            register.source_type = source_type
            update_fields.append("source_type")
        if result.document_id and register.source_id != int(result.document_id):
            register.source_id = int(result.document_id)
            update_fields.append("source_id")

        chart_account = self._resolve_contra_account(
            {
                "Split": str(route_row.get("split_account_raw") or ""),
                "Distribution Account": str(route_row.get("distribution_account") or ""),
                "Account": "",
            },
            register.bank_account,
        )
        if chart_account and register.chart_account_id != chart_account.id:
            register.chart_account = chart_account
            update_fields.append("chart_account")

        meta_kwargs = register_create_kwargs_from_import_row(route_row)
        if meta_kwargs.get("ref_number") and register.ref_number != meta_kwargs["ref_number"]:
            register.ref_number = meta_kwargs["ref_number"]
            update_fields.append("ref_number")
        if meta_kwargs.get("unit_label") and register.unit_label != meta_kwargs["unit_label"]:
            register.unit_label = meta_kwargs["unit_label"]
            update_fields.append("unit_label")
        if meta_kwargs.get("qb_extra"):
            current_extra = dict(register.qb_extra or {})
            next_extra = {**current_extra, **meta_kwargs["qb_extra"]}
            if next_extra != current_extra:
                register.qb_extra = next_extra
                update_fields.append("qb_extra")

        if update_fields:
            register.save(update_fields=sorted(set(update_fields)))

    def _quarantine_row(self, row: RawLedgerRow, reason: str, detail: str = "") -> None:
        row.parse_status = RawLedgerRow.STATUS_QUARANTINED
        row.quarantine_reason = reason
        row.route_status = "quarantined"
        row.route_message = detail
        row.save(update_fields=["parse_status", "quarantine_reason", "route_status", "route_message"])
        self.quarantine_count += 1

    def reset_quarantined_for_reroute(self) -> int:
        """Reset quarantined rows to registered so Stage 3 can retry document routing."""
        return RawLedgerRow.objects.filter(
            import_run=self.import_run,
            parse_status=RawLedgerRow.STATUS_QUARANTINED,
        ).update(
            parse_status=RawLedgerRow.STATUS_REGISTERED,
            quarantine_reason="",
            route_status="",
            route_message="",
        )

    def _build_route_row(self, row: RawLedgerRow, register: BankRegisterEntry, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "transaction_type": payload.get("Transaction Type") or "",
            "bank_account_id": register.bank_account_id,
            "bank_account_code": register.bank_account.code if register.bank_account_id else "",
            "section_account": row.source_sheet_name or "",
            "entry_date": register.entry_date.isoformat(),
            "amount": str(register.amount),
            "side": register.side,
            "num": payload.get("Num") or "",
            "number": payload.get("Num") or "",
            "entry_name": payload.get("Name") or "",
            "memo": payload.get("Memo/Description") or "",
            "split_account_raw": payload.get("Split") or "",
            "distribution_account": payload.get("Distribution Account") or "",
            "customer": payload.get("Customer") or "",
            "supplier": payload.get("Supplier") or "",
            "project": payload.get("Customer") or "",
        }

    @staticmethod
    def _route_pass_order(target: str) -> int:
        order = {
            "bill": 0,
            "vendor_credit": 0,
            "invoice": 1,
            "expense": 2,
            "journal_entry": 3,
            "transfer": 4,
            "bill_payment": 5,
            "invoice_payment": 6,
        }
        return order.get(target, 9)

    def _route_sort_key(self, row: RawLedgerRow, target: str) -> tuple[str, int, int]:
        entry = row.entry_date.isoformat() if row.entry_date else ""
        return (entry, self._route_pass_order(target), row.id)

    def _apply_route_result(self, row: RawLedgerRow, result, batch_rows: list[RawLedgerRow]) -> str | None:
        if result.status == "error":
            self._quarantine_row(row, "DOC_CREATE_FAILED", result.message or "")
            return None
        row.parse_status = RawLedgerRow.STATUS_ROUTED
        row.route_status = result.status
        row.route_message = result.message or ""
        batch_rows.append(row)
        message = (result.message or "").lower()
        if result.status == "skipped" and "no_open_bills" in message:
            return "defer_bill_payment"
        if result.status == "skipped" and "no_open_invoices" in message:
            return "defer_invoice_payment"
        return None

    def _prefetch_lookups(self) -> None:
        account_count = prefetch_bank_accounts()
        supplier_count = prefetch_suppliers()
        self.progress.emit(f"Prefetched {account_count} COA accounts, {supplier_count} suppliers.")

    def stage_rows(self, source_hash: str) -> None:
        self.progress.stage_start("Stage 1/3: staging raw rows")
        batch: list[RawLedgerRow] = []
        pending_updates: list[RawLedgerRow] = []

        def flush_batch() -> None:
            nonlocal batch, pending_updates
            if not batch and not pending_updates:
                return
            with transaction.atomic():
                if batch:
                    RawLedgerRow.objects.bulk_create(batch, ignore_conflicts=True)
                    self.staged_count += len(batch)
                for row in pending_updates:
                    row.save(
                        update_fields=[
                            "entry_date",
                            "transaction_type",
                            "amount",
                            "business_event_fingerprint",
                        ]
                    )
            batch = []
            pending_updates = []

        for parsed in iter_workbook_rows(self.workbook_path, sheet_limit=self.sheet_limit):
            payload = dict(parsed.raw_payload)
            payload_sig = build_stable_payload_signature(
                {
                    "entry_date": payload.get("Date"),
                    "tx_type": payload.get("Transaction Type"),
                    "number": payload.get("Num"),
                    "amount": payload.get("Amount"),
                    "description": payload.get("Memo/Description"),
                    "split": payload.get("Split"),
                    "distribution_account": payload.get("Distribution Account"),
                }
            )
            raw_fp = build_raw_row_fingerprint(
                self.organization_id,
                source_hash,
                parsed.sheet_name,
                parsed.source_row_number,
                payload_sig,
            )
            existing = RawLedgerRow.objects.filter(
                organization_id=self.organization_id,
                raw_row_fingerprint=raw_fp,
            ).first()
            if existing:
                if existing.import_run_id != self.import_run.id:
                    existing.import_run = self.import_run
                    existing.save(update_fields=["import_run", "updated_at"])
                self.progress.tick()
                continue

            entry_date = _parse_date(payload.get("Date") or "")
            supplier = resolve_supplier(payload.get("Name") or "", payload.get("Supplier") or "")
            project = None
            try:
                from core.project_services import resolve_project_from_gl

                project = resolve_project_from_gl(
                    name=payload.get("Name") or "",
                    customer_col=payload.get("Customer") or "",
                    memo=payload.get("Memo/Description") or "",
                    project_col=payload.get("Customer") or "",
                    unit_col="",
                )
            except Exception:
                project = None

            row = RawLedgerRow(
                import_run=self.import_run,
                organization_id=self.organization_id,
                source_sheet_name=parsed.sheet_name,
                source_row_number=parsed.source_row_number,
                raw_payload=payload,
                raw_row_fingerprint=raw_fp,
                entry_date=entry_date,
                transaction_type=(payload.get("Transaction Type") or "")[:100],
                amount=Decimal(str(payload.get("Amount") or "0")).quantize(Decimal("0.01")),
                business_event_fingerprint=build_business_event_fingerprint(
                organization_id=self.organization_id,
                entry_date=entry_date.isoformat() if entry_date else "",
                tx_type=payload.get("Transaction Type") or "",
                number=payload.get("Num") or "",
                amount=payload.get("Amount") or "0",
                    supplier_id=supplier.id if supplier else None,
                    project_id=project.id if project else None,
                primary_account_code=(payload.get("Distribution Account") or "").split(" ")[0],
                split_account_code=(payload.get("Split") or "").split(" ")[0],
                ),
            )
            batch.append(row)
            if len(batch) >= BATCH_SIZE:
                flush_batch()
            self.progress.tick()

        flush_batch()
        self.progress.stage_done(extra=f"{self.staged_count} new rows staged")

    def create_register_rows(self) -> None:
        self.progress.stage_start("Stage 2/3: creating register entries")
        lock_date = _parse_date(str(getattr(settings, "GL_IMPORT_LOCK_DATE", "")))
        tx_type_cache: dict[str, BankTransactionType] = {}
        created_count = 0
        batch_registers: list[BankRegisterEntry] = []
        batch_row_ids: list[int] = []

        def flush_registers() -> None:
            nonlocal batch_registers, batch_row_ids, created_count
            if not batch_registers:
                return
            with transaction.atomic():
                BankRegisterEntry.objects.bulk_create(batch_registers, ignore_conflicts=True)
                RawLedgerRow.objects.filter(id__in=batch_row_ids).update(parse_status=RawLedgerRow.STATUS_REGISTERED)
            created_count += len(batch_registers)
            batch_registers = []
            batch_row_ids = []

        rows_qs = (
            RawLedgerRow.objects.filter(import_run=self.import_run)
            .exclude(parse_status=RawLedgerRow.STATUS_QUARANTINED)
            .exclude(parse_status=RawLedgerRow.STATUS_REGISTERED)
            .exclude(parse_status=RawLedgerRow.STATUS_ROUTED)
            .order_by("id")
        )
        for row in rows_qs.iterator(chunk_size=BATCH_SIZE):
            payload = row.raw_payload or {}
            account = self._resolve_primary_account(payload)
            if not account:
                self._quarantine_row(row, "UNRESOLVED_ACCOUNT_AMBIGUOUS")
                self.progress.tick()
                continue
            entry_date = _parse_date(payload.get("Date") or "")
            if not entry_date:
                self._quarantine_row(row, "INVALID_DATE")
                self.progress.tick()
                continue
            if not account.currency_id:
                self._quarantine_row(row, "UNKNOWN_CURRENCY")
                self.progress.tick()
                continue

            tx_name = (payload.get("Transaction Type") or "Other").strip()[:100] or "Other"
            tx_type = tx_type_cache.get(tx_name)
            if tx_type is None:
                tx_type, _ = BankTransactionType.objects.get_or_create(
                    name=tx_name,
                    defaults={"kind": qb_transaction_kind(tx_name)},
                )
                tx_type_cache[tx_name] = tx_type

            side, amount = _signed_amount(payload.get("Amount") or "0")
            chart_account = self._resolve_contra_account(payload, account)
            metadata_row = self._metadata_row(
                row,
                payload,
                register_account=account,
                entry_date=entry_date,
                side=side,
                amount=amount,
            )
            source_type = self._initial_source_type_for_row(metadata_row, account)
            meta_kwargs = register_create_kwargs_from_import_row(metadata_row)
            affects_balance = not (
                self.mode == ImportRun.MODE_INCREMENTAL
                and lock_date
                and entry_date <= lock_date
                and not self.override_lock_date
            )
            batch_registers.append(
                BankRegisterEntry(
                import_run=self.import_run,
                    bank_account=account,
                    entry_date=entry_date,
                    transaction_type=tx_type,
                    entry_name=(payload.get("Name") or "")[:500],
                    memo=(payload.get("Memo/Description") or "")[:5000],
                    chart_account=chart_account,
                    side=side,
                    amount=amount,
                    source_type=source_type,
                    source_sheet_name=row.source_sheet_name,
                    source_row_number=row.source_row_number,
                    affects_balance=affects_balance,
                    created_by=self.user,
                    **meta_kwargs,
                )
            )
            batch_row_ids.append(row.id)
            if len(batch_registers) >= BATCH_SIZE:
                flush_registers()
            self.progress.tick()

        flush_registers()
        self.progress.stage_done(extra=f"{created_count} register rows created")

    def route_documents(self) -> None:
        self.progress.stage_start("Stage 3/3: routing documents")
        known_keys, doc_index = prefetch_gl_import_state()
        from core.supplier_foreign_document_services import build_supplier_foreign_index, default_fx_workbook_path

        fx_path = default_fx_workbook_path()
        supplier_fx_index = build_supplier_foreign_index(fx_path, self.workbook_path) if fx_path.exists() else None
        register_by_fp = {
            row.raw_row_fingerprint: row
            for row in BankRegisterEntry.objects.filter(import_run=self.import_run).select_related("bank_account")
        }
        routed_count = 0
        batch_rows: list[RawLedgerRow] = []

        def flush_routes() -> None:
            nonlocal batch_rows, routed_count
            if not batch_rows:
                return
            with transaction.atomic():
                for row in batch_rows:
                    row.save(update_fields=["parse_status", "route_status", "route_message"])
            routed_count += len(batch_rows)
            batch_rows = []

        def route_one(row: RawLedgerRow, route_row: dict[str, Any], *, deferred_payment_match: bool = False) -> str | None:
            with transaction.atomic():
                result = route_gl_row(
                    route_row,
                    self.user,
                    known_keys=known_keys,
                    doc_index=doc_index,
                    post_register=False,
                    skip_duplicates=True,
                    update_existing=False,
                    deferred_payment_match=deferred_payment_match,
                    supplier_fx_index=supplier_fx_index,
                )
                register = register_by_fp.get(row.raw_row_fingerprint)
                if register and result.status in {"created", "updated"}:
                    self._sync_register_route_metadata(register, route_row, result)
                defer_kind = self._apply_route_result(row, result, batch_rows)
            if len(batch_rows) >= BATCH_SIZE:
                flush_routes()
            self.progress.tick()
            return defer_kind

        pending: list[tuple[RawLedgerRow, dict[str, Any], str]] = []
        rows_qs = RawLedgerRow.objects.filter(
                import_run=self.import_run,
            parse_status=RawLedgerRow.STATUS_REGISTERED,
        ).order_by("id")
        for row in rows_qs.iterator(chunk_size=BATCH_SIZE):
            register = register_by_fp.get(row.raw_row_fingerprint)
            if not register:
                self.progress.tick()
                continue
            payload = row.raw_payload or {}
            route_row = self._build_route_row(row, register, payload)
            target = preview_workbook_route_target(route_row, register.bank_account)
            pending.append((row, route_row, target))

        primary_targets = frozenset({"bill", "vendor_credit", "invoice", "expense", "journal_entry", "transfer"})
        primary_rows = [(row, route_row, target) for row, route_row, target in pending if target in primary_targets]
        bill_payment_rows = [(row, route_row, target) for row, route_row, target in pending if target == "bill_payment"]
        invoice_payment_rows = [
            (row, route_row, target) for row, route_row, target in pending if target == "invoice_payment"
        ]
        skip_rows = [(row, route_row, target) for row, route_row, target in pending if target == "skip"]
        other_rows = [
            (row, route_row, target)
            for row, route_row, target in pending
            if target not in primary_targets and target not in {"bill_payment", "invoice_payment", "skip"}
        ]

        primary_rows.sort(key=lambda item: self._route_sort_key(item[0], item[2]))
        bill_payment_rows.sort(key=lambda item: self._route_sort_key(item[0], "bill_payment"))
        invoice_payment_rows.sort(key=lambda item: self._route_sort_key(item[0], "invoice_payment"))
        other_rows.sort(key=lambda item: self._route_sort_key(item[0], item[2]))

        deferred_bill_payments: list[tuple[RawLedgerRow, dict[str, Any]]] = []
        deferred_invoice_payments: list[tuple[RawLedgerRow, dict[str, Any]]] = []

        for row, route_row, _target in primary_rows + other_rows:
            route_one(row, route_row)

        for row, route_row, _target in bill_payment_rows:
            defer_kind = route_one(row, route_row)
            if defer_kind == "defer_bill_payment":
                deferred_bill_payments.append((row, route_row))

        for row, route_row in deferred_bill_payments:
            route_one(row, route_row, deferred_payment_match=True)

        for row, route_row, _target in invoice_payment_rows:
            defer_kind = route_one(row, route_row)
            if defer_kind == "defer_invoice_payment":
                deferred_invoice_payments.append((row, route_row))

        for row, route_row in deferred_invoice_payments:
            route_one(row, route_row, deferred_payment_match=True)

        for row, route_row, _target in skip_rows:
            route_one(row, route_row)

        flush_routes()
        self.progress.stage_done(extra=f"{routed_count} rows routed")

    def _check_stop_go(self, summary: dict[str, Any]) -> None:
        staged = max(int(summary.get("rows_staged") or 0), 1)
        quarantined = int(summary.get("rows_quarantined") or 0)
        pct = (Decimal(quarantined) / Decimal(staged)) * Decimal("100")
        if pct > self.policy.max_quarantine_pct:
            raise RuntimeError("max_quarantine_pct_exceeded")

    def run(self) -> dict[str, Any]:
        self.import_run.status = ImportRun.STATUS_RUNNING
        self.import_run.started_at = timezone.now()
        self.import_run.mode = self.mode
        self.import_run.save(update_fields=["status", "started_at", "mode", "updated_at"])
        self._audit("IMPORT_START", payload={"mode": self.mode, "routing_only": self.routing_only})
        self.progress.emit(
            f"Import run {self.import_run.id} started (mode={self.mode}"
            f"{', routing-only' if self.routing_only else ''})."
        )
        try:
            self._prefetch_lookups()
            if self.routing_only:
                reset_count = self.reset_quarantined_for_reroute()
                self.quarantine_count = 0
                self.progress.emit(f"Reset {reset_count} quarantined row(s) for re-route.")
                self.route_documents()
            else:
                source_hash = compute_source_file_hash(self.workbook_path.read_bytes())
                self.import_run.source_file_hash = source_hash
                self.import_run.source_file_name = self.workbook_path.name
                self.import_run.source_file_path = str(self.workbook_path)
                self.import_run.save(
                    update_fields=["source_file_hash", "source_file_name", "source_file_path", "updated_at"]
                )
                self.stage_rows(source_hash)
            self.create_register_rows()
            self.route_documents()
            reconcile = reconcile_import_run(self.import_run)
            self._check_stop_go(reconcile.summary)
            summary = {
                **reconcile.summary,
                "staged_count": self.staged_count,
                "quarantine_count": self.quarantine_count,
                "accounts": reconcile.account_rows,
            }
            self.import_run.summary = summary
            self.import_run.status = (
                ImportRun.STATUS_COMPLETED_WITH_QUARANTINE
                if self.quarantine_count
                else ImportRun.STATUS_COMPLETED
            )
            self.import_run.completed_at = timezone.now()
            self.import_run.save(update_fields=["summary", "status", "completed_at", "updated_at"])
            self._audit("IMPORT_COMPLETED", payload={"summary": summary})
            return summary
        except Exception as exc:
            self.import_run.status = ImportRun.STATUS_FAILED
            self.import_run.completed_at = timezone.now()
            self.import_run.summary = {"error": str(exc)}
            self.import_run.save(update_fields=["status", "completed_at", "summary", "updated_at"])
            self._audit("IMPORT_FAILED", message=str(exc), payload={"error": str(exc)})
            raise
        finally:
            clear_bank_account_cache()
            from core.import_services.gl_transaction_router import clear_supplier_cache

            clear_supplier_cache()
