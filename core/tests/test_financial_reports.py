"""Tests for financial reports package."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from core.financial_reports.balance_sheet import run_balance_sheet
from core.financial_reports.budget_reports import run_budget_overview, run_budget_vs_actual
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
from core.financial_reports.general_ledger import run_general_ledger
from core.financial_reports.profit_loss_by_customer import _customer_id, _to_egp
from core.financial_reports.profit_loss_by_month import run_profit_loss_by_month
from core.financial_reports.project_profitability_detail import run_project_profitability_detail
from core.financial_reports.project_profitability import run_project_profitability
from core.financial_reports.statement_of_cash_flows import (
    FINANCING,
    OPERATING,
    _cash_flow_section,
    run_statement_of_cash_flows,
)
from core.financial_reports.transaction_detail_by_account import run_transaction_detail_by_account
from core.financial_reports.ledger_rows import _matches_search, _matches_transaction_type
from core.financial_reports.profit_loss import run_profit_loss
from core.financial_reports.hierarchy import HierarchyAccountLine, build_hierarchy_rows
from core.financial_reports.schemas import BaseReportParams, ReportDatePreset, resolve_columns, validate_sort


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

    @patch("core.financial_reports.profit_loss._scoped_register_deltas")
    @patch("core.financial_reports.profit_loss.bulk_register_deltas")
    @patch("core.financial_reports.profit_loss.BankAccount")
    def test_profit_loss_account_scope_uses_scoped_deltas(
        self,
        mock_bank_account: MagicMock,
        mock_deltas: MagicMock,
        mock_scoped_deltas: MagicMock,
    ) -> None:
        unit_income = SimpleNamespace(
            id=1,
            code="11107",
            name="Units Rental Revenues",
            account_type="cash_and_equivalents",
            parent_id=None,
        )
        expense = SimpleNamespace(
            id=2,
            code="6000",
            name="Rent",
            account_type="expense",
            parent_id=None,
        )
        chain = mock_bank_account.objects.filter.return_value
        chain.select_related.return_value.order_by.return_value = [unit_income, expense]
        mock_scoped_deltas.return_value = {
            1: Decimal("1000.00"),
            2: Decimal("250.00"),
        }
        params = BaseReportParams(
            report_id="profit_loss",
            from_date=date(2024, 1, 1),
            to_date=date(2026, 6, 20),
            filters={"account_scope": "units"},
        )

        result = run_profit_loss(params)

        mock_deltas.assert_not_called()
        mock_scoped_deltas.assert_called_once()
        self.assertEqual(result["meta"]["account_scope"], "units")
        self.assertEqual(result["meta"]["account_scope_codes"], ["11107"])
        self.assertEqual(Decimal(result["totals"]["total_income"]), Decimal("1000.00"))
        self.assertEqual(Decimal(result["totals"]["total_expense"]), Decimal("250.00"))
        self.assertEqual(Decimal(result["totals"]["net_income"]), Decimal("750.00"))


class GeneralLedgerReportTests(SimpleTestCase):
    @patch("core.financial_reports.general_ledger.collect_ledger_rows", return_value=[])
    def test_empty_period_returns_decimal_zero_totals(self, _mock_collect) -> None:
        params = BaseReportParams(
            report_id="general_ledger",
            from_date=date(2026, 7, 1),
            to_date=date(2026, 7, 10),
        )

        result = run_general_ledger(params)

        self.assertEqual(result["rows"], [])
        self.assertEqual(result["count"], 0)
        self.assertTrue(result["totals"]["total_debit"].endswith("0.00"))
        self.assertTrue(result["totals"]["total_credit"].endswith("0.00"))


class TransactionDetailByAccountReportTests(SimpleTestCase):
    def test_search_matches_transaction_type(self) -> None:
        row = {
            "description": "Owner payment",
            "account_code": "1000",
            "account_name": "Cash",
            "transaction_type": "Receive Payment",
            "source": "invoice_payment",
            "reference": "101",
        }

        self.assertTrue(_matches_search(row, "receive"))
        self.assertTrue(_matches_search(row, "invoice_payment"))
        self.assertFalse(_matches_search(row, "supplier"))

    def test_dropdown_filter_matches_source_and_transaction_type(self) -> None:
        invoice_row = {"source": "invoice_payment", "transaction_type": "Receive Payment"}
        journal_row = {"source": "journal", "transaction_type": "Journal Entry"}

        self.assertTrue(_matches_transaction_type(invoice_row, "invoice_payment"))
        self.assertTrue(_matches_transaction_type(journal_row, "journal_entry"))
        self.assertFalse(_matches_transaction_type(invoice_row, "journal"))

    @patch("core.financial_reports.transaction_detail_by_account.BankAccount")
    @patch("core.financial_reports.transaction_detail_by_account.collect_ledger_rows", return_value=[])
    def test_empty_account_activity_returns_decimal_zero_totals(self, _mock_collect, mock_account) -> None:
        mock_account.objects.filter.return_value.only.return_value.first.return_value = SimpleNamespace(
            code="61004",
            name="Utility",
        )
        params = BaseReportParams(
            report_id="transaction_detail_by_account",
            from_date=date(2026, 7, 1),
            to_date=date(2026, 7, 31),
            account_id=1077,
        )

        result = run_transaction_detail_by_account(params)

        self.assertEqual(result["rows"], [])
        self.assertEqual(result["totals"]["total_debit"], "0.00")
        self.assertEqual(result["totals"]["total_credit"], "0.00")

    @patch("core.financial_reports.transaction_detail_by_account.BankAccount")
    @patch("core.financial_reports.transaction_detail_by_account.collect_ledger_rows")
    def test_uses_transaction_type_column_instead_of_source(self, mock_collect, mock_account) -> None:
        mock_collect.return_value = [
            {
                "entry_date": "2026-07-01",
                "source": "invoice_payment",
                "transaction_type": "Receive Payment",
                "reference": "101",
                "account_id": 7,
                "account_code": "1000",
                "account_name": "Cash",
                "description": "Owner payment",
                "memo": "",
                "journal_no": "",
                "debit": "500.00",
                "credit": "0.00",
                "balance": "",
                "_sort_date": date(2026, 7, 1),
                "_sort_id": 101,
                "_sort_source": 0,
            }
        ]
        mock_account.objects.filter.return_value.only.return_value.first.return_value = SimpleNamespace(
            code="1000",
            name="Cash",
        )
        params = BaseReportParams(
            report_id="transaction_detail_by_account",
            from_date=date(2026, 7, 1),
            to_date=date(2026, 7, 31),
            account_id=7,
            columns=["source", "reference", "debit"],
        )

        result = run_transaction_detail_by_account(params)

        self.assertEqual(result["columns"][0]["id"], "transaction_type")
        self.assertEqual(result["columns"][0]["label"], "Transaction Type")
        self.assertEqual(result["rows"][0]["transaction_type"], "Receive Payment")
        self.assertEqual(result["rows"][0]["source"], "invoice_payment")


class NewManagementReportTests(SimpleTestCase):
    @patch("core.financial_reports.profit_loss_by_month.BankRegisterEntry")
    @patch("core.financial_reports.profit_loss_by_month.BankAccount")
    def test_profit_loss_by_month_includes_empty_months(self, mock_account, mock_entry) -> None:
        mock_account.objects.filter.return_value.only.return_value = [
            SimpleNamespace(id=1, account_type="income")
        ]
        entry_chain = mock_entry.objects.filter.return_value.only.return_value
        entry_chain.iterator.return_value = [
            SimpleNamespace(
                bank_account_id=1,
                entry_date=date(2026, 2, 15),
                side="debit",
                amount=Decimal("125.00"),
            )
        ]
        result = run_profit_loss_by_month(
            BaseReportParams(
                report_id="profit_loss_by_month",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 3, 31),
            )
        )
        self.assertEqual([row["month"] for row in result["rows"]], ["January 2026", "February 2026", "March 2026"])
        self.assertTrue(result["rows"][1]["income"].endswith("125.00"))
        self.assertEqual(result["totals"]["total_profit"], "125.00")

    @patch("core.financial_reports.statement_of_cash_flows.bulk_balances_as_of")
    @patch("core.financial_reports.statement_of_cash_flows.BankRegisterEntry")
    @patch("core.financial_reports.statement_of_cash_flows.BankAccount")
    def test_cash_flow_reconciles_opening_and_closing(self, mock_account, mock_entry, mock_balances) -> None:
        mock_account.objects.filter.return_value.only.return_value = [
            SimpleNamespace(id=10, code="1000", name="Cash", currency_id=1, starting_balance=Decimal("0"))
        ]
        counter = SimpleNamespace(code="4100", name="Sales", account_type="income")
        entry_chain = mock_entry.objects.filter.return_value.select_related.return_value
        entry_chain.iterator.return_value = [
            SimpleNamespace(
                amount=Decimal("100.00"),
                side="debit",
                chart_account=counter,
                entry_name="Customer receipt",
                source_type="invoice_payment",
            )
        ]
        mock_balances.side_effect = [{10: Decimal("50.00")}, {10: Decimal("150.00")}]
        result = run_statement_of_cash_flows(
            BaseReportParams(
                report_id="statement_of_cash_flows",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 1, 31),
            )
        )
        self.assertEqual(result["totals"]["net_change"], "100.00")
        self.assertEqual(result["totals"]["closing_cash"], "150.00")
        self.assertIsNone(result["meta"]["balance_warning"])

    def test_cash_flow_classifies_working_capital_as_operating(self) -> None:
        self.assertEqual(_cash_flow_section(SimpleNamespace(account_type="accounts_payable")), OPERATING)
        self.assertEqual(_cash_flow_section(SimpleNamespace(account_type="current_liabilities")), OPERATING)
        self.assertEqual(_cash_flow_section(SimpleNamespace(account_type="equity")), FINANCING)
        self.assertEqual(_cash_flow_section(SimpleNamespace(account_type="non_current_liabilities")), FINANCING)

    def test_customer_helpers_resolve_project_and_convert_currency(self) -> None:
        self.assertEqual(_customer_id(9, 2, {9: 7}), 7)
        self.assertEqual(_customer_id(None, 2, {9: 7}), 2)
        self.assertEqual(_to_egp("10", "USD", "50"), Decimal("500.00"))

    @patch("core.financial_reports.budget_reports._projects")
    def test_budget_overview_uses_stored_project_budget(self, mock_projects) -> None:
        mock_projects.return_value = [
            SimpleNamespace(
                name="Unit 7",
                customer_id=1,
                customer=SimpleNamespace(display_name="Customer A", name="Customer A"),
                status="in_progress",
                start_date=date(2026, 1, 1),
                end_date=None,
                budget_amount=Decimal("1000.00"),
            )
        ]
        result = run_budget_overview(
            BaseReportParams(
                report_id="budget_overview",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 1, 31),
            )
        )
        self.assertEqual(result["count"], 1)
        self.assertTrue(result["rows"][0]["budget_amount"].endswith("1,000.00"))
        self.assertEqual(result["totals"]["budget_amount"], "1000.00")

    @patch("core.financial_reports.budget_reports.summarize_project_period")
    @patch("core.financial_reports.budget_reports._projects")
    def test_budget_vs_actual_calculates_remaining_and_used(self, mock_projects, mock_summary) -> None:
        mock_projects.return_value = [
            SimpleNamespace(
                name="File 9",
                customer_id=1,
                customer=SimpleNamespace(display_name="Customer B", name="Customer B"),
                status="completed",
                budget_amount=Decimal("1000.00"),
            )
        ]
        mock_summary.return_value = {
            "income": Decimal("0"),
            "costs": Decimal("250.00"),
            "profit": Decimal("-250.00"),
        }
        result = run_budget_vs_actual(
            BaseReportParams(
                report_id="budget_vs_actual",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 1, 31),
            )
        )
        self.assertTrue(result["rows"][0]["remaining_budget"].endswith("750.00"))
        self.assertEqual(result["rows"][0]["budget_used_pct"], "25.00%")

    @patch("core.financial_reports.project_profitability_detail.collect_project_period_activity")
    @patch("core.financial_reports.project_profitability_detail.CustomerProject")
    def test_project_profitability_detail_builds_hierarchy(self, mock_project, mock_activity) -> None:
        project = SimpleNamespace(
            id=3,
            name="Unit 3",
            external_ref="3",
            customer_id=1,
            customer=SimpleNamespace(display_name="Owner", name="Owner"),
        )
        mock_project.objects.filter.return_value.select_related.return_value.order_by.return_value = [project]
        mock_activity.return_value = [
            {
                "id": "invoice:1",
                "date": date(2026, 1, 5),
                "type": "Invoice",
                "reference": "INV-1",
                "description": "Stay",
                "income": Decimal("500.00"),
                "costs": Decimal("0"),
                "profit": Decimal("500.00"),
            }
        ]
        result = run_project_profitability_detail(
            BaseReportParams(
                report_id="project_profitability_detail",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 1, 31),
            )
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["rows"][0]["row_type"], "section_header")
        self.assertEqual(result["totals"]["total_profit"], "500.00")

    @patch("core.financial_reports.project_profitability.summarize_project_period")
    @patch("core.financial_reports.project_profitability.CustomerProject")
    def test_project_profitability_uses_selected_period(self, mock_project, mock_summary) -> None:
        project = SimpleNamespace(
            id=3,
            name="Unit 3",
            customer_id=1,
            customer=SimpleNamespace(display_name="Owner", name="Owner"),
            status="in_progress",
        )
        mock_project.objects.filter.return_value.select_related.return_value.order_by.return_value = [project]
        mock_summary.return_value = {
            "income": Decimal("500.00"),
            "costs": Decimal("125.00"),
            "profit": Decimal("375.00"),
        }
        params = BaseReportParams(
            report_id="project_profitability",
            from_date=date(2026, 2, 1),
            to_date=date(2026, 2, 28),
        )

        result = run_project_profitability(params)

        mock_summary.assert_called_once_with(project, params.from_date, params.to_date)
        self.assertEqual(result["totals"]["total_profit"], "375.00")
        self.assertEqual(result["meta"]["report_id"], "project_profitability")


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

    def test_completed_reports_are_available(self) -> None:
        from core.financial_reports.registry import REPORT_CATALOG, REPORT_RUNNERS
        from core.financial_reports.schemas import COMING_SOON_REPORT_IDS

        completed = {
            "profit_loss_by_customer",
            "profit_loss_by_month",
            "statement_of_cash_flows",
            "budget_overview",
            "budget_vs_actual",
            "project_profitability_detail",
        }
        self.assertTrue(completed.issubset(REPORT_RUNNERS))
        self.assertTrue(completed.isdisjoint(COMING_SOON_REPORT_IDS))
        availability = {item["id"]: item["available"] for item in REPORT_CATALOG}
        self.assertTrue(all(availability[report_id] for report_id in completed))

    def test_parse_run_body_requires_report_id(self) -> None:
        from core.financial_reports.views import _parse_run_body

        with self.assertRaises(ValueError):
            _parse_run_body({})

    def test_parse_run_body_maps_legacy_transaction_detail_source_column(self) -> None:
        from core.financial_reports.views import _parse_run_body

        params = _parse_run_body(
            {
                "report_id": "transaction_detail_by_account",
                "from_date": "2026-07-01",
                "to_date": "2026-07-31",
                "account_id": 938,
                "columns": ["source", "reference", "debit"],
                "sort_by": "source",
            }
        )

        self.assertEqual(params.columns, ["transaction_type", "reference", "debit"])
        self.assertEqual(params.sort_by, "transaction_type")

    def test_export_format_from_body(self) -> None:
        from core.financial_reports.views import _export_format_from_body

        self.assertIsNone(_export_format_from_body({"report_id": "balance_sheet"}))
        self.assertEqual(_export_format_from_body({"format": "pdf"}), "pdf")
        with self.assertRaises(ValueError):
            _export_format_from_body({"format": "docx"})

    def test_sort_validation(self) -> None:
        with self.assertRaises(ValueError):
            validate_sort("general_ledger", "not_a_column", "asc")

    def test_transaction_detail_source_is_legacy_alias_for_transaction_type(self) -> None:
        sort_by, _sort_dir = validate_sort("transaction_detail_by_account", "source", "asc")
        columns = resolve_columns("transaction_detail_by_account", ["source", "debit"])

        self.assertEqual(sort_by, "transaction_type")
        self.assertEqual([column["id"] for column in columns], ["transaction_type", "debit"])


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
