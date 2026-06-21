"""Validate GL all-accounts workbook row counts and bill AP simulation."""

from __future__ import annotations

import csv
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.console_safe import console_safe, safe_write
from core.import_services.gl_workbook_analyze import analyze_workbook
from core.import_services.gl_workbook_ap_simulator import simulate_workbook_ap_from_file
from core.import_services.gl_workbook_reconcile import reconcile_import_run
from core.import_services.gl_workbook_summary import build_account_reconciliation, parse_summary_sheet
from core.models import Bill, BankAccount, ImportRun
from core.reference_balance_services import validate_projects_master_count, validate_suppliers_master_count
from django.core.management.base import BaseCommand, CommandError


def _dec(value: str | Decimal) -> Decimal:
    return Decimal(str(value or "0")).quantize(Decimal("0.01"))


def _aggregate_bill_tolerance(base: Decimal) -> Decimal:
    """Paid/unpaid workbook totals may drift slightly when summing many native amounts."""
    return max(base, Decimal("1"))


def _db_bill_summary() -> dict[str, int | str | list]:
    paid_qs = Bill.objects.filter(balance_due__lte=0)
    unpaid_qs = Bill.objects.filter(balance_due__gt=0)
    paid_total = sum(_dec(b.total) for b in paid_qs.only("total", "balance_due", "currency_id"))
    unpaid_total = sum(_dec(b.balance_due) for b in unpaid_qs.only("balance_due", "currency_id"))
    unpaid_by_supplier: list[dict[str, str]] = []
    for bill in unpaid_qs.select_related("supplier", "currency").order_by("supplier__display_name"):
        unpaid_by_supplier.append(
            {
                "supplier_name": bill.supplier.display_name,
                "open_native": str(_dec(bill.balance_due)),
                "currency_code": bill.currency.code if bill.currency_id else "EGP",
            }
        )
    return {
        "paid_bill_count": paid_qs.count(),
        "paid_bill_total_egp_native": str(paid_total),
        "unpaid_bill_count": unpaid_qs.count(),
        "unpaid_bill_total_egp_native": str(unpaid_total),
        "unpaid_by_supplier": unpaid_by_supplier,
        "total_bills": Bill.objects.count(),
    }


def _validate_masters(masters_dir: Path) -> tuple[list[str], dict[str, Any]]:
    failures: list[str] = []
    info: dict[str, Any] = {}

    projects_result = validate_projects_master_count(masters_dir)
    info["projects"] = projects_result
    if projects_result.get("error"):
        failures.append(str(projects_result["error"]))
    elif projects_result.get("missing_db_count"):
        failures.append(f"projects missing in DB: {projects_result['missing_db_count']}")
    info["projects_expected"] = projects_result.get("expected_count")
    info["projects_db"] = projects_result.get("db_count")

    suppliers_path = masters_dir / "Suppliers.xls"
    if not suppliers_path.is_file():
        for alt in ("Suppliers.xlsx", "suppliers.xls"):
            p = masters_dir / alt
            if p.is_file():
                suppliers_path = p
                break
    if suppliers_path.is_file():
        suppliers_result = validate_suppliers_master_count(suppliers_path)
        info["suppliers"] = suppliers_result
        if suppliers_result.get("missing_db_count"):
            failures.append(f"suppliers missing in DB: {suppliers_result['missing_db_count']}")
        info["suppliers_expected"] = suppliers_result.get("expected_count")
        info["suppliers_db"] = suppliers_result.get("db_count")
    else:
        failures.append(f"Suppliers file not found in {masters_dir}")

    coa_count = BankAccount.objects.filter(is_active=True).count()
    info["coa_db"] = coa_count
    if coa_count < 200:
        failures.append(f"COA accounts in DB too low: {coa_count} (expected ~230)")

    return failures, info


def _write_report_csv(
    path: Path,
    *,
    account_rows: list[dict[str, Any]],
    analysis,
    sim: dict[str, Any],
    masters_info: dict[str, Any],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["section", "key", "value", "detail"])
        writer.writerow(["masters", "projects_expected", masters_info.get("projects_expected"), ""])
        writer.writerow(["masters", "projects_db", masters_info.get("projects_db"), ""])
        writer.writerow(["masters", "suppliers_expected", masters_info.get("suppliers_expected"), ""])
        writer.writerow(["masters", "suppliers_db", masters_info.get("suppliers_db"), ""])
        writer.writerow(["masters", "coa_db", masters_info.get("coa_db"), ""])
        writer.writerow([])
        writer.writerow(
            [
                "account",
                "account_code",
                "account_label",
                "sheet_name",
                "summary_tx",
                "parsed_tx",
                "tx_delta",
                "summary_amount",
                "amount_sum",
                "amount_delta",
            ]
        )
        for row in account_rows:
            writer.writerow(
                [
                    "account",
                    row["account_code"],
                    row["account_label"],
                    row["sheet_name"],
                    row["summary_tx"],
                    row["parsed_tx"],
                    row["tx_delta"],
                    row["summary_net"],
                    row["parsed_net"],
                    row["net_delta"],
                ]
            )
        writer.writerow([])
        writer.writerow(["global_types", "type", "count"])
        for tx_type, count in analysis.types_global.most_common():
            writer.writerow(["global_type", tx_type, count])
        writer.writerow([])
        writer.writerow(["customer_rows", analysis.rows_with_customer, ""])
        for tx_type, count in analysis.customer_type_counts.most_common():
            writer.writerow(["customer_type", tx_type, count])
        writer.writerow([])
        writer.writerow(["supplier_rows", analysis.rows_with_supplier, ""])
        for tx_type, count in analysis.supplier_type_counts.most_common():
            writer.writerow(["supplier_type", tx_type, count])
        writer.writerow([])
        writer.writerow(["bills", "total_events", sim.get("total_bill_events"), ""])
        writer.writerow(["bills", "paid_egp_count", sim.get("paid_bill_count_egp"), sim.get("paid_bill_total_egp_native")])
        writer.writerow(["bills", "paid_usd_count", sim.get("paid_bill_count_usd"), sim.get("paid_bill_total_usd_native")])
        writer.writerow(["bills", "paid_native_combined", sim.get("paid_bill_total_native_combined"), "EGP+USD direct sum"])
        writer.writerow(["bills", "paid_egp_fx_converted", sim.get("paid_bill_total_egp_converted"), "optional FX"])
        writer.writerow(["bills", "unpaid_upscale_count", sim.get("unpaid_upscale_count"), sim.get("unpaid_upscale_total_egp")])
        writer.writerow(["bills", "partial_paid_closed", sim.get("validation_closed_as_paid_count"), "closed as paid"])


class Command(BaseCommand):
    help = "Validate GL all-accounts workbook: masters, per-account counts, types, bills."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", required=True, type=str, help="GL all-accounts workbook (.xlsx)")
        parser.add_argument("--masters-dir", type=str, default="", help="QB-Data dir for masters cross-check.")
        parser.add_argument("--pre-import", action="store_true", help="Full pre-import report (recommended).")
        parser.add_argument("--full-report", action="store_true", help="Alias for --pre-import.")
        parser.add_argument("--report-file", type=str, default="", help="Write CSV audit report.")
        parser.add_argument("--compare-db", action="store_true", help="Compare workbook simulation to Bill table.")
        parser.add_argument("--run-id", type=int, default=0, help="ImportRun id for row-count reconcile.")
        parser.add_argument("--sheet-limit", type=int, default=0, help="Limit sheets parsed (smoke).")
        parser.add_argument("--expect-paid-bills", type=int, default=0, help="Expected paid bill count (0=skip).")
        parser.add_argument("--expect-paid-total", type=str, default="", help="Legacy: EGP paid native total.")
        parser.add_argument(
            "--expect-paid-total-egp-converted",
            type=str,
            default="",
            help="Expected paid bill total: native EGP paid + native USD paid (no FX conversion).",
        )
        parser.add_argument(
            "--expect-paid-total-fx-converted",
            type=str,
            default="",
            help="Optional: paid total with USD converted via DB rate (diagnostic only).",
        )
        parser.add_argument("--expect-unpaid-bills", type=int, default=0, help="Expected unpaid bill count (all).")
        parser.add_argument("--expect-unpaid-upscale", type=int, default=0, help="Expected Up Scale EGP unpaid count.")
        parser.add_argument("--expect-unpaid-total", type=str, default="", help="Expected Up Scale unpaid EGP total.")
        parser.add_argument("--expect-unpaid-vendor", type=str, default="", help="Vendor name check for unpaid.")
        parser.add_argument("--tolerance", type=str, default="0.01", help="Amount tolerance.")

    def handle(self, *args, **options) -> None:
        workbook_path = Path(options["file"]).expanduser()
        if not workbook_path.is_file():
            raise CommandError(f"Workbook not found: {workbook_path}")

        pre_import = bool(options.get("pre_import") or options.get("full_report"))
        sheet_limit = int(options.get("sheet_limit") or 0) or None
        tolerance = _dec(str(options.get("tolerance") or "0.01"))
        failures: list[str] = []
        warnings: list[str] = []
        masters_info: dict[str, Any] = {}

        if options.get("masters_dir"):
            masters_dir = Path(options["masters_dir"]).expanduser()
            master_failures, masters_info = _validate_masters(masters_dir)
            failures.extend(master_failures)
            if pre_import:
                safe_write(
                    self.stdout,
                    f"Masters — projects: {masters_info.get('projects_db')}/{masters_info.get('projects_expected')} | "
                    f"suppliers: {masters_info.get('suppliers_db')}/{masters_info.get('suppliers_expected')} | "
                    f"COA: {masters_info.get('coa_db')}",
                )

        summary_rows = parse_summary_sheet(workbook_path)
        analysis = analyze_workbook(workbook_path, sheet_limit=sheet_limit)
        account_rows = build_account_reconciliation(
            summary_rows,
            analysis.rows_by_sheet,
            analysis.net_by_sheet,
        )

        if pre_import:
            self.stdout.write(f"=== TOTAL ROWS: {analysis.total_rows} across {len(analysis.rows_by_sheet)} sheets ===")
            self.stdout.write(
                "=== PER ACCOUNT (code | summary_tx | parsed_tx | tx_d | summary_amt | amount_sum | amt_d | label) ==="
            )
            for row in account_rows:
                tx_flag = " !" if row.get("sheet_name") and row["tx_delta"] != 0 else ""
                amt_flag = " !" if row.get("sheet_name") and _dec(row["net_delta"]) != 0 else ""
                line = (
                    f"{row['account_code']:6} {row['summary_tx']:5} {row['parsed_tx']:5} {row['tx_delta']:4}{tx_flag} "
                    f"{row['summary_net']:>14} {row['parsed_net']:>14} {row['net_delta']:>10}{amt_flag} | "
                    f"{console_safe(row['account_label'][:45])}"
                )
                safe_write(self.stdout, line + "\n")
            self.stdout.write("")
            self.stdout.write("=== TRANSACTION TYPES (workbook-wide) ===")
            for tx_type, count in analysis.types_global.most_common():
                self.stdout.write(f"  {count:6} {tx_type}")
            self.stdout.write("")
            self.stdout.write(f"=== CUSTOMER/PROJECT rows: {analysis.rows_with_customer} ===")
            for tx_type, count in analysis.customer_type_counts.most_common():
                self.stdout.write(f"  {count:6} {tx_type}")
            self.stdout.write("")
            self.stdout.write(f"=== SUPPLIER/VENDOR rows: {analysis.rows_with_supplier} ===")
            for tx_type, count in analysis.supplier_type_counts.most_common():
                self.stdout.write(f"  {count:6} {tx_type}")
            for sheet_name in sorted(analysis.rows_by_sheet.keys()):
                if "2110" in sheet_name or "payable" in sheet_name.lower():
                    self.stdout.write(f"--- AP sheet types: {sheet_name} ---")
                    for tx_type, count in analysis.types_by_sheet.get(sheet_name, Counter()).most_common():
                        self.stdout.write(f"    {count:6} {tx_type}")
        else:
            self.stdout.write(
                f"Workbook data rows: {analysis.total_rows} across {len(analysis.rows_by_sheet)} account sheet(s)."
            )

        tx_mismatches = [r for r in account_rows if r.get("sheet_name") and r["tx_delta"] != 0]
        summary_only = [r for r in account_rows if not r.get("sheet_name") and r["summary_tx"] > 0]
        if tx_mismatches:
            failures.append(f"account_tx_mismatch count={len(tx_mismatches)}")
            if not pre_import:
                for row in tx_mismatches[:10]:
                    self.stdout.write(self.style.WARNING(f"  mismatch {row['account_code']} delta={row['tx_delta']}"))
        if summary_only:
            warnings.append(
                f"Summary-only accounts (no sheet tab): {len(summary_only)} rows skipped for tx/amount reconcile"
            )

        sim = simulate_workbook_ap_from_file(
            workbook_path,
            sheet_limit=sheet_limit,
            validation_close_open_except_upscale_egp=True,
        )
        self.stdout.write("")
        self.stdout.write("=== BILLS (2-filter: type=Bill + Distribution contains Accounts Payable) ===")
        self.stdout.write(f"  Bill events: {sim['total_bill_events']}")
        self.stdout.write(
            f"  Paid EGP: {sim['paid_bill_count_egp']} bills, {sim['paid_bill_total_egp_native']} EGP"
        )
        self.stdout.write(
            f"  Paid USD: {sim['paid_bill_count_usd']} bills, {sim['paid_bill_total_usd_native']} USD"
        )
        self.stdout.write(
            f"  Paid sum (EGP + USD, no FX): {sim['paid_bill_total_native_combined']}"
        )
        self.stdout.write(
            f"  Unpaid Up Scale EGP: {sim['unpaid_upscale_count']} bills, {sim['unpaid_upscale_total_egp']} EGP"
        )
        validation_closed = int(sim.get("validation_closed_as_paid_count") or 0)
        if validation_closed:
            self.stdout.write(
                f"  Open bills closed as paid (validation): {validation_closed}"
            )

        report_path = str(options.get("report_file") or "").strip()
        if report_path:
            _write_report_csv(
                Path(report_path),
                account_rows=account_rows,
                analysis=analysis,
                sim=sim,
                masters_info=masters_info,
            )
            self.stdout.write(f"Report written: {report_path}")

        run_id = int(options.get("run_id") or 0)
        if run_id:
            run = ImportRun.objects.filter(pk=run_id).first()
            if not run:
                raise CommandError(f"ImportRun {run_id} not found.")
            reconcile = reconcile_import_run(run, workbook_path=workbook_path)
            self.stdout.write(
                f"ImportRun {run_id}: staged={reconcile.summary['rows_staged']} "
                f"quarantined={reconcile.summary['rows_quarantined']} "
                f"row_count_mismatches={reconcile.summary.get('row_count_mismatches', 0)}"
            )

        if options.get("compare_db"):
            db = _db_bill_summary()
            self.stdout.write(
                f"DB bills: total={db['total_bills']} paid={db['paid_bill_count']} unpaid={db['unpaid_bill_count']}"
            )

        expect_paid = int(options.get("expect_paid_bills") or 0)
        if expect_paid and int(sim["paid_bill_count"]) != expect_paid:
            failures.append(f"expected paid bills {expect_paid}, got {sim['paid_bill_count']}")

        expect_converted = str(options.get("expect_paid_total_egp_converted") or "").strip()
        if not expect_converted:
            expect_converted = str(options.get("expect_paid_total") or "").strip()
        if expect_converted:
            got_native = sim["paid_bill_total_native_combined"]
            bill_tol = _aggregate_bill_tolerance(tolerance)
            if abs(_dec(got_native) - _dec(expect_converted)) > bill_tol:
                failures.append(
                    f"expected paid native combined {expect_converted}, got {got_native}"
                )

        expect_fx = str(options.get("expect_paid_total_fx_converted") or "").strip()
        if expect_fx:
            if abs(_dec(sim["paid_bill_total_egp_converted"]) - _dec(expect_fx)) > tolerance:
                failures.append(
                    f"expected paid FX-converted {expect_fx}, got {sim['paid_bill_total_egp_converted']}"
                )

        expect_upscale = int(options.get("expect_unpaid_upscale") or 0)
        if expect_upscale and int(sim["unpaid_upscale_count"]) != expect_upscale:
            failures.append(f"expected unpaid upscale {expect_upscale}, got {sim['unpaid_upscale_count']}")

        expect_unpaid_total = str(options.get("expect_unpaid_total") or "").strip()
        if expect_unpaid_total:
            bill_tol = _aggregate_bill_tolerance(tolerance)
            if abs(_dec(sim["unpaid_upscale_total_egp"]) - _dec(expect_unpaid_total)) > bill_tol:
                failures.append(
                    f"expected unpaid upscale total {expect_unpaid_total}, got {sim['unpaid_upscale_total_egp']}"
                )

        expect_unpaid = int(options.get("expect_unpaid_bills") or 0)
        if expect_unpaid and int(sim["unpaid_bill_count"]) != expect_unpaid:
            failures.append(f"expected unpaid bills {expect_unpaid}, got {sim['unpaid_bill_count']}")

        for msg in warnings:
            safe_write(self.stdout, f"WARN — {console_safe(msg)}\n", self.style.WARNING)

        if failures:
            for msg in failures:
                safe_write(self.stdout, f"FAIL — {console_safe(msg)}\n", self.style.ERROR)
            raise CommandError("GL workbook validation failed.")

        if pre_import:
            safe_write(self.stdout, "PASS — safe to import (pre-import validation OK).", self.style.SUCCESS)
        else:
            safe_write(self.stdout, "PASS — GL workbook validation OK.", self.style.SUCCESS)
