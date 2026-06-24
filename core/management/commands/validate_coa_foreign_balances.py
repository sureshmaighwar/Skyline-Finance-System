"""Post-enrichment validation for FX coverage and foreign-account balance rollups."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from core.bank_services import _bulk_manual_balance_deltas, _display_bank_balance, serialize_bank_account_list
from core.coa_balance_validation_services import _load_fx_summary_expectations
from core.console_safe import safe_write
from core.import_services.base import parse_decimal
from core.import_services.gl_foreign_account_classifier import is_true_foreign_account
from core.import_services.gl_foreign_workbook_parser import (
    iter_foreign_workbook_rows,
    iter_summary_validation_rows,
    sheet_account_code,
)
from core.import_services.gl_workbook_summary import extract_account_code
from core.models import BankAccount, BankRegisterEntry, ImportRun

TWO = Decimal("0.01")


def _summary_foreign_balance(workbook_path: Path, account_code: str) -> Decimal | None:
    """Ending foreign balance from FX workbook Summary tab."""
    for row in iter_summary_validation_rows(workbook_path):
        code = extract_account_code(row.account_code or "") or (row.account_code or "").strip()
        if code == account_code:
            parsed = parse_decimal(row.ending_foreign_balance or "")
            if parsed is not None:
                return parsed.quantize(TWO)
    return None


def _workbook_foreign_expectation(workbook_path: Path, account_code: str) -> dict[str, Decimal | None]:
    """Signed Foreign Amount sum and Summary ending balance from workbook."""
    summary_expected = _summary_foreign_balance(workbook_path, account_code)
    signed_sum = Decimal("0")
    has_foreign = False
    last_balance: Decimal | None = None
    for row in iter_foreign_workbook_rows(workbook_path):
        if sheet_account_code(row.sheet_name) != account_code:
            continue
        raw_foreign = parse_decimal(row.fx_payload.get("Foreign Amount") or row.raw_payload.get("Foreign Amount") or "")
        if raw_foreign is not None:
            signed_sum += raw_foreign
            has_foreign = True
        bal_raw = (row.raw_payload.get("Balance") or "").strip().replace(",", "")
        if bal_raw:
            try:
                last_balance = Decimal(bal_raw).quantize(TWO)
            except Exception:
                pass
    if summary_expected is not None:
        expected = summary_expected
    elif has_foreign:
        expected = signed_sum.quantize(TWO)
    else:
        expected = last_balance
    return {
        "expected": expected,
        "workbook_summary_foreign": summary_expected,
        "workbook_signed_foreign_sum": signed_sum.quantize(TWO) if has_foreign else None,
        "workbook_last_balance": last_balance,
    }


def _register_foreign_diagnostics(account: BankAccount, *, run_id: int) -> dict[str, str]:
    qs = BankRegisterEntry.objects.filter(bank_account=account, import_run_id=run_id, affects_balance=True)
    sum_amount = Decimal("0")
    sum_foreign_signed = Decimal("0")
    for entry in qs.only("side", "amount", "foreign_amount").iterator(chunk_size=500):
        amount = Decimal(str(entry.amount or "0"))
        if entry.side == "debit":
            sum_amount += amount
        else:
            sum_amount -= amount
        if entry.foreign_amount is not None:
            foreign_mag = abs(Decimal(str(entry.foreign_amount)))
            if entry.side == "debit":
                sum_foreign_signed += foreign_mag
            else:
                sum_foreign_signed -= foreign_mag
    return {
        "sum_amount_egp_signed": str(sum_amount.quantize(TWO)),
        "sum_foreign_signed": str(sum_foreign_signed.quantize(TWO)),
    }


class Command(BaseCommand):
    help = "Validate FX coverage and foreign-account cumulative balances after enrichment."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", required=True, help="Path to FX enrichment workbook (.xlsx).")
        parser.add_argument("--organization-id", type=int, default=1)
        parser.add_argument("--original-run-id", type=int, required=True)
        parser.add_argument(
            "--require-full-fx-coverage",
            action="store_true",
            help="Fail when any register row on the run lacks exchange_rate or foreign_amount.",
        )
        parser.add_argument(
            "--report",
            default="DOCS/exports/fx_enrichment_mismatches.csv",
            help="CSV path for mismatch details.",
        )
        parser.add_argument("--tolerance", default="0.01", help="Balance comparison tolerance.")

    def handle(self, *args, **options) -> None:
        workbook = Path(options["file"]).expanduser().resolve()
        if not workbook.is_file():
            raise CommandError(f"Workbook not found: {workbook}")

        run_id = int(options["original_run_id"])
        org_id = int(options["organization_id"])
        run = ImportRun.objects.filter(pk=run_id, organization_id=org_id).first()
        if not run:
            raise CommandError(f"ImportRun {run_id} not found.")

        tolerance = Decimal(str(options["tolerance"]))
        mismatches: list[dict[str, str]] = []
        diagnostics: list[dict[str, str]] = []
        fx_summary_map = _load_fx_summary_expectations(workbook)

        register_qs = BankRegisterEntry.objects.filter(import_run_id=run_id)
        register_total = register_qs.count()
        missing_fx = register_qs.filter(
            Q(exchange_rate__isnull=True) | Q(foreign_amount__isnull=True)
        ).count()

        if options.get("require_full_fx_coverage") and missing_fx:
            mismatches.append(
                {
                    "check": "register_rows_missing_fx",
                    "expected": "0",
                    "actual": str(missing_fx),
                    "detail": f"run_id={run_id}",
                }
            )

        foreign_accounts = list(
            BankAccount.objects.filter(is_active=True)
            .select_related("currency")
            .order_by("code")
        )
        account_ids = [a.id for a in foreign_accounts if is_true_foreign_account(a)]
        deltas = _bulk_manual_balance_deltas(account_ids)

        for account in foreign_accounts:
            if not is_true_foreign_account(account):
                continue
            delta = deltas.get(account.id, Decimal("0"))
            display = _display_bank_balance(account, delta)
            wb = _workbook_foreign_expectation(workbook, account.code)
            expected = fx_summary_map.get(account.code)
            if expected is None:
                expected = wb.get("expected")
            reg_diag = _register_foreign_diagnostics(account, run_id=run_id)
            diagnostics.append(
                {
                    "code": account.code,
                    "rollup_delta": str(display),
                    "workbook_summary_foreign": str(wb.get("workbook_summary_foreign") or ""),
                    "workbook_signed_foreign_sum": str(wb.get("workbook_signed_foreign_sum") or ""),
                    "workbook_last_balance": str(wb.get("workbook_last_balance") or ""),
                    **reg_diag,
                }
            )
            if expected is None:
                continue
            if abs(display - expected) > tolerance:
                mismatches.append(
                    {
                        "check": "foreign_cumulative_vs_workbook",
                        "code": account.code,
                        "expected": str(expected),
                        "actual": str(display),
                        "detail": (
                            f"rollup={display} summary={wb.get('workbook_summary_foreign')} "
                            f"workbook_sum={wb.get('workbook_signed_foreign_sum')} "
                            f"last_balance={wb.get('workbook_last_balance')} "
                            f"register_foreign_sum={reg_diag['sum_foreign_signed']}"
                        ),
                    }
                )

            api = serialize_bank_account_list(account, manual_delta=delta)
            if api["bank_balance"] != api["quickbooks_balance"]:
                mismatches.append(
                    {
                        "check": "bank_vs_quickbooks_balance",
                        "code": account.code,
                        "expected": api["bank_balance"],
                        "actual": api["quickbooks_balance"],
                        "detail": "API columns should match after enrichment",
                    }
                )

        summary = {
            "register_rows_total": register_total,
            "register_rows_missing_fx": missing_fx,
            "foreign_accounts_checked": len(account_ids),
            "mismatch_count": len(mismatches),
            "diagnostics": diagnostics[:20],
        }
        safe_write(self.stdout, json.dumps(summary, indent=2, default=str))

        report_path = Path(options["report"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with report_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=["check", "code", "expected", "actual", "detail"],
                extrasaction="ignore",
            )
            writer.writeheader()
            for row in mismatches:
                writer.writerow(row)
        safe_write(self.stdout, f"Wrote mismatch report: {report_path}")

        if mismatches:
            raise CommandError(f"Validation failed with {len(mismatches)} mismatch(es).")

        safe_write(self.stdout, self.style.SUCCESS("COA foreign balance validation passed."))
