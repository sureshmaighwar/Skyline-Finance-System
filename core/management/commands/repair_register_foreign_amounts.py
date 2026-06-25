"""Repair foreign-account register amounts from FX workbook (update existing rows only).

Matches Excel rows to existing ``BankRegisterEntry`` rows on non-EGP accounts and sets
``amount`` to native foreign units from the workbook ``Foreign Amount`` column. Does not
create missing register rows in this phase.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Count

from core.bank_services import HOME_CURRENCY, SIDE_CREDIT, SIDE_DEBIT, _is_true_foreign_account
from core.foreign_register_audit import (
    account_balance_breakdown,
    build_fx_workbook_buckets_by_ledger_key,
    excel_sums_by_account,
    flag_duplicate_register_rows,
    is_gl_import_row,
    pair_register_entries_to_workbook,
    quantize,
    resolve_fx_workbook_path,
    restore_gl_import_affects_balance,
)
from core.import_services.gl_foreign_enrichment import (
    _parse_fx_fields,
    _signed_amount,
)
from core.models import BankAccount, BankRegisterEntry, BankTransfer, ImportRun
from core.register_posting_services import _currency_id_by_code, transfer_register_fx_fields

TWO = Decimal("0.01")


def _unsigned(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    return abs(value).quantize(TWO, rounding=ROUND_HALF_UP)


def _signed_foreign_from_workbook(fx_payload: dict[str, str], side: str) -> Decimal | None:
    from core.import_services.base import parse_decimal

    raw = parse_decimal(fx_payload.get("Foreign Amount") or "")
    if raw is not None:
        return raw.quantize(TWO, rounding=ROUND_HALF_UP)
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


def _is_history_row(entry: BankRegisterEntry) -> bool:
    if entry.import_run_id is not None:
        return True
    return bool((entry.raw_row_fingerprint or "").strip())


def _apply_native_amount(entry: BankRegisterEntry, native: Decimal) -> None:
    magnitude = _unsigned(native) or Decimal("0")
    entry.amount = magnitude
    entry.foreign_amount = magnitude
    if entry.side == SIDE_DEBIT:
        entry.foreign_debit = magnitude
        entry.foreign_credit = None
    else:
        entry.foreign_credit = magnitude
        entry.foreign_debit = None


def _apply_zero_native(entry: BankRegisterEntry, dry_run: bool) -> bool:
    """Excel Foreign Amount is zero — row must not affect native currency balance."""
    current = abs(Decimal(str(entry.amount or "0"))).quantize(TWO)
    if current == Decimal("0"):
        return False
    if not dry_run:
        entry.amount = Decimal("0")
        entry.foreign_amount = Decimal("0")
        entry.foreign_debit = None
        entry.foreign_credit = None
        entry.save(update_fields=["amount", "foreign_amount", "foreign_debit", "foreign_credit"])
    return True


def _apply_from_workbook(
    entry: BankRegisterEntry,
    *,
    signed_foreign: Decimal | None,
    amount_side: str,
    native: Decimal | None,
    fx_fields: dict,
    dry_run: bool,
) -> bool:
    """Align register row side and native amount with workbook; return True if changed."""
    correct_side = amount_side
    if signed_foreign is not None and signed_foreign != Decimal("0"):
        native = abs(signed_foreign).quantize(TWO)
    else:
        if native is None or native == Decimal("0"):
            return False
        native = _unsigned(native) or Decimal("0")
        if native == Decimal("0"):
            return False

    current_mag = abs(Decimal(str(entry.amount or "0"))).quantize(TWO)
    needs_update = current_mag != native or entry.side != correct_side
    if not needs_update:
        foreign_mag = entry.foreign_amount
        if foreign_mag is not None and abs(Decimal(str(foreign_mag))) != native:
            needs_update = True

    if not needs_update:
        return False

    if not dry_run:
        entry.side = correct_side
        _apply_native_amount(entry, native)
        for field in (
            "exchange_rate",
            "foreign_debit",
            "foreign_credit",
            "line_currency_id",
            "entry_currency_id",
        ):
            value = fx_fields.get(field)
            if value is not None:
                setattr(entry, field, value)
        entry.save(
            update_fields=[
                "side",
                "amount",
                "foreign_amount",
                "foreign_debit",
                "foreign_credit",
                "exchange_rate",
                "line_currency_id",
                "entry_currency_id",
            ]
        )
    return True


def _resolve_original_run_id(account_ids: list[int]) -> int | None:
    if not account_ids:
        return None
    row = (
        BankRegisterEntry.objects.filter(bank_account_id__in=account_ids, import_run_id__isnull=False)
        .values("import_run_id")
        .annotate(c=Count("id"))
        .order_by("-c")
        .first()
    )
    return int(row["import_run_id"]) if row else None


class Command(BaseCommand):
    help = (
        "Update existing foreign-account register rows: set amount from workbook foreign_amount. "
        "Does not create missing rows. Default dry-run; pass --confirm to apply."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--file",
            default="",
            help="FX workbook path (default: QB-Data/SkyLine_Tours_Foreign_Currency_GL.xlsx).",
        )
        parser.add_argument("--account-code", type=str, default="", help="Limit to one COA code.")
        parser.add_argument(
            "--original-run-id",
            type=int,
            default=0,
            help="GL import run id for sheet/row matching (auto-detected when omitted).",
        )
        parser.add_argument(
            "--duplicates-only",
            action="store_true",
            help="Only flag duplicate register rows (skip workbook amount sync).",
        )
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply updates (default is dry-run preview).",
        )

    def handle(self, *args, **options) -> None:
        code_filter = (options.get("account_code") or "").strip()
        dry_run = not options.get("confirm")
        duplicates_only = bool(options.get("duplicates_only"))
        workbook_path: Path | None = None
        if not duplicates_only:
            try:
                workbook_path = resolve_fx_workbook_path(options.get("file") or "")
            except FileNotFoundError as exc:
                raise CommandError(f"Workbook not found: {exc}") from exc

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — pass --confirm to apply repairs."))

        qs = BankAccount.objects.filter(is_active=True).select_related("currency")
        if code_filter:
            qs = qs.filter(code=code_filter)

        foreign_accounts = [row for row in qs if _is_true_foreign_account(row)]
        if not foreign_accounts:
            self.stdout.write("No foreign-currency accounts matched.")
            return

        account_by_code = {row.code: row for row in foreign_accounts}
        run_id = int(options.get("original_run_id") or 0) or _resolve_original_run_id([a.id for a in foreign_accounts])
        if not run_id:
            raise CommandError("Could not resolve --original-run-id; pass it explicitly.")

        if not ImportRun.objects.filter(pk=run_id).exists():
            raise CommandError(f"ImportRun {run_id} not found.")

        self.stdout.write(f"Original import run: {run_id}")
        if duplicates_only:
            self.stdout.write(self.style.WARNING("DUPLICATES-ONLY mode — skipping workbook sync."))
        elif workbook_path:
            self.stdout.write(f"Workbook: {workbook_path}")

        stats = {
            "excel_rows": 0,
            "matched_updated": 0,
            "already_correct": 0,
            "missing_rows": 0,
            "swept_from_foreign_amount": 0,
            "duplicates_flagged": 0,
            "transfer_fx_backfills": 0,
        }

        updated_entry_ids: set[int] = set()
        excel_signed_by_account: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))

        with transaction.atomic():
            if not duplicates_only and workbook_path:
                fx_buckets_by_code = build_fx_workbook_buckets_by_ledger_key(workbook_path)
                excel_by_code = excel_sums_by_account(workbook_path)
                for account in foreign_accounts:
                    code = account.code
                    excel_signed_by_account[account.id] = quantize(
                        Decimal(str((excel_by_code.get(code) or {}).get("signed_foreign_sum") or "0"))
                    )
                    stats["excel_rows"] += int((excel_by_code.get(code) or {}).get("row_count") or 0)

                    fx_buckets = fx_buckets_by_code.get(code, {})
                    pairs = pair_register_entries_to_workbook(
                        account,
                        run_id=run_id,
                        fx_buckets=fx_buckets,
                    )
                    paired_entry_ids = {entry.id for entry, _ in pairs}
                    for entry, wb_row in pairs:
                        side, _ledger = _signed_amount(wb_row.raw_payload.get("Amount") or "0")
                        signed_foreign = _signed_foreign_from_workbook(wb_row.fx_payload, side)
                        fx_fields = _parse_fx_fields(wb_row, account)
                        native = fx_fields.get("foreign_amount")
                        if native is None:
                            native = _unsigned(signed_foreign)
                        if (signed_foreign is None or signed_foreign == Decimal("0")) and (
                            native is None or native == Decimal("0")
                        ):
                            if _apply_zero_native(entry, dry_run):
                                self.stdout.write(
                                    f"  ZERO {code} entry {entry.id}: cleared native amount (FA=0)"
                                )
                                updated_entry_ids.add(entry.id)
                                stats["matched_updated"] += 1
                            else:
                                stats["already_correct"] += 1
                            continue

                        if _apply_from_workbook(
                            entry,
                            signed_foreign=signed_foreign,
                            amount_side=side,
                            native=native,
                            fx_fields=fx_fields,
                            dry_run=dry_run,
                        ):
                            self.stdout.write(
                                f"  SYNC {code} entry {entry.id}: "
                                f"side={side} amount->{native} "
                                f"(ledger key via raw row {entry.source_row_number})"
                            )
                            updated_entry_ids.add(entry.id)
                            stats["matched_updated"] += 1
                        else:
                            stats["already_correct"] += 1

                    for entry in BankRegisterEntry.objects.filter(
                        bank_account=account,
                        import_run_id=run_id,
                    ).iterator():
                        if entry.id in paired_entry_ids:
                            continue
                        stats["missing_rows"] += 1
                        self.stdout.write(
                            self.style.WARNING(
                                f"  MISSING {code} entry {entry.id} "
                                f"(sheet={entry.source_sheet_name} row={entry.source_row_number})"
                            )
                        )

            for account in foreign_accounts:
                if not duplicates_only:
                    for entry in BankRegisterEntry.objects.filter(bank_account=account).iterator():
                        if entry.id in updated_entry_ids:
                            continue
                        if is_gl_import_row(entry):
                            continue
                        foreign = entry.foreign_amount
                        if foreign is None:
                            continue
                        native = abs(Decimal(str(foreign))).quantize(TWO)
                        if native == Decimal("0"):
                            continue
                        current = abs(Decimal(str(entry.amount or "0"))).quantize(TWO)
                        if current == native:
                            continue
                        if not _is_history_row(entry) and entry.source_type not in (
                            BankRegisterEntry.SOURCE_MANUAL,
                            BankRegisterEntry.SOURCE_TRANSFER,
                        ):
                            continue
                        self.stdout.write(
                            f"  SWEEP {account.code} entry {entry.id}: "
                            f"amount {current} -> {native} (from foreign_amount)"
                        )
                        if not dry_run:
                            _apply_native_amount(entry, native)
                            entry.save(
                                update_fields=["amount", "foreign_amount", "foreign_debit", "foreign_credit"]
                            )
                        stats["swept_from_foreign_amount"] += 1

                restored = restore_gl_import_affects_balance(
                    account,
                    run_id=run_id,
                    dry_run=dry_run,
                )
                if restored:
                    self.stdout.write(f"  RESTORED gl affects_balance on {account.code}: {restored} rows")

                dup_reg = flag_duplicate_register_rows(
                    account,
                    run_id=run_id,
                    dry_run=dry_run,
                )
                stats["duplicates_flagged"] += dup_reg

                currency_by_code = _currency_id_by_code()
                for entry in BankRegisterEntry.objects.filter(
                    bank_account=account,
                    source_type=BankRegisterEntry.SOURCE_TRANSFER,
                ).iterator():
                    if not entry.source_id or (entry.entry_currency_id and entry.exchange_rate):
                        continue
                    transfer = (
                        BankTransfer.objects.select_related(
                            "from_account",
                            "from_account__currency",
                            "to_account",
                            "to_account__currency",
                            "currency",
                        )
                        .filter(pk=entry.source_id)
                        .first()
                    )
                    if not transfer:
                        continue
                    counter = (
                        transfer.to_account
                        if transfer.from_account_id == account.id
                        else transfer.from_account
                    )
                    ex_rate = Decimal(str(transfer.exchange_rate)) if transfer.exchange_rate else None
                    fx_cur, fx_rate = transfer_register_fx_fields(
                        leg_account=account,
                        counter_account=counter,
                        transfer_currency_code=transfer.currency.code if transfer.currency_id else HOME_CURRENCY,
                        exchange_rate=ex_rate,
                        currency_by_code=currency_by_code,
                    )
                    if fx_cur or fx_rate:
                        if not dry_run:
                            entry.entry_currency_id = fx_cur
                            entry.exchange_rate = fx_rate
                            entry.save(update_fields=["entry_currency_id", "exchange_rate"])
                        stats["transfer_fx_backfills"] += 1

                breakdown = account_balance_breakdown(account, run_id=run_id)
                excel_sum = excel_signed_by_account.get(account.id, Decimal("0")).quantize(TWO)
                ref = Decimal(str(account.reference_balance or account.starting_balance or "0")).quantize(TWO)
                expected = quantize(excel_sum + breakdown["live_app_sum"])
                self.stdout.write(
                    f"\n{account.code} ({account.currency.code if account.currency_id else '?'})"
                )
                self.stdout.write(f"  cumulative_balance={breakdown['cumulative_balance']}")
                self.stdout.write(f"  gl_import_sum={breakdown['gl_import_sum']}")
                self.stdout.write(f"  live_app_sum={breakdown['live_app_sum']}")
                self.stdout.write(f"  excel_foreign_sum={excel_sum}")
                self.stdout.write(f"  expected_total={expected} (excel + live)")
                self.stdout.write(f"  reference_balance={ref}")
                self.stdout.write(
                    f"  duplicates_flagged={dup_reg} live_rows_kept={breakdown['live_row_count']}"
                )
                if abs(breakdown["cumulative_balance"] - expected) > Decimal("0.01"):
                    self.stdout.write(
                        self.style.WARNING(
                            f"  WARN cumulative {breakdown['cumulative_balance']} != expected {expected}"
                        )
                    )

            if dry_run:
                transaction.set_rollback(True)

        self.stdout.write(
            self.style.SUCCESS(
                "Done. "
                f"excel_rows={stats['excel_rows']} "
                f"matched_updated={stats['matched_updated']} "
                f"already_correct={stats['already_correct']} "
                f"missing_rows={stats['missing_rows']} "
                f"swept={stats['swept_from_foreign_amount']} "
                f"duplicates_flagged={stats['duplicates_flagged']} "
                f"transfer_fx={stats['transfer_fx_backfills']} "
                f"({'applied' if not dry_run else 'dry-run'})"
            )
        )
