"""Audit per-sheet Foreign Amount sums in FX workbook vs register balances."""

from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count

from core.bank_services import _is_true_foreign_account
from core.foreign_register_audit import (
    account_balance_breakdown,
    excel_sums_by_account,
    resolve_fx_workbook_path,
    summary_ending_by_account,
)
from core.models import BankAccount, BankRegisterEntry, ImportRun

TWO = Decimal("0.01")


def _resolve_run_id(account_ids: list[int], explicit: int) -> int:
    if explicit:
        return explicit
    row = (
        BankRegisterEntry.objects.filter(bank_account_id__in=account_ids, import_run_id__isnull=False)
        .values("import_run_id")
        .annotate(c=Count("id"))
        .order_by("-c")
        .first()
    )
    if not row:
        raise CommandError("Could not resolve import run id; pass --original-run-id.")
    return int(row["import_run_id"])


class Command(BaseCommand):
    help = "Compare FX workbook Foreign Amount sums per account sheet to register balances."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", default="", help="FX workbook path.")
        parser.add_argument(
            "--original-run-id",
            type=int,
            default=0,
            help="GL import run id for register GL/live split.",
        )
        parser.add_argument(
            "--report",
            default="DOCS/exports/foreign_workbook_account_sums.csv",
            help="Output CSV path.",
        )
        parser.add_argument("--account-code", default="", help="Limit to one COA code.")

    def handle(self, *args, **options) -> None:
        try:
            workbook_path = resolve_fx_workbook_path(options.get("file") or "")
        except FileNotFoundError as exc:
            raise CommandError(str(exc)) from exc

        code_filter = (options.get("account_code") or "").strip()
        report_path = Path(options["report"])

        accounts_qs = BankAccount.objects.filter(is_active=True).select_related("currency").order_by("code")
        if code_filter:
            accounts_qs = accounts_qs.filter(code=code_filter)

        accounts = list(accounts_qs)
        foreign_accounts = [a for a in accounts if _is_true_foreign_account(a)]
        run_id = _resolve_run_id([a.id for a in foreign_accounts], int(options.get("original_run_id") or 0))
        if not ImportRun.objects.filter(pk=run_id).exists():
            raise CommandError(f"ImportRun {run_id} not found.")

        excel_by_code = excel_sums_by_account(workbook_path)
        summary_by_code = summary_ending_by_account(workbook_path)

        rows: list[dict[str, str]] = []

        for code, excel in sorted(excel_by_code.items()):
            account = next((a for a in accounts if a.code == code), None)
            excel_sum = Decimal(str(excel["signed_foreign_sum"])).quantize(TWO)
            summary_end = summary_by_code.get(code)
            row: dict[str, str] = {
                "account_code": code,
                "sheet_name": str(excel.get("sheet_name") or ""),
                "excel_row_count": str(excel.get("row_count") or 0),
                "excel_signed_foreign_sum": str(excel_sum),
                "summary_ending_foreign": str(summary_end) if summary_end is not None else "",
                "currency_code": account.currency.code if account and account.currency_id else "",
                "db_cumulative_balance": "",
                "db_gl_import_sum": "",
                "db_live_app_sum": "",
                "db_row_count": "",
                "duplicate_candidates": "",
                "reference_balance": "",
                "match_excel": "",
            }
            if account:
                breakdown = account_balance_breakdown(account, run_id=run_id)
                cumulative = breakdown["cumulative_balance"]
                row.update(
                    {
                        "db_cumulative_balance": str(cumulative),
                        "db_gl_import_sum": str(breakdown["gl_import_sum"]),
                        "db_live_app_sum": str(breakdown["live_app_sum"]),
                        "db_row_count": str(
                            int(breakdown["gl_row_count"]) + int(breakdown["live_row_count"])
                        ),
                        "duplicate_candidates": str(breakdown["duplicate_candidates"]),
                        "reference_balance": str(account.reference_balance or "0"),
                        "match_excel": "yes"
                        if abs(cumulative - excel_sum) <= TWO
                        else "no",
                    }
                )
            rows.append(row)

        for account in foreign_accounts:
            if account.code in excel_by_code:
                continue
            breakdown = account_balance_breakdown(account, run_id=run_id)
            rows.append(
                {
                    "account_code": account.code,
                    "sheet_name": "",
                    "excel_row_count": "0",
                    "excel_signed_foreign_sum": "0.00",
                    "summary_ending_foreign": "",
                    "currency_code": account.currency.code if account.currency_id else "",
                    "db_cumulative_balance": str(breakdown["cumulative_balance"]),
                    "db_gl_import_sum": str(breakdown["gl_import_sum"]),
                    "db_live_app_sum": str(breakdown["live_app_sum"]),
                    "db_row_count": str(
                        int(breakdown["gl_row_count"]) + int(breakdown["live_row_count"])
                    ),
                    "duplicate_candidates": str(breakdown["duplicate_candidates"]),
                    "reference_balance": str(account.reference_balance or "0"),
                    "match_excel": "n/a",
                }
            )

        report_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = list(rows[0].keys()) if rows else []
        with report_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        self.stdout.write(f"Workbook: {workbook_path}")
        self.stdout.write(f"Import run: {run_id}")
        self.stdout.write(f"Wrote {len(rows)} rows to {report_path}")
        for row in rows:
            flag = ""
            if row.get("match_excel") == "no":
                flag = " MISMATCH"
            self.stdout.write(
                f"  {row['account_code']}: excel={row['excel_signed_foreign_sum']} "
                f"db={row['db_cumulative_balance'] or '—'} "
                f"gl={row['db_gl_import_sum'] or '—'} live={row['db_live_app_sum'] or '—'}"
                f"{flag}"
            )
