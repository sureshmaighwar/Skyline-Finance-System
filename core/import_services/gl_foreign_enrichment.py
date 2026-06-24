"""Foreign-currency GL enrichment: update, create-on-miss, and full FX backfill."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from django.db import models, transaction
from django.utils import timezone

from core.import_services.account_resolve import prefetch_bank_accounts, resolve_bank_account
from core.import_services.base import parse_decimal, resolve_import_currency_code
from core.import_services.gl_fingerprints import build_raw_row_fingerprint, build_stable_payload_signature
from core.import_services.gl_foreign_account_classifier import is_true_foreign_account
from core.import_services.gl_foreign_workbook_parser import (
    ParsedForeignWorkbookRow,
    iter_foreign_workbook_rows,
    sheet_account_code,
)
from core.import_services.gl_workbook_parser import compute_source_file_hash
from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransactionType,
    Currency,
    ImportRun,
    ImportRunAuditEvent,
    RawLedgerRow,
)

TWO = Decimal("0.01")
HOME_CURRENCY = "EGP"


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
    amount = Decimal(str(raw or "0")).quantize(TWO, rounding=ROUND_HALF_UP)
    if amount >= 0:
        return "debit", amount
    return "credit", abs(amount)


def _normalize_memo(raw: str) -> str:
    return " ".join((raw or "").split()).lower()


def _fx_checksum(
    exchange_rate: Decimal | None,
    foreign_amount: Decimal | None,
    foreign_debit: Decimal | None,
    foreign_credit: Decimal | None,
    line_currency_id: int | None,
) -> str:
    parts = [
        str(exchange_rate or ""),
        str(foreign_amount or ""),
        str(foreign_debit or ""),
        str(foreign_credit or ""),
        str(line_currency_id or ""),
    ]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


@dataclass
class EnrichmentStats:
    workbook_rows_total: int = 0
    workbook_updated: int = 0
    workbook_created: int = 0
    workbook_skipped: int = 0
    workbook_unmatched: int = 0
    workbook_ambiguous: int = 0
    backfilled: int = 0
    missing_fx_after: int = 0
    register_rows_total: int = 0
    coverage_rows: list[dict[str, str]] = field(default_factory=list)
    ambiguous_samples: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "workbook_rows_total": self.workbook_rows_total,
            "workbook_updated": self.workbook_updated,
            "workbook_created": self.workbook_created,
            "workbook_skipped": self.workbook_skipped,
            "workbook_unmatched": self.workbook_unmatched,
            "workbook_ambiguous": self.workbook_ambiguous,
            "backfilled": self.backfilled,
            "missing_fx_after": self.missing_fx_after,
            "register_rows_total": self.register_rows_total,
            "workbook_accounted": self.workbook_updated + self.workbook_created + self.workbook_skipped,
            "run_rows_missing_fx_after_pass_b": self.missing_fx_after,
        }


def _resolve_currency_id(code: str) -> int | None:
    resolved = resolve_import_currency_code((code or "").strip())
    if not resolved:
        return None
    currency = Currency.objects.filter(code__iexact=resolved, is_active=True).first()
    return currency.id if currency else None


def _unsigned_magnitude(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    return abs(value).quantize(TWO, rounding=ROUND_HALF_UP)


def _parse_fx_fields(row: ParsedForeignWorkbookRow, account: BankAccount) -> dict[str, Any]:
    """Build FX column values from workbook row (unsigned foreign magnitudes)."""
    fx = row.fx_payload
    line_code = (fx.get("Line Currency") or "").strip().upper() or (
        account.currency.code if account.currency_id else HOME_CURRENCY
    )
    line_code = resolve_import_currency_code(line_code) or HOME_CURRENCY
    line_currency_id = _resolve_currency_id(line_code)

    exchange_rate = parse_decimal(fx.get("Exchange Rate") or "")
    foreign_debit = _unsigned_magnitude(parse_decimal(fx.get("Foreign Debit") or ""))
    foreign_credit = _unsigned_magnitude(parse_decimal(fx.get("Foreign Credit") or ""))
    raw_foreign = parse_decimal(fx.get("Foreign Amount") or "")

    side, ledger_amount = _signed_amount(row.raw_payload.get("Amount") or "0")
    is_egp_account = (account.currency.code or "").upper() == HOME_CURRENCY

    foreign_amount: Decimal | None
    if raw_foreign is not None:
        foreign_amount = _unsigned_magnitude(raw_foreign)
    elif foreign_debit is not None and foreign_credit is not None:
        foreign_amount = abs(foreign_debit - foreign_credit).quantize(TWO, rounding=ROUND_HALF_UP)
    else:
        foreign_amount = None

    if is_egp_account or line_code == HOME_CURRENCY:
        exchange_rate = Decimal("1")
        if foreign_amount is None:
            foreign_amount = ledger_amount
        if foreign_debit is None and side == "debit":
            foreign_debit = ledger_amount
        if foreign_credit is None and side == "credit":
            foreign_credit = ledger_amount
    else:
        if foreign_amount is None and exchange_rate is not None and exchange_rate > 0:
            foreign_amount = (ledger_amount / exchange_rate).quantize(TWO, rounding=ROUND_HALF_UP)
        if foreign_debit is None and side == "debit" and foreign_amount is not None:
            foreign_debit = foreign_amount
        if foreign_credit is None and side == "credit" and foreign_amount is not None:
            foreign_credit = foreign_amount

    entry_currency_id = line_currency_id or account.currency_id

    return {
        "exchange_rate": exchange_rate,
        "foreign_amount": foreign_amount,
        "foreign_debit": foreign_debit,
        "foreign_credit": foreign_credit,
        "line_currency_id": line_currency_id,
        "entry_currency_id": entry_currency_id,
    }


def _match_candidates(
    account: BankAccount,
    row: ParsedForeignWorkbookRow,
    *,
    original_run_id: int,
) -> list[BankRegisterEntry]:
    qs = BankRegisterEntry.objects.filter(
        bank_account_id=account.id,
        import_run_id=original_run_id,
    )
    by_sheet = list(
        qs.filter(
            source_sheet_name=row.sheet_name,
            source_row_number=row.source_row_number,
        )
    )
    if len(by_sheet) == 1:
        return by_sheet
    if len(by_sheet) > 1:
        return by_sheet

    entry_date = _parse_date(row.raw_payload.get("Date") or "")
    side, amount = _signed_amount(row.raw_payload.get("Amount") or "0")
    num = (row.raw_payload.get("Num") or "").strip()
    memo = _normalize_memo(row.raw_payload.get("Memo/Description") or "")

    semantic_qs = qs.filter(entry_date=entry_date, amount=amount, side=side)
    if num:
        semantic_qs = semantic_qs.filter(ref_number=num)
    candidates = list(semantic_qs[:10])
    if len(candidates) == 1:
        return candidates
    if memo and len(candidates) > 1:
        memo_matches = [c for c in candidates if memo in _normalize_memo(c.memo or "")]
        if len(memo_matches) == 1:
            return memo_matches
    if len(candidates) > 1:
        return candidates
    if not num:
        semantic_qs = qs.filter(entry_date=entry_date, amount=amount, side=side)
        candidates = list(semantic_qs[:10])
        if memo:
            memo_matches = [c for c in candidates if memo in _normalize_memo(c.memo or "")]
            if len(memo_matches) == 1:
                return memo_matches
    return candidates


def _tie_break(candidates: list[BankRegisterEntry], row: ParsedForeignWorkbookRow) -> BankRegisterEntry | None:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    by_row = [c for c in candidates if c.source_row_number == row.source_row_number]
    if len(by_row) == 1:
        return by_row[0]
    return min(candidates, key=lambda c: c.id)


def _norm_fx_val(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return str(value.quantize(TWO, rounding=ROUND_HALF_UP))
    return str(value)


def _register_fx_tuple(entry: BankRegisterEntry, *, include_checksum: bool = False) -> tuple[Any, ...]:
    base: tuple[Any, ...] = (
        _norm_fx_val(entry.exchange_rate),
        _norm_fx_val(entry.foreign_amount),
        _norm_fx_val(entry.foreign_debit),
        _norm_fx_val(entry.foreign_credit),
        entry.line_currency_id,
        entry.entry_currency_id,
    )
    if include_checksum:
        return base + ((entry.qb_extra or {}).get("fx_enrichment_checksum"),)
    return base


def _stamp_register_fx(entry: BankRegisterEntry, fx: dict[str, Any]) -> None:
    entry.exchange_rate = fx.get("exchange_rate")
    entry.foreign_amount = fx.get("foreign_amount")
    entry.foreign_debit = fx.get("foreign_debit")
    entry.foreign_credit = fx.get("foreign_credit")
    if fx.get("line_currency_id"):
        entry.line_currency_id = fx["line_currency_id"]
    if fx.get("entry_currency_id"):
        entry.entry_currency_id = fx["entry_currency_id"]


def _foreign_amount_is_missing(value: Decimal | None) -> bool:
    return value is None or value == Decimal("0")


def _entry_needs_pass_b_backfill(entry: BankRegisterEntry, *, force: bool) -> bool:
    """True when Pass B should (re)stamp FX fields on a register row."""
    account = entry.bank_account
    if is_true_foreign_account(account):
        # Pass A workbook stamp is authoritative; Pass B amount/rate rounding causes drift.
        if (entry.qb_extra or {}).get("fx_enrichment_checksum"):
            return False
        if force:
            return True
        if entry.exchange_rate is None:
            return True
        return _foreign_amount_is_missing(entry.foreign_amount)
    if force and not (entry.qb_extra or {}).get("fx_enrichment_checksum"):
        return True
    if entry.exchange_rate is None or entry.foreign_amount is None:
        return True
    return False


def _backfill_fx_for_entry(entry: BankRegisterEntry, account: BankAccount, *, force: bool = False) -> bool:
    """Return True when FX fields were changed (caller should save)."""
    if not force and entry.exchange_rate is not None and not _foreign_amount_is_missing(entry.foreign_amount):
        return False
    before = _register_fx_tuple(entry)
    amount = Decimal(str(entry.amount or "0")).quantize(TWO)
    if is_true_foreign_account(account):
        rate = entry.exchange_rate
        if rate is not None and rate > 0:
            entry.exchange_rate = rate
            entry.foreign_amount = (amount / rate).quantize(TWO, rounding=ROUND_HALF_UP)
        else:
            entry.foreign_amount = Decimal("0")
        foreign_mag = entry.foreign_amount
        if entry.side == "debit":
            entry.foreign_debit = foreign_mag
            entry.foreign_credit = entry.foreign_credit or Decimal("0")
        else:
            entry.foreign_credit = foreign_mag
            entry.foreign_debit = entry.foreign_debit or Decimal("0")
        if not entry.line_currency_id and account.currency_id:
            entry.line_currency_id = account.currency_id
            entry.entry_currency_id = account.currency_id
    else:
        entry.exchange_rate = Decimal("1")
        entry.foreign_amount = amount
        if entry.side == "debit":
            entry.foreign_debit = amount
            entry.foreign_credit = entry.foreign_credit or Decimal("0")
        else:
            entry.foreign_credit = amount
            entry.foreign_debit = entry.foreign_debit or Decimal("0")
        if not entry.entry_currency_id and account.currency_id:
            entry.entry_currency_id = account.currency_id
        egp = Currency.objects.filter(code__iexact=HOME_CURRENCY, is_active=True).first()
        if egp:
            entry.line_currency_id = egp.id
    return _register_fx_tuple(entry) != before


class ForeignEnrichmentService:
    """Orchestrate workbook pass A and full backfill pass B."""

    def __init__(
        self,
        *,
        workbook_path: Path,
        organization_id: int,
        original_run_id: int,
        user,
        enrichment_run: ImportRun | None = None,
        force_refresh: bool = False,
    ) -> None:
        self.workbook_path = Path(workbook_path)
        self.organization_id = organization_id
        self.original_run_id = original_run_id
        self.user = user
        self.enrichment_run = enrichment_run
        self.force_refresh = force_refresh
        self.file_hash = compute_source_file_hash(self.workbook_path.read_bytes())
        self.stats = EnrichmentStats()
        prefetch_bank_accounts()

    def _resolve_account(self, row: ParsedForeignWorkbookRow) -> BankAccount | None:
        code = sheet_account_code(row.sheet_name)
        account = BankAccount.objects.filter(code=code, is_active=True).select_related("currency").first()
        if account:
            return account
        for label in (
            row.raw_payload.get("Distribution Account") or "",
            row.sheet_name,
        ):
            account = resolve_bank_account(label)
            if account:
                return account
        return None

    def _get_or_create_tx_type(self, name: str, cache: dict[str, BankTransactionType]) -> BankTransactionType:
        key = (name or "Other")[:100]
        if key in cache:
            return cache[key]
        tx_type, _ = BankTransactionType.objects.get_or_create(name=key, defaults={"kind": "other"})
        cache[key] = tx_type
        return tx_type

    def _create_from_workbook(
        self,
        row: ParsedForeignWorkbookRow,
        account: BankAccount,
        fx: dict[str, Any],
        tx_cache: dict[str, BankTransactionType],
    ) -> BankRegisterEntry:
        side, amount = _signed_amount(row.raw_payload.get("Amount") or "0")
        entry_date = _parse_date(row.raw_payload.get("Date") or "") or date.today()
        tx_name = (row.raw_payload.get("Transaction Type") or "Other").strip()
        tx_type = self._get_or_create_tx_type(tx_name, tx_cache)
        payload_sig = build_stable_payload_signature(
            {
                "entry_date": str(entry_date),
                "tx_type": tx_name,
                "number": row.raw_payload.get("Num") or "",
                "amount": row.raw_payload.get("Amount") or "",
                "description": row.raw_payload.get("Memo/Description") or "",
                "split": row.raw_payload.get("Split") or "",
                "distribution_account": row.raw_payload.get("Distribution Account") or "",
            }
        )
        fingerprint = build_raw_row_fingerprint(
            self.organization_id,
            f"fx-enrich-{self.file_hash}",
            row.sheet_name,
            row.source_row_number,
            payload_sig,
        )
        import_run = self.enrichment_run
        raw = RawLedgerRow.objects.create(
            import_run=import_run,
            organization_id=self.organization_id,
            source_sheet_name=row.sheet_name,
            source_row_number=row.source_row_number,
            entry_date=entry_date,
            transaction_type=tx_name[:100],
            amount=amount,
            parse_status=RawLedgerRow.STATUS_REGISTERED,
            raw_payload=row.raw_payload,
            raw_row_fingerprint=fingerprint,
        )
        register = BankRegisterEntry.objects.create(
            import_run_id=self.original_run_id,
            bank_account=account,
            entry_date=entry_date,
            transaction_type=tx_type,
            entry_name=(row.raw_payload.get("Name") or "")[:500],
            memo=(row.raw_payload.get("Memo/Description") or "")[:5000],
            side=side,
            amount=amount,
            ref_number=(row.raw_payload.get("Num") or "")[:50],
            source_type=BankRegisterEntry.SOURCE_MANUAL,
            source_sheet_name=row.sheet_name,
            source_row_number=row.source_row_number,
            raw_row_fingerprint=fingerprint,
            affects_balance=True,
            created_by=self.user,
        )
        _stamp_register_fx(register, fx)
        register.save(
            update_fields=[
                "exchange_rate",
                "foreign_amount",
                "foreign_debit",
                "foreign_credit",
                "line_currency_id",
                "entry_currency_id",
            ]
        )
        if import_run:
            ImportRunAuditEvent.objects.create(
                import_run=import_run,
                organization_id=self.organization_id,
                event_type="FX_ENRICHMENT_CREATED_ROW",
                message=f"Created register row {register.id} from workbook",
                payload={"register_id": register.id, "sheet": row.sheet_name, "row": row.source_row_number},
                created_by=self.user,
            )
        return register

    def _update_register(
        self,
        entry: BankRegisterEntry,
        row: ParsedForeignWorkbookRow,
        account: BankAccount,
        fx: dict[str, Any],
    ) -> bool:
        checksum = _fx_checksum(
            fx.get("exchange_rate"),
            fx.get("foreign_amount"),
            fx.get("foreign_debit"),
            fx.get("foreign_credit"),
            fx.get("line_currency_id"),
        )
        existing = (entry.qb_extra or {}).get("fx_enrichment_checksum")
        if existing == checksum and not self.force_refresh:
            self.stats.workbook_skipped += 1
            return False
        before = _register_fx_tuple(entry, include_checksum=True)
        _stamp_register_fx(entry, fx)
        qb = dict(entry.qb_extra or {})
        qb["fx_enrichment_checksum"] = checksum
        entry.qb_extra = qb
        if _register_fx_tuple(entry, include_checksum=True) == before:
            self.stats.workbook_skipped += 1
            return False
        entry.save(
            update_fields=[
                "exchange_rate",
                "foreign_amount",
                "foreign_debit",
                "foreign_credit",
                "line_currency_id",
                "entry_currency_id",
                "qb_extra",
            ]
        )
        raw = RawLedgerRow.objects.filter(
            import_run_id=self.original_run_id,
            source_sheet_name=row.sheet_name,
            source_row_number=row.source_row_number,
        ).first()
        if raw:
            merged = dict(raw.raw_payload or {})
            merged.update(row.raw_payload)
            raw.raw_payload = merged
            raw.save(update_fields=["raw_payload"])
        self.stats.workbook_updated += 1
        return True

    def run_pass_a(self, *, dry_run: bool) -> None:
        tx_cache: dict[str, BankTransactionType] = {}
        for row in iter_foreign_workbook_rows(self.workbook_path):
            self.stats.workbook_rows_total += 1
            account = self._resolve_account(row)
            if not account:
                self.stats.workbook_unmatched += 1
                self.stats.coverage_rows.append(
                    {"sheet": row.sheet_name, "row": str(row.source_row_number), "action": "no_account"}
                )
                continue
            fx = _parse_fx_fields(row, account)
            candidates = _match_candidates(account, row, original_run_id=self.original_run_id)
            if len(candidates) > 1:
                resolved = _tie_break(candidates, row)
                if resolved is None:
                    self.stats.workbook_ambiguous += 1
                    if len(self.stats.ambiguous_samples) < 20:
                        self.stats.ambiguous_samples.append(
                            {"sheet": row.sheet_name, "row": str(row.source_row_number), "candidates": str(len(candidates))}
                        )
                    continue
                candidates = [resolved]
            if len(candidates) == 1:
                if dry_run:
                    self.stats.workbook_updated += 1
                    self.stats.coverage_rows.append(
                        {"sheet": row.sheet_name, "row": str(row.source_row_number), "action": "would_update"}
                    )
                else:
                    self._update_register(candidates[0], row, account, fx)
                    self.stats.coverage_rows.append(
                        {"sheet": row.sheet_name, "row": str(row.source_row_number), "action": "updated"}
                    )
                continue
            if dry_run:
                self.stats.workbook_created += 1
                self.stats.coverage_rows.append(
                    {"sheet": row.sheet_name, "row": str(row.source_row_number), "action": "would_create"}
                )
            else:
                if not self.enrichment_run:
                    raise ValueError("enrichment_run required for create path")
                self._create_from_workbook(row, account, fx, tx_cache)
                self.stats.workbook_created += 1
                self.stats.coverage_rows.append(
                    {"sheet": row.sheet_name, "row": str(row.source_row_number), "action": "created"}
                )

    def _pass_b_entry_ids(self) -> set[int]:
        """Register rows eligible for Pass B (run rows + all foreign-account affecting rows)."""
        ids: set[int] = set(
            BankRegisterEntry.objects.filter(import_run_id=self.original_run_id).values_list("id", flat=True)
        )
        foreign_account_ids = [
            account.id
            for account in BankAccount.objects.filter(is_active=True).select_related("currency")
            if is_true_foreign_account(account)
        ]
        if foreign_account_ids:
            ids.update(
                BankRegisterEntry.objects.filter(
                    bank_account_id__in=foreign_account_ids,
                    affects_balance=True,
                ).values_list("id", flat=True)
            )
        return ids

    def run_pass_b(self, *, dry_run: bool, workbook_only: bool = False) -> None:
        if workbook_only:
            return
        entry_ids = self._pass_b_entry_ids()
        self.stats.register_rows_total = len(entry_ids)
        qs = (
            BankRegisterEntry.objects.filter(id__in=entry_ids)
            .select_related("bank_account", "bank_account__currency")
            .order_by("id")
        )
        for entry in qs.iterator(chunk_size=500):
            if not _entry_needs_pass_b_backfill(entry, force=self.force_refresh):
                continue
            if dry_run:
                self.stats.backfilled += 1
                continue
            if not _backfill_fx_for_entry(entry, entry.bank_account, force=self.force_refresh):
                continue
            entry.save(
                update_fields=[
                    "exchange_rate",
                    "foreign_amount",
                    "foreign_debit",
                    "foreign_credit",
                    "line_currency_id",
                    "entry_currency_id",
                ]
            )
            self.stats.backfilled += 1

    def count_missing_fx(self) -> int:
        return (
            BankRegisterEntry.objects.filter(import_run_id=self.original_run_id)
            .filter(models.Q(exchange_rate__isnull=True) | models.Q(foreign_amount__isnull=True))
            .count()
        )


def ensure_enrichment_import_run(
    *,
    workbook_path: Path,
    organization_id: int,
    user,
) -> ImportRun:
    file_bytes = workbook_path.read_bytes()
    source_hash = compute_source_file_hash(file_bytes)
    run, _ = ImportRun.objects.get_or_create(
        organization_id=organization_id,
        source_file_hash=source_hash,
        mode=ImportRun.MODE_FOREIGN_ENRICHMENT,
        defaults={
            "source_file_path": str(workbook_path),
            "source_file_name": workbook_path.name,
            "source_file_size_bytes": len(file_bytes),
            "status": ImportRun.STATUS_RUNNING,
            "started_at": timezone.now(),
            "created_by": user,
        },
    )
    if run.status != ImportRun.STATUS_RUNNING:
        run.status = ImportRun.STATUS_RUNNING
        run.started_at = timezone.now()
        run.save(update_fields=["status", "started_at", "updated_at"])
    return run


def run_foreign_enrichment(
    *,
    workbook_path: Path,
    organization_id: int,
    original_run_id: int,
    user,
    dry_run: bool = True,
    workbook_only: bool = False,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Execute enrichment passes and return stats dict."""
    enrichment_run = None if dry_run else ensure_enrichment_import_run(
        workbook_path=workbook_path,
        organization_id=organization_id,
        user=user,
    )
    service = ForeignEnrichmentService(
        workbook_path=workbook_path,
        organization_id=organization_id,
        original_run_id=original_run_id,
        user=user,
        enrichment_run=enrichment_run,
        force_refresh=force_refresh,
    )
    if not dry_run:
        with transaction.atomic():
            service.run_pass_a(dry_run=False)
            service.run_pass_b(dry_run=False, workbook_only=workbook_only)
            if enrichment_run:
                enrichment_run.status = ImportRun.STATUS_COMPLETED
                enrichment_run.completed_at = timezone.now()
                enrichment_run.summary = service.stats.as_dict()
                enrichment_run.save(update_fields=["status", "completed_at", "summary", "updated_at"])
    else:
        service.run_pass_a(dry_run=True)
        service.run_pass_b(dry_run=True, workbook_only=workbook_only)

    current_missing = service.count_missing_fx()
    if dry_run and not workbook_only:
        service.stats.missing_fx_after = max(0, current_missing - service.stats.backfilled)
    else:
        service.stats.missing_fx_after = current_missing
    if not dry_run and service.stats.register_rows_total == 0:
        service.stats.register_rows_total = BankRegisterEntry.objects.filter(import_run_id=original_run_id).count()
    elif dry_run:
        service.stats.register_rows_total = BankRegisterEntry.objects.filter(import_run_id=original_run_id).count()

    result = service.stats.as_dict()
    result["ambiguous_samples"] = service.stats.ambiguous_samples[:10]
    result["coverage_rows"] = service.stats.coverage_rows
    result["dry_run"] = dry_run
    return result


def write_coverage_report(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("sheet,row,action\n", encoding="utf-8")
        return
    headers = sorted({k for row in rows for k in row})
    lines = [",".join(headers)]
    for row in rows:
        lines.append(",".join(str(row.get(h, "")) for h in headers))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
