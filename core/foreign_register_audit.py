"""Shared helpers for foreign-account workbook vs register balance audits."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from core.bank_services import SIDE_CREDIT, SIDE_DEBIT, _is_true_foreign_account, compute_account_balance
from core.import_services.base import parse_decimal
from core.import_services.gl_foreign_enrichment import _signed_amount
from core.import_services.gl_foreign_workbook_parser import (
    ParsedForeignWorkbookRow,
    iter_foreign_workbook_rows,
    iter_summary_validation_rows,
    sheet_account_code,
)
from core.import_services.gl_workbook_summary import extract_account_code
from core.models import BankAccount, BankRegisterEntry, RawLedgerRow

TWO = Decimal("0.01")
QB_REG_PREFIX = "QB-REG-"


def _unsigned(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    return abs(value).quantize(TWO, rounding=ROUND_HALF_UP)


def _signed_foreign_from_workbook(fx_payload: dict[str, str], side: str) -> Decimal | None:
    raw = parse_decimal(fx_payload.get("Foreign Amount") or "")
    if raw is not None:
        return quantize(raw)
    foreign_debit = _unsigned(parse_decimal(fx_payload.get("Foreign Debit") or ""))
    foreign_credit = _unsigned(parse_decimal(fx_payload.get("Foreign Credit") or ""))
    if foreign_debit is not None and foreign_credit is not None:
        net = (foreign_debit - foreign_credit).quantize(TWO, rounding=ROUND_HALF_UP)
        return net if net != Decimal("0") else Decimal("0")
    if side == SIDE_DEBIT and foreign_debit is not None:
        return foreign_debit
    if side == SIDE_CREDIT and foreign_credit is not None:
        return -foreign_credit
    return None


def quantize(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def movement_key(entry: BankRegisterEntry) -> tuple:
    magnitude = abs(Decimal(str(entry.amount or "0"))).quantize(TWO)
    return (entry.entry_date, entry.side, magnitude)


def foreign_movement_key(entry: BankRegisterEntry) -> tuple | None:
    foreign = entry.foreign_amount
    if foreign is None:
        return None
    magnitude = abs(Decimal(str(foreign))).quantize(TWO)
    if magnitude == Decimal("0"):
        return None
    return (entry.entry_date, entry.side, magnitude)


def mirror_movement_key(key: tuple) -> tuple:
    entry_date, side, magnitude = key
    opposite = SIDE_CREDIT if side == SIDE_DEBIT else SIDE_DEBIT
    return (entry_date, opposite, magnitude)


def _document_mirror_sources() -> set[str]:
    return {
        BankRegisterEntry.SOURCE_BILL_PAYMENT,
        BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
        BankRegisterEntry.SOURCE_EXPENSE,
        BankRegisterEntry.SOURCE_BILL,
        BankRegisterEntry.SOURCE_INVOICE,
    }


def ledger_movement_key_from_workbook(row: ParsedForeignWorkbookRow) -> tuple | None:
    """Match key: original GL date + side + unsigned EGP Amount (not FX sheet row number)."""
    from core.import_services.gl_foreign_enrichment import _parse_date

    entry_date = _parse_date(row.raw_payload.get("Date") or "")
    if entry_date is None:
        return None
    side, ledger_amount = _signed_amount(row.raw_payload.get("Amount") or "0")
    magnitude = abs(ledger_amount).quantize(TWO)
    if magnitude == Decimal("0"):
        return None
    return (entry_date, side, magnitude)


def build_fx_workbook_buckets_by_ledger_key(
    workbook_path: Path,
) -> dict[str, dict[tuple, list[ParsedForeignWorkbookRow]]]:
    """Group FX workbook rows by account and ledger key (preserves order for duplicate keys)."""
    per_code: dict[str, dict[tuple, list[ParsedForeignWorkbookRow]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for wb_row in iter_foreign_workbook_rows(workbook_path):
        code = sheet_account_code(wb_row.sheet_name)
        if not code:
            continue
        key = ledger_movement_key_from_workbook(wb_row)
        if key is None:
            continue
        per_code[code][key].append(wb_row)
    return {code: dict(buckets) for code, buckets in per_code.items()}


def build_fx_workbook_index_by_ledger_key(
    workbook_path: Path,
) -> dict[str, dict[tuple, ParsedForeignWorkbookRow]]:
    """Index FX workbook rows by account code and (date, side, unsigned EGP amount)."""
    per_code: dict[str, dict[tuple, ParsedForeignWorkbookRow]] = defaultdict(dict)
    buckets = build_fx_workbook_buckets_by_ledger_key(workbook_path)
    for code, bucket_map in buckets.items():
        for key, rows in bucket_map.items():
            per_code[code][key] = rows[-1]
    return dict(per_code)


def ledger_key_for_register_entry(entry: BankRegisterEntry, *, run_id: int) -> tuple | None:
    """Ledger match key from the entry's original RawLedgerRow."""
    from core.import_services.gl_foreign_enrichment import _parse_date

    if not entry.source_sheet_name or not entry.source_row_number:
        return None
    raw = (
        RawLedgerRow.objects.filter(
            import_run_id=run_id,
            source_sheet_name=entry.source_sheet_name,
            source_row_number=entry.source_row_number,
        )
        .only("raw_payload")
        .first()
    )
    if not raw:
        return None
    payload = raw.raw_payload or {}
    entry_date = _parse_date(payload.get("Date") or "")
    if entry_date is None:
        return None
    side, ledger_amount = _signed_amount(payload.get("Amount") or "0")
    magnitude = abs(ledger_amount).quantize(TWO)
    if magnitude == Decimal("0"):
        return None
    return (entry_date, side, magnitude)


def pair_register_entries_to_workbook(
    account: BankAccount,
    *,
    run_id: int,
    fx_buckets: dict[tuple, list[ParsedForeignWorkbookRow]],
) -> list[tuple[BankRegisterEntry, ParsedForeignWorkbookRow]]:
    """Pair GL-import register rows to FX workbook rows (handles duplicate ledger keys)."""
    from collections import defaultdict

    entry_buckets: dict[tuple, list[BankRegisterEntry]] = defaultdict(list)
    for entry in (
        BankRegisterEntry.objects.filter(bank_account=account, import_run_id=run_id)
        .order_by("id")
        .iterator()
    ):
        key = ledger_key_for_register_entry(entry, run_id=run_id)
        if key is not None:
            entry_buckets[key].append(entry)

    pairs: list[tuple[BankRegisterEntry, ParsedForeignWorkbookRow]] = []
    for key, entries in entry_buckets.items():
        wb_rows = fx_buckets.get(key, [])
        if not wb_rows:
            continue
        if len(entries) == len(wb_rows):
            pairs.extend(zip(entries, wb_rows))
            continue
        if len(entries) == 1 and len(wb_rows) == 1:
            pairs.append((entries[0], wb_rows[0]))
            continue
        # Prefer exact raw row fingerprint / memo match; else zip in id order up to min length.
        used_wb: set[int] = set()
        for entry in entries:
            raw = RawLedgerRow.objects.filter(
                import_run_id=run_id,
                source_sheet_name=entry.source_sheet_name,
                source_row_number=entry.source_row_number,
            ).only("raw_payload").first()
            raw_memo = ((raw.raw_payload or {}).get("Memo/Description") or "").strip().lower() if raw else ""
            picked = None
            for wb_row in wb_rows:
                if id(wb_row) in used_wb:
                    continue
                wb_memo = (wb_row.raw_payload.get("Memo/Description") or "").strip().lower()
                if raw_memo and wb_memo and raw_memo == wb_memo:
                    picked = wb_row
                    break
            if picked is None:
                for wb_row in wb_rows:
                    if id(wb_row) not in used_wb:
                        picked = wb_row
                        break
            if picked is not None:
                used_wb.add(id(picked))
                pairs.append((entry, picked))
    return pairs


def match_workbook_row_via_raw_ledger(
    entry: BankRegisterEntry,
    *,
    run_id: int,
    fx_index: dict[tuple, ParsedForeignWorkbookRow],
) -> ParsedForeignWorkbookRow | None:
    """Resolve FX workbook row via RawLedgerRow (original GL import), not FX row numbers."""
    key = ledger_key_for_register_entry(entry, run_id=run_id)
    if key is None:
        return None
    return fx_index.get(key)


def gl_import_keys(account: BankAccount, *, run_id: int) -> set[tuple]:
    """Movement keys from GL-import register rows (date, side, native magnitude)."""
    keys: set[tuple] = set()
    qs = BankRegisterEntry.objects.filter(
        bank_account_id=account.id,
        import_run_id=run_id,
    ).only("entry_date", "side", "amount", "foreign_amount")
    for row in qs.iterator(chunk_size=2000):
        magnitude = abs(Decimal(str(row.amount or "0"))).quantize(TWO)
        if magnitude != Decimal("0"):
            keys.add((row.entry_date, row.side, magnitude))
        foreign = row.foreign_amount
        if foreign is not None:
            native = abs(Decimal(str(foreign))).quantize(TWO)
            if native != Decimal("0"):
                keys.add((row.entry_date, row.side, native))
    return keys


def is_gl_import_row(entry: BankRegisterEntry) -> bool:
    return entry.import_run_id is not None


def is_qb_reg_row(entry: BankRegisterEntry) -> bool:
    fingerprint = (getattr(entry, "raw_row_fingerprint", None) or "").strip()
    return fingerprint.startswith(QB_REG_PREFIX)


def is_live_app_row(entry: BankRegisterEntry) -> bool:
    """Post-import app row (not GL file history or register re-import)."""
    if is_gl_import_row(entry):
        return False
    if is_qb_reg_row(entry):
        return False
    return True


def signed_delta(entry: BankRegisterEntry) -> Decimal:
    magnitude = abs(Decimal(str(entry.amount or "0"))).quantize(TWO)
    if entry.side == SIDE_DEBIT:
        return magnitude
    return -magnitude


def signed_sum_entries(entries) -> Decimal:
    total = Decimal("0")
    for entry in entries:
        if not getattr(entry, "affects_balance", True):
            continue
        total += signed_delta(entry)
    return quantize(total)


def account_balance_breakdown(
    account: BankAccount,
    *,
    run_id: int,
) -> dict[str, Decimal | int]:
    """Split cumulative balance into GL-import vs live-app contributions."""
    gl_sum = Decimal("0")
    live_sum = Decimal("0")
    gl_count = 0
    live_count = 0
    duplicate_candidates = 0
    keys = gl_import_keys(account, run_id=run_id)

    qs = BankRegisterEntry.objects.filter(bank_account=account).only(
        "entry_date",
        "side",
        "amount",
        "foreign_amount",
        "import_run_id",
        "raw_row_fingerprint",
        "affects_balance",
        "source_type",
    )
    for entry in qs.iterator(chunk_size=2000):
        if not entry.affects_balance:
            continue
        delta = signed_delta(entry)
        if is_gl_import_row(entry):
            gl_sum += delta
            gl_count += 1
            continue
        live_sum += delta
        live_count += 1
        key = movement_key(entry)
        foreign_key = foreign_movement_key(entry)
        if key in keys or (foreign_key is not None and foreign_key in keys) or is_qb_reg_row(entry):
            duplicate_candidates += 1

    starting = quantize(Decimal(str(account.starting_balance or "0")))
    cumulative = quantize(starting + gl_sum + live_sum)
    return {
        "starting_balance": starting,
        "gl_import_sum": quantize(gl_sum),
        "live_app_sum": quantize(live_sum),
        "cumulative_balance": cumulative,
        "compute_account_balance": compute_account_balance(account),
        "gl_row_count": gl_count,
        "live_row_count": live_count,
        "duplicate_candidates": duplicate_candidates,
    }


def excel_sums_by_account(workbook_path: Path) -> dict[str, dict[str, object]]:
    """Signed Foreign Amount sum and row count per account code from workbook sheets."""
    per_code: dict[str, dict[str, object]] = defaultdict(
        lambda: {"sheet_name": "", "row_count": 0, "signed_foreign_sum": Decimal("0")}
    )
    for wb_row in iter_foreign_workbook_rows(workbook_path):
        code = sheet_account_code(wb_row.sheet_name)
        if not code:
            continue
        bucket = per_code[code]
        bucket["sheet_name"] = wb_row.sheet_name
        bucket["row_count"] = int(bucket["row_count"]) + 1
        side, _ledger = _signed_amount(wb_row.raw_payload.get("Amount") or "0")
        signed_foreign = _signed_foreign_from_workbook(wb_row.fx_payload, side)
        if signed_foreign is not None:
            bucket["signed_foreign_sum"] = quantize(
                Decimal(str(bucket["signed_foreign_sum"])) + signed_foreign
            )
    return dict(per_code)


def summary_ending_by_account(workbook_path: Path) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for row in iter_summary_validation_rows(workbook_path):
        code = extract_account_code(row.account_code or "") or (row.account_code or "").strip().split()[0]
        if not code:
            continue
        parsed = parse_decimal(row.ending_foreign_balance or "")
        if parsed is not None:
            out[code] = quantize(parsed)
    return out


def resolve_fx_workbook_path(explicit: str = "") -> Path:
    """Resolve FX workbook from explicit path, X: QB-Data, or project QB-Data."""
    from django.conf import settings

    from core.supplier_foreign_document_services import default_fx_workbook_path

    if explicit:
        path = Path(explicit).expanduser().resolve()
        if path.is_file():
            return path
        raise FileNotFoundError(str(path))

    candidates = [
        default_fx_workbook_path(),
        Path(getattr(settings, "BASE_DIR", ".")) / "QB-Data" / "SkyLine_Tours_Foreign_Currency_GL.xlsx",
        Path(getattr(settings, "BASE_DIR", ".")) / "QB-Data" / "SkyLine_Tours_Foreign_Currency_GL_v2.xlsx",
        Path("QB-Data") / "SkyLine_Tours_Foreign_Currency_GL.xlsx",
        Path("QB-Data") / "SkyLine_Tours_Foreign_Currency_GL_v2.xlsx",
    ]
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        "Foreign currency GL workbook not found "
        "(tried SkyLine_Tours_Foreign_Currency_GL.xlsx and SkyLine_Tours_Foreign_Currency_GL_v2.xlsx)"
    )


def restore_gl_import_affects_balance(
    account: BankAccount,
    *,
    run_id: int,
    dry_run: bool,
) -> int:
    """Re-enable balance for GL-import rows (undo false duplicate GL pair flags)."""
    restored = 0
    qs = BankRegisterEntry.objects.filter(
        bank_account=account,
        import_run_id=run_id,
        affects_balance=False,
    )
    for entry in qs.iterator():
        restored += 1
        if not dry_run:
            entry.affects_balance = True
            entry.save(update_fields=["affects_balance"])
    return restored


def flag_duplicate_gl_import_pairs(
    account: BankAccount,
    *,
    run_id: int,
    dry_run: bool,
) -> int:
    """Flag second+ GL-import rows sharing the same movement key (double-count prevention)."""
    seen_keys: set[tuple] = set()
    flagged = 0
    qs = BankRegisterEntry.objects.filter(
        bank_account=account,
        import_run_id=run_id,
        affects_balance=True,
    ).order_by("id")
    for entry in qs.iterator():
        key = movement_key(entry)
        if key in seen_keys:
            flagged += 1
            if not dry_run:
                entry.affects_balance = False
                entry.save(update_fields=["affects_balance"])
        else:
            seen_keys.add(key)
    return flagged


def flag_duplicate_register_rows(
    account: BankAccount,
    *,
    run_id: int,
    dry_run: bool,
) -> int:
    """Set affects_balance=False on app/register rows that mirror a GL-import line."""
    keys = gl_import_keys(account, run_id=run_id)
    mirror_keys = {mirror_movement_key(key) for key in keys}
    document_sources = _document_mirror_sources()
    flagged = 0

    for entry in BankRegisterEntry.objects.filter(bank_account=account, affects_balance=True).iterator():
        if is_gl_import_row(entry):
            continue

        key = movement_key(entry)
        foreign_key = foreign_movement_key(entry)
        should_flag = key in keys or (foreign_key is not None and foreign_key in keys)

        if not should_flag and entry.source_type in document_sources:
            should_flag = key in mirror_keys or (
                foreign_key is not None and foreign_key in mirror_keys
            )

        if not should_flag and is_qb_reg_row(entry):
            should_flag = (foreign_key is not None and foreign_key in keys) or key in keys

        if not should_flag:
            continue

        flagged += 1
        if not dry_run:
            entry.affects_balance = False
            entry.save(update_fields=["affects_balance"])

    return flagged
