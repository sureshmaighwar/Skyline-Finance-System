"""Optional: backfill transfer FX metadata on foreign-account register rows.

Balance display for foreign COA accounts is handled at runtime in
``core.bank_services`` (QuickBooks reference + live app transactions only).
No Excel/file reset is required.
"""

from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from core.bank_services import HOME_CURRENCY, _is_true_foreign_account
from core.models import BankAccount, BankRegisterEntry, BankTransfer
from core.register_posting_services import _currency_id_by_code, transfer_register_fx_fields


class Command(BaseCommand):
    help = (
        "Optional FX metadata backfill for foreign-account transfer register rows. "
        "Bank balances do NOT need a file reset — foreign COA balances already use "
        "QuickBooks reference + live app transactions only."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--account-code", type=str, default="", help="Limit to one COA code.")
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Apply FX backfills (default is dry-run preview).",
        )

    def handle(self, *args, **options) -> None:
        code_filter = (options.get("account_code") or "").strip()
        dry_run = not options.get("confirm")
        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN — pass --confirm to apply FX backfills."))

        qs = BankAccount.objects.filter(is_active=True).select_related("currency")
        if code_filter:
            qs = qs.filter(code=code_filter)

        currency_by_code = _currency_id_by_code()
        repaired_fx = 0

        with transaction.atomic():
            for account in qs:
                if not _is_true_foreign_account(account):
                    continue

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
                    ex_rate = (
                        Decimal(str(transfer.exchange_rate))
                        if transfer.exchange_rate
                        else None
                    )
                    fx_cur, fx_rate = transfer_register_fx_fields(
                        leg_account=account,
                        counter_account=counter,
                        transfer_currency_code=transfer.currency.code if transfer.currency_id else HOME_CURRENCY,
                        exchange_rate=ex_rate,
                        currency_by_code=currency_by_code,
                    )
                    if fx_cur or fx_rate:
                        self.stdout.write(
                            f"  {account.code} transfer entry {entry.id}: "
                            f"FX entry_currency={fx_cur} rate={fx_rate}"
                        )
                        if not dry_run:
                            entry.entry_currency_id = fx_cur
                            entry.exchange_rate = fx_rate
                            entry.save(update_fields=["entry_currency_id", "exchange_rate"])
                        repaired_fx += 1

            if dry_run:
                transaction.set_rollback(True)

        self.stdout.write(
            self.style.SUCCESS(
                f"Done. transfer_fx_backfills={repaired_fx} "
                f"({'applied' if not dry_run else 'dry-run'})"
            )
        )
