"""Validate Skyline bank account balances against a QuickBooks Account List CSV."""

from __future__ import annotations

import csv
import io
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import bank_services
from core.import_services.base import normalize_header, parse_decimal
from core.models import BankAccount, BankRegisterEntry

_TWO = Decimal("0.01")
_TOLERANCE = Decimal("0.01")


def _parse_account_list_csv(path: Path) -> dict[str, Decimal]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    header_idx = None
    headers: list[str] = []
    for idx, row in enumerate(rows[:40]):
        norms = {normalize_header(cell) for cell in row if cell}
        if "full_name" in norms or "account_full_name" in norms:
            if "total_balance" in norms or "balance" in norms:
                header_idx = idx
                headers = [normalize_header(c) for c in row]
                break
    if header_idx is None:
        raise CommandError("Could not locate Account List header row in CSV.")

    def col(name: str) -> int | None:
        for alias in (name, f"account_{name}"):
            if alias in headers:
                return headers.index(alias)
        return None

    number_idx = col("number")
    name_idx = col("full_name") or col("name")
    balance_idx = col("total_balance") or col("balance")
    if name_idx is None or balance_idx is None:
        raise CommandError("CSV must include Full name and Total balance columns.")

    expected: dict[str, Decimal] = {}
    for row in rows[header_idx + 1 :]:
        if len(row) <= max(i for i in (number_idx, name_idx, balance_idx) if i is not None):
            continue
        full_name = (row[name_idx] or "").strip()
        number = (row[number_idx] or "").strip() if number_idx is not None else ""
        if not full_name or full_name.upper() == "TOTAL":
            continue
        raw_balance = (row[balance_idx] or "").strip()
        if not raw_balance:
            balance = Decimal("0")
        else:
            parsed = parse_decimal(raw_balance)
            if parsed is None:
                continue
            balance = parsed.quantize(_TWO, rounding=ROUND_HALF_UP)
        code = number[:20] if number else full_name.split(":")[-1].strip()[:20]
        if code:
            expected[code] = balance
    return expected


class Command(BaseCommand):
    help = "Compare every bank account balance to QuickBooks Account List CSV Total balance."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--csv", required=True, help="Path to QuickBooks Account List CSV.")
        parser.add_argument(
            "--strict",
            action="store_true",
            help="Exit with code 1 when any account fails validation.",
        )
        parser.add_argument(
            "--coa-only",
            action="store_true",
            help="Expect computed balance to match CSV exactly (no register activity).",
        )

    def handle(self, *args, **options) -> None:
        csv_path = Path(options["csv"]).expanduser()
        if not csv_path.is_file():
            raise CommandError(f"CSV not found: {csv_path}")

        expected_by_code = _parse_account_list_csv(csv_path)
        accounts = list(
            BankAccount.objects.select_related("currency").filter(is_active=True).order_by("code")
        )
        failures = 0
        self.stdout.write(f"Validating {len(accounts)} active accounts against {csv_path.name}\n")

        for account in accounts:
            csv_balance = expected_by_code.get(account.code)
            computed = bank_services.compute_account_balance(account)
            register_count = BankRegisterEntry.objects.filter(bank_account=account).count()
            if csv_balance is None:
                self.stdout.write(
                    self.style.WARNING(
                        f"  {account.code} {account.name}: no CSV row - computed {computed} "
                        f"({account.currency.code if account.currency_id else '?'})"
                    )
                )
                continue

            delta = (computed - csv_balance).quantize(_TWO)
            ok = abs(delta) <= _TOLERANCE
            if options["coa_only"] and register_count > 0 and csv_balance == Decimal("0"):
                ok = False
                delta = computed

            status = self.style.SUCCESS("PASS") if ok else self.style.ERROR("FAIL")
            extra = ""
            if register_count and csv_balance == Decimal("0"):
                extra = f" register_rows={register_count}"
            self.stdout.write(
                f"  [{status}] {account.code} CSV={csv_balance} computed={computed} delta={delta}{extra}"
            )
            if not ok:
                failures += 1

        missing_in_skyline = sorted(set(expected_by_code) - {a.code for a in accounts})
        if missing_in_skyline:
            self.stdout.write(self.style.WARNING(f"\nCSV accounts missing in Skyline: {', '.join(missing_in_skyline[:20])}"))

        if failures:
            msg = f"{failures} account(s) failed validation."
            if options["strict"]:
                raise CommandError(msg)
            self.stdout.write(self.style.ERROR(msg))
        else:
            self.stdout.write(self.style.SUCCESS("All matched accounts within tolerance."))
