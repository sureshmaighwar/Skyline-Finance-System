"""Tests for GL workbook summary and pre-import analysis."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase

from core.import_services.gl_transaction_router import is_ap_bill_source_row, is_ap_payment_source_row, preview_route
from core.import_services.gl_workbook_ap_simulator import simulate_workbook_ap_from_file
from core.import_services.gl_workbook_summary import (
    build_account_reconciliation,
    extract_account_code,
    parse_summary_sheet,
    SummaryAccountRow,
)


class ApBillSourceRowTests(SimpleTestCase):
    def test_ap_distribution_required(self) -> None:
        self.assertTrue(is_ap_bill_source_row("Bill", "21100 Accounts Payable (A/P)"))
        self.assertFalse(is_ap_bill_source_row("Bill", "61000 Expenses"))
        self.assertFalse(is_ap_bill_source_row("Expense", "21100 Accounts Payable (A/P)"))

    def test_preview_route_skips_non_ap_bill(self) -> None:
        meta = preview_route(
            {
                "transaction_type": "Bill",
                "distribution_account": "61000 Expenses",
                "bank_account_code": "61000",
                "entry_date": "2026-01-01",
                "amount": "100",
                "side": "debit",
                "num": "1",
            },
            update_existing=False,
            skip_duplicates=False,
        )
        self.assertEqual(meta["target_document"], "skip")

    def test_bank_cheque_routes_to_bill_payment(self) -> None:
        self.assertTrue(
            is_ap_payment_source_row(
                "Cheque",
                sheet_name="11101 Cash on hand EGP",
                split_label="21100 Accounts Payable",
            )
        )
        meta = preview_route(
            {
                "transaction_type": "Cheque",
                "section_account": "11101 Cash on hand EGP",
                "distribution_account": "21100 Accounts Payable",
                "bank_account_code": "11101",
                "entry_date": "2026-01-01",
                "amount": "100",
                "side": "credit",
                "num": "1",
            },
            update_existing=False,
            skip_duplicates=False,
        )
        self.assertEqual(meta["target_document"], "bill_payment")


class SummaryParserTests(SimpleTestCase):
    def test_extract_account_code(self) -> None:
        self.assertEqual(extract_account_code("21100 Accounts Payable (A/P)"), "21100")
        self.assertEqual(extract_account_code("11101 Cash on hand EGP"), "11101")

    def test_build_reconciliation_matches_by_code(self) -> None:
        summary = [
            SummaryAccountRow(
                account_label="21100 Accounts Payable (A/P)",
                account_code="21100",
                transaction_count=10,
                total_debit=Decimal("0"),
                total_credit=Decimal("0"),
                net_amount=Decimal("100.00"),
            )
        ]
        parsed_counts = {"21100 Accounts Payable (AP)": 10}
        parsed_net = {"21100 Accounts Payable (AP)": Decimal("100.00")}
        rows = build_account_reconciliation(summary, parsed_counts, parsed_net)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tx_delta"], 0)


class WorkbookApSimulatorTests(SimpleTestCase):
    def _build_fixture_workbook(self, path: Path) -> None:
        import openpyxl

        wb = openpyxl.Workbook()
        wb.remove(wb.active)
        ap = wb.create_sheet("21100 Accounts Payable EGP")
        ap.append(
            [
                "Date",
                "Transaction Type",
                "Num",
                "Name",
                "Memo/Description",
                "Split",
                "Debit",
                "Credit",
                "Amount",
                "Balance",
                "Customer",
                "Supplier",
                "Distribution Account",
                "Account",
            ]
        )
        ap.append(
            [
                "2026-01-01",
                "Bill",
                "B1",
                "Vendor A",
                "Bill one",
                "61000",
                "",
                "",
                "1000",
                "0",
                "",
                "Vendor A",
                "21100 Accounts Payable (A/P)",
                "21100",
            ]
        )
        ap.append(
            [
                "2026-01-02",
                "Bill",
                "B2",
                "Vendor B",
                "Bill two",
                "61000",
                "",
                "",
                "500",
                "0",
                "",
                "Vendor B",
                "21100 Accounts Payable (A/P)",
                "21100",
            ]
        )
        expense = wb.create_sheet("61000 Expenses")
        expense.append(
            [
                "Date",
                "Transaction Type",
                "Num",
                "Name",
                "Memo/Description",
                "Split",
                "Debit",
                "Credit",
                "Amount",
                "Balance",
                "Customer",
                "Supplier",
                "Distribution Account",
                "Account",
            ]
        )
        expense.append(
            [
                "2026-01-01",
                "Bill",
                "B1",
                "Vendor A",
                "Mirror",
                "21100",
                "",
                "",
                "1000",
                "0",
                "",
                "Vendor A",
                "61000 Expenses",
                "61000",
            ]
        )
        bank = wb.create_sheet("11101 NBE EGP")
        bank.append(
            [
                "Date",
                "Transaction Type",
                "Num",
                "Name",
                "Memo/Description",
                "Split",
                "Debit",
                "Credit",
                "Amount",
                "Balance",
                "Customer",
                "Supplier",
                "Distribution Account",
                "Account",
            ]
        )
        bank.append(
            [
                "2026-01-03",
                "Bill Payment",
                "P1",
                "Vendor A",
                "Pay B1",
                "21100",
                "",
                "",
                "-1000",
                "0",
                "",
                "Vendor A",
                "11101 NBE EGP",
                "11101",
            ]
        )
        wb.save(path)

    def test_simulator_closes_partial_paid_as_paid(self) -> None:
        import openpyxl

        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "gl_partial.xlsx"
            wb = openpyxl.Workbook()
            wb.remove(wb.active)
            ap = wb.create_sheet("21101 Accounts Payable USD")
            ap.append(
                [
                    "Date",
                    "Transaction Type",
                    "Num",
                    "Name",
                    "Memo/Description",
                    "Split",
                    "Debit",
                    "Credit",
                    "Amount",
                    "Balance",
                    "Customer",
                    "Supplier",
                    "Distribution Account",
                    "Account",
                ]
            )
            ap.append(
                [
                    "2026-01-01",
                    "Bill",
                    "B1",
                    "Hotel USD",
                    "Bill",
                    "61000",
                    "",
                    "",
                    "100000",
                    "0",
                    "",
                    "Hotel USD",
                    "21101 Accounts Payable (A/P) - USD",
                    "21101",
                ]
            )
            ap.append(
                [
                    "2026-01-02",
                    "Bill Payment",
                    "P1",
                    "Hotel USD",
                    "Partial pay",
                    "11102",
                    "",
                    "",
                    "-92393.63",
                    "0",
                    "",
                    "Hotel USD",
                    "21101 Accounts Payable (A/P) - USD",
                    "21101",
                ]
            )
            wb.save(path)
            sim = simulate_workbook_ap_from_file(path, rates_by_code={"EGP": Decimal("1"), "USD": Decimal("1")})
            self.assertEqual(sim["paid_bill_count_usd"], 1)
            self.assertEqual(_dec(sim["paid_bill_total_usd_native"]), Decimal("100000.00"))
            self.assertEqual(sim["unpaid_bill_count"], 0)
            self.assertEqual(sim["validation_closed_as_paid_count"], 1)

    def test_simulator_counts_paid_and_unpaid(self) -> None:
        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "gl.xlsx"
            self._build_fixture_workbook(path)
            sim = simulate_workbook_ap_from_file(path, rates_by_code={"EGP": Decimal("1"), "USD": Decimal("1")})
            self.assertEqual(sim["total_bill_events"], 2)
            self.assertEqual(sim["paid_bill_count_egp"], 1)
            self.assertEqual(_dec(sim["paid_bill_total_egp_native"]), Decimal("1000.00"))
            self.assertEqual(sim["unpaid_bill_count"], 1)
            self.assertEqual(_dec(sim["unpaid_bill_total_egp_native"]), Decimal("500.00"))


def _dec(value: str) -> Decimal:
    return Decimal(str(value or "0")).quantize(Decimal("0.01"))
