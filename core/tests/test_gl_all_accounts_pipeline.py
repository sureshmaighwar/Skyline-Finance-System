"""Integration-oriented tests for GL all-accounts importer v3 modules."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase, TestCase, override_settings

from core.import_services.gl_all_accounts_pipeline import GlAllAccountsPipeline, GlImportStopGoPolicy
from core.import_services.gl_all_accounts_router import preview_workbook_route_target, resolve_route_target
from core.import_services.gl_workbook_parser import iter_workbook_rows
from core.models import BankAccount, Currency, ImportRun, RawLedgerRow


class GlAllAccountsRouterTests(SimpleTestCase):
    def test_unmapped_type_returns_unmapped_target(self) -> None:
        self.assertEqual(resolve_route_target("Some Unknown Type", ledger_account=None), "unmapped")

    def test_invoice_type_maps_to_invoice(self) -> None:
        self.assertEqual(resolve_route_target("Invoice", ledger_account=None), "invoice")

    def test_inventory_adjust_skips(self) -> None:
        self.assertEqual(resolve_route_target("Inventory Qty Adjust", ledger_account=None), "skip")

    def test_bank_cheque_maps_to_bill_payment(self) -> None:
        ledger = BankAccount(account_type="cash_and_equivalents", code="11101", name="Cash")
        self.assertEqual(resolve_route_target("Cheque", ledger_account=ledger), "bill_payment")


class GlAllAccountsPolicyTests(SimpleTestCase):
    @override_settings(
        GL_IMPORT_COUNT_MISMATCH_HALT_PCT=2.5,
        GL_IMPORT_MAX_QUARANTINE_PCT=40.0,
        GL_IMPORT_FATAL_ALWAYS_HALT=("db_error", "duplicate_raw_fingerprint"),
    )
    def test_policy_defaults_come_from_settings(self) -> None:
        policy = GlImportStopGoPolicy.from_settings()
        self.assertEqual(str(policy.count_mismatch_halt_pct), "2.5")
        self.assertEqual(str(policy.max_quarantine_pct), "40.0")
        self.assertIn("duplicate_raw_fingerprint", policy.fatal_always_halt)


class GlWorkbookParserTests(SimpleTestCase):
    def test_parser_skips_summary_sheet_and_totals_row(self) -> None:
        import openpyxl

        with TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "gl.xlsx"
            wb = openpyxl.Workbook()
            summary = wb.active
            summary.title = "Summary"
            summary.append(["Transactions", "Amount"])
            summary.append([3, 100])
            ws = wb.create_sheet("11101 NBE EGP")
            ws.append(["title row"])
            ws.append(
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
            ws.append(["2026-01-01", "Expense", "1", "Vendor", "Memo", "61000", "", "", "-25", "0", "", "V", "11101", "11101"])
            ws.append(["TOTAL", "", "", "", "", "", "", "", "", "", "", "", "", ""])
            wb.save(path)
            rows = list(iter_workbook_rows(path))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].sheet_name, "11101 NBE EGP")

