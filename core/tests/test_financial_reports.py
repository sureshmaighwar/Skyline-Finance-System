"""Tests for financial reports package."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from core.financial_reports.balance_sheet import run_balance_sheet
from core.financial_reports.date_presets import resolve_date_preset
from core.financial_reports.export import (
    build_export_filename,
    build_report_csv_text,
    build_report_pdf_bytes,
    build_report_xlsx_bytes,
    export_report_response,
    filter_rows_by_collapsed_keys,
    prepare_report_for_export,
)
from core.financial_reports.profit_loss import run_profit_loss
from core.financial_reports.hierarchy import HierarchyAccountLine, build_hierarchy_rows
from core.financial_reports.schemas import BaseReportParams, ReportDatePreset, validate_sort


class DatePresetTests(SimpleTestCase):
    def test_today(self) -> None:
        anchor = date(2026, 6, 20)
        from_date, to_date = resolve_date_preset(ReportDatePreset.TODAY, today=anchor)
        self.assertEqual(from_date, anchor)
        self.assertEqual(to_date, anchor)

    def test_this_month(self) -> None:
        anchor = date(2026, 6, 20)
        from_date, to_date = resolve_date_preset(ReportDatePreset.THIS_MONTH, today=anchor)
        self.assertEqual(from_date, date(2026, 6, 1))
        self.assertEqual(to_date, anchor)

    def test_last_month(self) -> None:
        anchor = date(2026, 6, 20)
        from_date, to_date = resolve_date_preset(ReportDatePreset.LAST_MONTH, today=anchor)
        self.assertEqual(from_date, date(2026, 5, 1))
        self.assertEqual(to_date, date(2026, 5, 31))

    def test_this_quarter(self) -> None:
        anchor = date(2026, 6, 20)
        from_date, to_date = resolve_date_preset(ReportDatePreset.THIS_QUARTER, today=anchor)
        self.assertEqual(from_date, date(2026, 4, 1))
        self.assertEqual(to_date, anchor)

    def test_custom_requires_dates(self) -> None:
        with self.assertRaises(ValueError):
            resolve_date_preset(ReportDatePreset.CUSTOM)

    def test_custom_range(self) -> None:
        from_date, to_date = resolve_date_preset(
            ReportDatePreset.CUSTOM,
            from_date=date(2026, 1, 15),
            to_date=date(2026, 2, 1),
        )
        self.assertEqual(from_date, date(2026, 1, 15))
        self.assertEqual(to_date, date(2026, 2, 1))

    def test_all_dates(self) -> None:
        anchor = date(2026, 6, 20)
        from_date, to_date = resolve_date_preset(ReportDatePreset.ALL_DATES, today=anchor)
        self.assertEqual(from_date, date(2024, 1, 1))
        self.assertEqual(to_date, anchor)


class HierarchyBuilderTests(SimpleTestCase):
    def test_builds_section_headers_and_totals(self) -> None:
        lines = [
            HierarchyAccountLine(
                section="ASSET",
                account_type="cash_and_equivalents",
                account_type_label="Cash and cash equivalents",
                account_code="1000",
                account_name="Cash",
                account_id=1,
                value=Decimal("100.00"),
            ),
            HierarchyAccountLine(
                section="LIABILITY",
                account_type="accounts_payable",
                account_type_label="Accounts payable (A/P)",
                account_code="2000",
                account_name="AP",
                account_id=2,
                value=Decimal("40.00"),
            ),
        ]
        rows, totals = build_hierarchy_rows(
            lines,
            sections=("ASSET", "LIABILITY"),
            value_key="balance",
            trailing_grand_totals=[("Total Liabilities", "LIABILITY")],
        )
        row_types = [row["row_type"] for row in rows]
        self.assertIn("section_header", row_types)
        self.assertIn("group_header", row_types)
        self.assertIn("detail", row_types)
        self.assertIn("section_total", row_types)
        self.assertIn("grand_total", row_types)
        detail = next(row for row in rows if row["row_type"] == "detail")
        self.assertEqual(detail["account_id"], 1)
        self.assertEqual(totals["ASSET"], Decimal("100.00"))
        self.assertEqual(totals["LIABILITY"], Decimal("40.00"))

    def test_parent_account_nesting(self) -> None:
        parent_lookup = {10: ("18000", "Fixed assets"), 11: ("18100", "Equipment")}
        lines = [
            HierarchyAccountLine(
                section="ASSET",
                account_type="fixed_assets",
                account_type_label="Fixed assets",
                account_code="18000",
                account_name="Fixed assets",
                account_id=10,
                value=Decimal("0"),
                parent_id=None,
            ),
            HierarchyAccountLine(
                section="ASSET",
                account_type="fixed_assets",
                account_type_label="Fixed assets",
                account_code="18100",
                account_name="Equipment",
                account_id=11,
                value=Decimal("500.00"),
                parent_id=10,
            ),
        ]
        rows, _totals = build_hierarchy_rows(
            lines,
            sections=("ASSET",),
            value_key="balance",
            parent_lookup=parent_lookup,
        )
        row_types = [row["row_type"] for row in rows]
        self.assertIn("group_total", row_types)
        parent_total = next(row for row in rows if row["row_type"] == "group_total")
        self.assertIn("18000", parent_total["label"])


@override_settings(FINANCE_COMPANY_NAME="Test Co")
class BalanceSheetReportTests(SimpleTestCase):
    @patch("core.financial_reports.balance_sheet.bulk_balances_as_of")
    @patch("core.financial_reports.balance_sheet.BankAccount")
    def test_balance_sheet_hierarchy_and_totals(self, mock_bank_account: MagicMock, mock_bulk: MagicMock) -> None:
        asset = SimpleNamespace(
            id=1,
            code="1000",
            name="Cash Test",
            account_type="cash_and_equivalents",
            starting_balance=Decimal("100.00"),
            parent_id=None,
        )
        liability = SimpleNamespace(
            id=2,
            code="2000",
            name="AP Test",
            account_type="accounts_payable",
            starting_balance=Decimal("40.00"),
            parent_id=None,
        )
        chain = mock_bank_account.objects.filter.return_value
        chain.select_related.return_value.order_by.return_value = [asset, liability]
        mock_bulk.return_value = {1: Decimal("125.00"), 2: Decimal("50.00")}

        params = BaseReportParams(
            report_id="balance_sheet",
            from_date=date.today().replace(day=1),
            to_date=date.today(),
        )
        result = run_balance_sheet(params)

        self.assertEqual(result["meta"]["render_mode"], "hierarchy")
        self.assertGreater(len(result["rows"]), 2)
        self.assertTrue(any(r.get("row_type") == "section_header" for r in result["rows"]))

        totals = result["totals"]
        # Every section is presented as its raw signed (debit-positive) balance,
        # exactly like the QuickBooks Balance Sheet export (credit balances read
        # negative). No credit-normal sign flip is applied.
        self.assertEqual(Decimal(totals["total_assets"]), Decimal("125.00"))
        self.assertEqual(Decimal(totals["total_liabilities"]), Decimal("50.00"))

    @patch("core.financial_reports.balance_sheet.bulk_balances_as_of")
    @patch("core.financial_reports.balance_sheet.BankAccount")
    def test_balance_sheet_balances_with_net_income(
        self, mock_bank_account: MagicMock, mock_bulk: MagicMock
    ) -> None:
        # Raw signed balances, QuickBooks/this-dataset convention: income is stored
        # debit-positive (revenue magnitude). Net Income == income - expense closes
        # into equity so Assets == Liabilities + Equity.
        asset = SimpleNamespace(id=1, code="1000", name="Cash", account_type="cash_and_equivalents", parent_id=None)
        liability = SimpleNamespace(id=2, code="2000", name="AP", account_type="accounts_payable", parent_id=None)
        equity = SimpleNamespace(id=3, code="3000", name="Capital", account_type="equity", parent_id=None)
        income = SimpleNamespace(id=4, code="4000", name="Sales", account_type="income", parent_id=None)
        chain = mock_bank_account.objects.filter.return_value
        chain.select_related.return_value.order_by.return_value = [asset, liability, equity, income]
        mock_bulk.return_value = {
            1: Decimal("1000.00"),   # asset debit
            2: Decimal("-400.00"),   # liability credit (raw signed)
            3: Decimal("-100.00"),   # equity credit (raw signed)
            4: Decimal("1500.00"),   # income debit-positive revenue -> Net Income +1500
        }

        params = BaseReportParams(
            report_id="balance_sheet",
            from_date=date.today().replace(day=1),
            to_date=date.today(),
        )
        result = run_balance_sheet(params)
        totals = result["totals"]
        # Net Income (1500) closes into equity: -100 + 1500 = 1400; L+E = -400 + 1400 = 1000 = assets.
        self.assertEqual(Decimal(totals["total_assets"]), Decimal("1000.00"))
        self.assertEqual(Decimal(totals["total_liabilities"]), Decimal("-400.00"))
        self.assertEqual(Decimal(totals["total_equity"]), Decimal("1400.00"))
        self.assertEqual(Decimal(totals["liabilities_and_equity"]), Decimal("1000.00"))
        self.assertIsNone(result["meta"]["balance_warning"])
        self.assertTrue(any(r.get("label") == "Net Income" for r in result["rows"]))


@override_settings(FINANCE_COMPANY_NAME="Test Co")
class ProfitLossReportTests(SimpleTestCase):
    @patch("core.financial_reports.profit_loss.bulk_register_deltas")
    @patch("core.financial_reports.profit_loss.BankAccount")
    def test_profit_loss_includes_gross_profit_row(self, mock_bank_account: MagicMock, mock_deltas: MagicMock) -> None:
        income = SimpleNamespace(
            id=1,
            code="4000",
            name="Sales",
            account_type="income",
            parent_id=None,
        )
        cogs = SimpleNamespace(
            id=2,
            code="5000",
            name="COGS",
            account_type="cost_of_goods_sold",
            parent_id=None,
        )
        expense = SimpleNamespace(
            id=3,
            code="6000",
            name="Rent",
            account_type="expense",
            parent_id=None,
        )
        chain = mock_bank_account.objects.filter.return_value
        chain.select_related.return_value.order_by.return_value = [income, cogs, expense]
        # Income is stored debit-positive in this dataset (revenue magnitude),
        # matching QuickBooks P&L (e.g. 41000 register delta +14.8M == QB +14.8M).
        mock_deltas.return_value = {
            1: Decimal("1000.00"),
            2: Decimal("300.00"),
            3: Decimal("200.00"),
        }
        params = BaseReportParams(
            report_id="profit_loss",
            from_date=date(2024, 1, 1),
            to_date=date(2026, 6, 20),
        )
        result = run_profit_loss(params)
        labels = [row.get("label") for row in result["rows"]]
        self.assertIn("Gross Profit", labels)
        self.assertIn("Net Income", labels)
        # Gross Profit = income - cogs = 1000 - 300 = 700; Net Income = 700 - 200 = 500.
        self.assertEqual(Decimal(result["totals"]["total_income"]), Decimal("1000.00"))
        self.assertEqual(Decimal(result["totals"]["gross_profit"]), Decimal("700.00"))
        self.assertEqual(Decimal(result["totals"]["net_income"]), Decimal("500.00"))


class FinancialReportExportTests(SimpleTestCase):
    @override_settings(FINANCE_COMPANY_NAME="SkyLine Tours")
    def test_export_filename_includes_company_and_period(self) -> None:
        report = {
            "meta": {
                "company_name": "SkyLine Tours",
                "title": "Balance Sheet",
                "report_id": "balance_sheet",
                "to_date": "2026-06-20",
            },
            "columns": [{"id": "label", "label": "Account"}],
            "rows": [],
        }
        name = build_export_filename(report, "xlsx")
        self.assertEqual(name, "skyline_tours-balance_sheet-2026-06-20.xlsx")

    @override_settings(FINANCE_COMPANY_NAME="SkyLine Tours")
    def test_export_filename_uses_date_range(self) -> None:
        report = {
            "meta": {
                "report_id": "general_ledger",
                "from_date": "2026-04-01",
                "to_date": "2026-06-20",
            },
            "columns": [],
            "rows": [],
        }
        name = build_export_filename(report, "csv")
        self.assertEqual(name, "skyline_tours-general_ledger-2026-04-01_to_2026-06-20.csv")

    def test_csv_export_includes_company_header(self) -> None:
        report = {
            "meta": {"title": "Balance Sheet", "company_name": "Test Co", "to_date": "2026-06-20"},
            "columns": [{"id": "label", "label": "Account"}, {"id": "balance", "label": "Balance"}],
            "rows": [{"label": "Cash", "balance": "125.00", "indent_level": 2}],
        }
        csv_text = build_report_csv_text(report)
        self.assertIn("Test Co", csv_text)
        self.assertIn("Balance Sheet", csv_text)
        self.assertIn("Cash", csv_text)

    def test_hierarchy_csv_blanks_money_on_header_rows(self) -> None:
        report = {
            "meta": {
                "title": "Balance Sheet",
                "company_name": "Test Co",
                "render_mode": "hierarchy",
                "resolved_from_date": "2026-06-01",
                "resolved_to_date": "2026-06-20",
            },
            "columns": [{"id": "label", "label": "Account"}, {"id": "balance", "label": "Balance"}],
            "rows": [
                {"row_type": "section_header", "label": "Assets", "section": "ASSET", "balance": ""},
                {
                    "row_type": "detail",
                    "label": "Cash",
                    "balance": "125.00",
                    "indent_level": 2,
                },
            ],
        }
        csv_text = build_report_csv_text(report)
        lines = csv_text.strip().splitlines()
        self.assertIn("Assets,", lines[-2])

    def test_filter_rows_by_collapsed_section(self) -> None:
        rows = [
            {"row_type": "section_header", "label": "Assets", "section": "ASSET"},
            {"row_type": "group_header", "label": "Cash", "section": "ASSET", "row_key": "group:ASSET:CASH"},
            {"row_type": "detail", "label": "Petty Cash", "section": "ASSET", "balance": "10.00"},
            {"row_type": "section_total", "label": "Total Assets", "section": "ASSET", "balance": "10.00"},
        ]
        filtered = filter_rows_by_collapsed_keys(rows, ["section:ASSET"])
        labels = [row["label"] for row in filtered]
        self.assertEqual(labels, ["Assets", "Total Assets"])

    def test_prepare_report_for_export_applies_default_number_format(self) -> None:
        report = {
            "meta": {"title": "Trial Balance", "company_name": "Test Co"},
            "columns": [
                {"id": "account_name", "label": "Account"},
                {"id": "debit", "label": "Debit", "align": "right"},
            ],
            "rows": [{"account_name": "Cash", "debit": "7502785.56", "account_id": 1}],
            "totals": {"total_debit": "7502785.56"},
        }
        prepared = prepare_report_for_export(report)
        self.assertEqual(prepared["rows"][0]["debit"], "E£7,502,785.56")
        self.assertEqual(prepared["totals"]["total_debit"], "E£7,502,785.56")

    def test_prepare_report_after_runner_format_succeeds(self) -> None:
        """Simulate runner formatting then export prepare (double-format path)."""
        from core.financial_reports.number_format import apply_number_format_to_rows, apply_number_format_to_totals

        columns = [
            {"id": "description", "label": "Description"},
            {"id": "debit", "label": "Debit", "align": "right"},
            {"id": "credit", "label": "Credit", "align": "right"},
        ]
        raw_rows = [{"description": "تمويل", "debit": "108374.00", "credit": ""}]
        totals_raw = {"total_debit": "108374.00", "total_credit": "0.00"}
        runner_report = {
            "meta": {
                "company_name": "SkyLine Tours",
                "title": "General Ledger",
                "report_id": "general_ledger",
                "from_date": "2026-06-01",
                "to_date": "2026-06-21",
                "render_mode": "table",
            },
            "columns": columns,
            "rows": apply_number_format_to_rows(raw_rows, columns, {}),
            "totals": apply_number_format_to_totals(totals_raw, {}),
        }
        prepared = prepare_report_for_export(runner_report)
        self.assertEqual(prepared["rows"][0]["debit"], "E£108,374.00")
        self.assertEqual(prepared["rows"][0]["description"], "تمويل")
        csv_text = build_report_csv_text(prepared)
        self.assertIn("تمويل", csv_text)
        pdf_bytes = build_report_pdf_bytes(prepared)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        xlsx_bytes = build_report_xlsx_bytes(prepared)
        self.assertGreater(len(xlsx_bytes), 100)

    def test_tabular_gl_pdf_non_empty(self) -> None:
        report = {
            "meta": {
                "company_name": "SkyLine Tours",
                "title": "General Ledger",
                "from_date": "2026-01-01",
                "to_date": "2026-06-20",
                "render_mode": "table",
            },
            "columns": [
                {"id": "entry_date", "label": "Date"},
                {"id": "account_code", "label": "Account"},
                {"id": "description", "label": "Description"},
                {"id": "memo", "label": "Memo"},
                {"id": "debit", "label": "Debit", "align": "right"},
                {"id": "credit", "label": "Credit", "align": "right"},
                {"id": "balance", "label": "Balance", "align": "right"},
            ],
            "rows": [
                {
                    "entry_date": "2026-06-01",
                    "account_code": "11101",
                    "description": "Payment",
                    "memo": "تمويل",
                    "debit": "1,234.56",
                    "credit": "",
                    "balance": "1,234.56",
                    "account_id": 1,
                }
            ],
            "totals": {"total_debit": "1,234.56", "total_credit": "0.00"},
        }
        pdf_bytes = build_report_pdf_bytes(report)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 200)

    def test_hierarchy_pdf_bytes_non_empty(self) -> None:
        report = {
            "meta": {
                "company_name": "SkyLine Tours",
                "title": "Balance Sheet",
                "render_mode": "hierarchy",
                "resolved_from_date": "2026-06-01",
                "resolved_to_date": "2026-06-20",
            },
            "columns": [{"id": "label", "label": "Account"}, {"id": "balance", "label": "Balance", "align": "right"}],
            "rows": [
                {"row_type": "section_header", "label": "Assets", "section": "ASSET", "balance": ""},
                {"row_type": "detail", "label": "Cash", "balance": "125.00", "indent_level": 2},
            ],
        }
        pdf_bytes = build_report_pdf_bytes(report)
        self.assertGreater(len(pdf_bytes), 100)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))

    def test_csv_has_utf8_bom(self) -> None:
        report = {
            "meta": {"title": "Balance Sheet", "company_name": "Test Co", "to_date": "2026-06-20"},
            "columns": [{"id": "label", "label": "Account"}],
            "rows": [{"label": "Cash"}],
        }
        csv_text = build_report_csv_text(report)
        self.assertTrue(csv_text.startswith("\ufeff"))

    def test_pdf_renders_arabic_text(self) -> None:
        arabic_label = "مورد العربية"
        report = {
            "meta": {
                "company_name": "SkyLine Tours",
                "title": "Balance Sheet",
                "render_mode": "hierarchy",
                "resolved_from_date": "2026-01-01",
                "resolved_to_date": "2026-12-31",
            },
            "columns": [{"id": "label", "label": "Account"}, {"id": "balance", "label": "Balance", "align": "right"}],
            "rows": [
                {"row_type": "detail", "label": arabic_label, "balance": "125.00", "indent_level": 2},
            ],
        }
        pdf_bytes = build_report_pdf_bytes(report)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertNotIn(b"\x00\x00\x00", pdf_bytes)

    def test_xlsx_money_cells_are_numeric(self) -> None:
        report = {
            "meta": {
                "title": "Balance Sheet",
                "company_name": "Test Co",
                "render_mode": "hierarchy",
            },
            "columns": [{"id": "label", "label": "Account"}, {"id": "balance", "label": "Balance", "align": "right"}],
            "rows": [{"row_type": "detail", "label": "Cash", "balance": "125.00"}],
        }
        from io import BytesIO

        from openpyxl import load_workbook

        xlsx_bytes = build_report_xlsx_bytes(report)
        workbook = load_workbook(BytesIO(xlsx_bytes))
        sheet = workbook.active
        balance_col = 2
        numeric_found = False
        for row in sheet.iter_rows(min_col=balance_col, max_col=balance_col):
            value = row[0].value
            if isinstance(value, (int, float)):
                numeric_found = True
                self.assertAlmostEqual(float(value), 125.0)
                break
        self.assertTrue(numeric_found)


class ExportResponseSmokeTests(SimpleTestCase):
    def test_export_report_response_pdf(self) -> None:
        report = {
            "meta": {
                "company_name": "SkyLine Tours",
                "title": "Trial Balance",
                "report_id": "trial_balance",
                "to_date": "2026-06-20",
                "render_mode": "table",
            },
            "columns": [
                {"id": "account_name", "label": "Account"},
                {"id": "debit", "label": "Debit", "align": "right"},
            ],
            "rows": [{"account_name": "Cash", "debit": "100.00"}],
        }
        response = export_report_response(report, "pdf")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b"%PDF"))


class FinancialReportRegistryTests(SimpleTestCase):
    def test_catalog_includes_new_reports(self) -> None:
        from core.financial_reports.registry import REPORT_CATALOG, REPORT_RUNNERS
        from core.financial_reports.schemas import COMING_SOON_REPORT_IDS

        runner_ids = set(REPORT_RUNNERS.keys())
        catalog_ids = {item["id"] for item in REPORT_CATALOG}
        self.assertTrue(runner_ids.issubset(catalog_ids))
        self.assertIn("trial_balance", runner_ids)
        self.assertIn("open_invoices", runner_ids)
        self.assertTrue(COMING_SOON_REPORT_IDS.issubset(catalog_ids))
        featured = [item for item in REPORT_CATALOG if item.get("featured")]
        self.assertGreaterEqual(len(featured), 5)

    def test_parse_run_body_requires_report_id(self) -> None:
        from core.financial_reports.views import _parse_run_body

        with self.assertRaises(ValueError):
            _parse_run_body({})

    def test_export_format_from_body(self) -> None:
        from core.financial_reports.views import _export_format_from_body

        self.assertIsNone(_export_format_from_body({"report_id": "balance_sheet"}))
        self.assertEqual(_export_format_from_body({"format": "pdf"}), "pdf")
        with self.assertRaises(ValueError):
            _export_format_from_body({"format": "docx"})

    def test_sort_validation(self) -> None:
        with self.assertRaises(ValueError):
            validate_sort("general_ledger", "not_a_column", "asc")


class NumberFormatTests(SimpleTestCase):
    def test_format_decimal_parses_comma_grouped_input(self) -> None:
        from core.financial_reports.number_format import format_decimal

        self.assertEqual(format_decimal("1,234.56", {}), "E£1,234.56")
        self.assertEqual(format_decimal("(1,234.56)", {"negative_parentheses": True}), "E£(1,234.56)")

    def test_divide_by_1000(self) -> None:
        from core.financial_reports.number_format import format_decimal

        text = format_decimal(Decimal("125000.00"), {"divide_by_1000": True, "use_grouping": False})
        self.assertEqual(text, "E£125.00")

    def test_round_whole(self) -> None:
        from core.financial_reports.number_format import format_decimal

        text = format_decimal(Decimal("125.67"), {"round_whole": True, "use_grouping": False})
        self.assertEqual(text, "E£126")
