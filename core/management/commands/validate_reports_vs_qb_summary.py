"""Compare Balance Sheet and P&L totals against QuickBooks summary exports."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand

from core.financial_reports.balance_sheet import run_balance_sheet
from core.financial_reports.profit_loss import run_profit_loss
from core.financial_reports.schemas import BaseReportParams


def _parse_decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    text = str(value).replace(",", "").replace("E£", "").strip()
    if text.startswith("(") and text.endswith(")"):
        text = f"-{text[1:-1]}"
    try:
        return Decimal(text)
    except Exception:
        return None


def _read_qb_workbook_totals(workbook_path: Path) -> dict[str, Decimal | None]:
    """Best-effort read of QB GL Summary export totals from known sheet labels."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        return {}

    if not workbook_path.is_file():
        return {}

    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    totals: dict[str, Decimal | None] = {}
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row or 1, 500), values_only=True):
            if not row or len(row) < 2:
                continue
            label = str(row[0] or "").strip().lower()
            amount = _parse_decimal(row[1])
            if amount is None:
                continue
            if "total assets" in label:
                totals["total_assets"] = amount
            elif "net income" in label:
                totals["net_income"] = amount
    workbook.close()
    return totals


class Command(BaseCommand):
    help = "Diff Skyline BS/P&L totals vs QuickBooks summary workbook values for a date range."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--bs-total", type=str, default="", help="Expected QB balance sheet total assets (EGP).")
        parser.add_argument("--pl-net", type=str, default="", help="Expected QB net income for the period (EGP).")
        parser.add_argument("--from-date", type=str, default="2024-01-01")
        parser.add_argument("--to-date", type=str, default="")
        parser.add_argument("--as-of", type=str, default="", help="Balance sheet as-of date (defaults to --to-date).")
        parser.add_argument("--qb-workbook", type=str, default="", help="Optional QB GL Summary .xlsx path.")
        parser.add_argument("--tolerance", type=str, default="1.00")
        parser.add_argument("--fail-on-mismatch", action="store_true")

    def handle(self, *args, **options) -> None:
        tolerance = Decimal(str(options["tolerance"]))
        to_date = date.fromisoformat(options["to_date"]) if options["to_date"] else date.today()
        from_date = date.fromisoformat(options["from_date"])
        as_of = date.fromisoformat(options["as_of"]) if options["as_of"] else to_date

        bs = run_balance_sheet(BaseReportParams(report_id="balance_sheet", from_date=from_date, to_date=as_of))
        pl = run_profit_loss(BaseReportParams(report_id="profit_loss", from_date=from_date, to_date=to_date))

        live_assets = Decimal(str(bs["totals"]["total_assets"]))
        live_net = Decimal(str(pl["totals"]["net_income"]))
        self.stdout.write(f"Live total assets (as of {as_of}): {live_assets}")
        self.stdout.write(f"Live net income ({from_date} to {to_date}): {live_net}")
        if pl["totals"].get("gross_profit"):
            self.stdout.write(f"Live gross profit: {pl['totals']['gross_profit']}")

        workbook_path = Path(options["qb_workbook"]) if options["qb_workbook"] else None
        if workbook_path:
            wb_totals = _read_qb_workbook_totals(workbook_path)
            if wb_totals.get("total_assets") is not None and not options["bs_total"]:
                options["bs_total"] = str(wb_totals["total_assets"])
                self.stdout.write(f"QB workbook total assets: {wb_totals['total_assets']}")
            if wb_totals.get("net_income") is not None and not options["pl_net"]:
                options["pl_net"] = str(wb_totals["net_income"])
                self.stdout.write(f"QB workbook net income: {wb_totals['net_income']}")

        mismatches = 0
        if options["bs_total"]:
            expected = _parse_decimal(options["bs_total"])
            if expected is not None and abs(live_assets - expected) > tolerance:
                mismatches += 1
                self.stdout.write(self.style.ERROR(f"BS mismatch: live {live_assets} vs QB {expected}"))
            elif expected is not None:
                self.stdout.write(self.style.SUCCESS(f"BS OK within {tolerance}: {live_assets}"))

        if options["pl_net"]:
            expected = _parse_decimal(options["pl_net"])
            if expected is not None and abs(live_net - expected) > tolerance:
                mismatches += 1
                self.stdout.write(self.style.ERROR(f"P&L mismatch: live {live_net} vs QB {expected}"))
            elif expected is not None:
                self.stdout.write(self.style.SUCCESS(f"P&L OK within {tolerance}: {live_net}"))

        if mismatches and options["fail_on_mismatch"]:
            raise SystemExit(1)
