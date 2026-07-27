"""Tests for QuickBooks-style bulk import services."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase, override_settings

from core.bank_constants import SIDE_DEBIT
from core.import_services import account_history, chart_of_accounts, journal, qb_label_maps, supplier_transactions, suppliers
from core.import_services.account_resolve import resolve_bank_account
from core.import_services.base import fuzzy_find_header, load_tabular_rows, normalize_header, parse_import_date, parse_register_import_date, resolve_tabular_extension
from core.import_services.file_detection import (
    EXPORT_CHART_OF_ACCOUNTS,
    analyze_export_match,
    detect_export_type,
)
from core.import_services.file_detection import _read_title_hints

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "imports"


def _noop_atomic(func=None):
    if func is None:
        from contextlib import nullcontext

        return nullcontext()
    return func


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "import-test",
        }
    }
)
class QbLabelMapTests(SimpleTestCase):
    def test_maps_bank_type(self) -> None:
        code, warning = qb_label_maps.map_qb_account_type("Bank")
        self.assertEqual(code, "cash_and_equivalents")
        self.assertIsNone(warning)

    def test_maps_accounts_payable(self) -> None:
        code, _ = qb_label_maps.map_qb_account_type("Accounts payable (A/P)")
        self.assertEqual(code, "accounts_payable")

    def test_detail_type_fuzzy_match(self) -> None:
        detail, warning = qb_label_maps.map_qb_detail_type("cash_and_equivalents", "Checking")
        self.assertEqual(detail, "checking")
        self.assertIsNone(warning)

    def test_detail_type_current_alias(self) -> None:
        detail, warning = qb_label_maps.map_qb_detail_type("cash_and_equivalents", "Current")
        self.assertEqual(detail, "checking")
        self.assertIsNone(warning)

    def test_maps_other_income_and_expense(self) -> None:
        income, _ = qb_label_maps.map_qb_account_type("Other Income")
        expense, _ = qb_label_maps.map_qb_account_type("Other Expense")
        self.assertEqual(income, "other_income")
        self.assertEqual(expense, "other_expense")

    def test_maps_cost_of_sales(self) -> None:
        code, warning = qb_label_maps.map_qb_account_type("Cost of Sales")
        self.assertEqual(code, "cost_of_goods_sold")
        self.assertIsNone(warning)

    def test_maps_assets_available_for_sale_detail(self) -> None:
        detail, warning = qb_label_maps.map_qb_detail_type("current_assets", "Assets available for sale")
        self.assertEqual(detail, "investment_other")
        self.assertIsNone(warning)


class FileDetectionTests(SimpleTestCase):
    def test_detect_account_list_from_title_and_headers(self) -> None:
        raw = (FIXTURES / "sample_account_list_qb_title.csv").read_bytes()
        headers, _ = load_tabular_rows(raw, "sample_account_list_qb_title.csv")
        detected = detect_export_type(headers=headers, file_bytes=raw)
        self.assertEqual(detected, EXPORT_CHART_OF_ACCOUNTS)

    def test_analyze_mismatch_account_history_with_account_list(self) -> None:
        raw = (FIXTURES / "sample_account_list_qb_title.csv").read_bytes()
        headers, _ = load_tabular_rows(raw, "sample_account_list_qb_title.csv")
        info = analyze_export_match(selected_entity="account_history", headers=headers, file_bytes=raw)
        self.assertTrue(info["export_mismatch"])
        self.assertEqual(info["suggested_entity"], "chart_of_accounts")
        self.assertIn("Account List", info["export_mismatch_message"])

    def test_account_history_does_not_map_coa_type_column(self) -> None:
        headers = ["Number", "Full name", "Type", "Detail type", "Description", "Total balance"]
        mapping = account_history.suggested_mapping(headers)
        self.assertIsNone(mapping.get("entry_date"))
        self.assertIsNone(mapping.get("amount"))
        self.assertIsNone(mapping.get("transaction_type"))


class BaseParserTests(SimpleTestCase):
    def test_normalize_header(self) -> None:
        self.assertEqual(normalize_header("Full name"), "full_name")

    def test_load_account_list_csv(self) -> None:
        raw = (FIXTURES / "sample_account_list.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_list.csv")
        self.assertIn("Full name", headers)
        self.assertGreaterEqual(len(rows), 3)

    def test_load_account_history_csv(self) -> None:
        raw = (FIXTURES / "sample_account_history.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_history.csv")
        self.assertIn("Date", headers)
        self.assertGreaterEqual(len(rows), 2)


class ChartOfAccountsPreviewTests(SimpleTestCase):
    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_preview_hierarchy_and_deleted_skip(self, mock_currency, mock_bank) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.values_list.return_value = []

        raw = (FIXTURES / "sample_account_list.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_list.csv")
        mapping = chart_of_accounts.suggested_mapping(headers)
        preview = chart_of_accounts.preview_rows(rows, headers, mapping, {})
        actions = {row["full_name"]: row["action"] for row in preview["parsed_rows"] if row.get("full_name")}
        self.assertEqual(actions["NBE EGP"], "create")
        self.assertEqual(actions["Fixed assets:Equipment"], "create")
        self.assertEqual(actions["Deleted Account"], "skip")
        equipment = next(row for row in preview["parsed_rows"] if row.get("full_name") == "Fixed assets:Equipment")
        self.assertTrue(equipment["is_subaccount"])
        self.assertEqual(equipment["parent_full_name"], "Fixed assets")

    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_preview_skips_total_and_footer_rows(self, mock_currency, mock_bank) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.values_list.return_value = []

        raw = (FIXTURES / "sample_account_list_qb_title.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_list_qb_title.csv")
        mapping = chart_of_accounts.suggested_mapping(headers)
        preview = chart_of_accounts.preview_rows(rows, headers, mapping, {})
        reasons = [row.get("reason", "") for row in preview["parsed_rows"] if row.get("action") == "skip"]
        self.assertTrue(any("TOTAL" in reason for reason in reasons))
        self.assertTrue(any("footer" in reason.lower() for reason in reasons))
        create_names = {row.get("full_name") for row in preview["parsed_rows"] if row.get("action") == "create"}
        self.assertIn("NBE EGP", create_names)
        self.assertIn("Other Income", create_names)

    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_preview_reports_missing_currencies(self, mock_currency, mock_bank) -> None:
        def currency_filter(**kwargs):
            qs = Mock()
            code = kwargs.get("code__iexact", "")
            qs.first.return_value = None if code.upper() == "USD" else SimpleNamespace(id=1)
            return qs

        mock_currency.filter.side_effect = currency_filter
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.values_list.return_value = []

        raw = (FIXTURES / "sample_account_list_qb_title.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_list_qb_title.csv")
        mapping = chart_of_accounts.suggested_mapping(headers)
        preview = chart_of_accounts.preview_rows(rows, headers, mapping, {})
        self.assertIn("USD", preview["missing_currencies"])

    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_euro_currency_alias_resolves_to_eur(self, mock_currency, mock_bank) -> None:
        def currency_filter(**kwargs):
            qs = Mock()
            code = kwargs.get("code__iexact", "")
            qs.first.return_value = SimpleNamespace(id=2) if code.upper() == "EUR" else SimpleNamespace(id=1)
            return qs

        mock_currency.filter.side_effect = currency_filter
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.values_list.return_value = []

        rows = [
            {
                "Number": "1",
                "Full name": "Cash on hand EURO",
                "Type": "Bank",
                "Detail type": "Cash on hand",
                "Currency": "EURO",
                "Deleted": "No",
            }
        ]
        headers = ["Number", "Full name", "Type", "Detail type", "Currency", "Deleted"]
        mapping = chart_of_accounts.suggested_mapping(headers)
        preview = chart_of_accounts.preview_rows(rows, headers, mapping, {})
        row = preview["parsed_rows"][0]
        self.assertEqual(row["action"], "create")
        self.assertEqual(row["currency_id"], 2)
        self.assertNotIn("EURO", preview["missing_currencies"])

    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_preview_includes_error_rows(self, mock_currency, mock_bank) -> None:
        def currency_filter(**kwargs):
            qs = Mock()
            code = kwargs.get("code__iexact", "")
            qs.first.return_value = None if code.upper() == "USD" else SimpleNamespace(id=1)
            return qs

        mock_currency.filter.side_effect = currency_filter
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.values_list.return_value = []

        raw = (FIXTURES / "sample_account_list_qb_title.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_list_qb_title.csv")
        mapping = chart_of_accounts.suggested_mapping(headers)
        preview = chart_of_accounts.preview_rows(rows, headers, mapping, {})
        self.assertTrue(preview["error_rows"])
        self.assertTrue(all(row.get("action") == "error" or row.get("errors") for row in preview["error_rows"]))

    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_subaccount_inherits_parent_account_type(self, mock_currency, mock_bank) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.values_list.return_value = []

        rows = [
            {
                "Number": "51100",
                "Full name": "Travel Cost",
                "Type": "Cost of Sales",
                "Detail type": "Travel",
                "Currency": "EGP",
                "Deleted": "No",
            },
            {
                "Number": "51101",
                "Full name": "Travel Cost:Travel Accommodation Exp",
                "Type": "",
                "Detail type": "",
                "Currency": "EGP",
                "Deleted": "No",
            },
        ]
        headers = ["Number", "Full name", "Type", "Detail type", "Currency", "Deleted"]
        mapping = chart_of_accounts.suggested_mapping(headers)
        preview = chart_of_accounts.preview_rows(rows, headers, mapping, {})
        child = preview["parsed_rows"][1]
        self.assertEqual(child["action"], "create")
        self.assertEqual(child["account_type"], "cost_of_goods_sold")
        self.assertEqual(child["detail_type"], "travel")

    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_preview_parses_comma_total_balance(self, mock_currency, mock_bank) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.values_list.return_value = []

        rows = [
            {
                "Number": "11107",
                "Full name": "Units Rental Revenues",
                "Type": "Bank",
                "Detail type": "Cash on hand",
                "Total balance": "7,506,355.56",
                "Currency": "EGP",
                "Deleted": "No",
            }
        ]
        headers = ["Number", "Full name", "Type", "Detail type", "Total balance", "Currency", "Deleted"]
        mapping = chart_of_accounts.suggested_mapping(headers)
        preview = chart_of_accounts.preview_rows(rows, headers, mapping, {})
        row = preview["parsed_rows"][0]
        self.assertEqual(row["starting_balance"], "0.00")
        self.assertEqual(row["reference_balance"], "7506355.56")

    @patch("core.import_services.chart_of_accounts.transaction.atomic")
    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_commit_sets_reference_balance_not_starting_balance(self, mock_currency, mock_bank, _mock_atomic) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_bank.filter.return_value.exists.return_value = False
        mock_bank.filter.return_value.first.return_value = None
        mock_bank.values_list.return_value = []
        created: dict = {}

        def create(**kwargs):
            created.update(kwargs)
            account = SimpleNamespace(id=99, **kwargs)
            return account

        mock_bank.create.side_effect = create

        parsed = [
            {
                "action": "create",
                "code": "11107",
                "name": "Units Rental Revenues",
                "full_name": "Units Rental Revenues",
                "account_type": "cash_and_equivalents",
                "detail_type": "cash_on_hand",
                "currency_id": 1,
                "reference_balance": "7506355.56",
                "starting_balance": "0.00",
                "errors": [],
            }
        ]
        user = SimpleNamespace(id=1)
        commit_fn = getattr(chart_of_accounts.commit_rows, "__wrapped__", chart_of_accounts.commit_rows)
        result = commit_fn(parsed, {"import_balances": True}, user)
        self.assertEqual(result["created"], 1)
        self.assertEqual(str(created["reference_balance"]), "7506355.56")
        self.assertEqual(str(created["starting_balance"]), "0.00")


class CurrencySerializerTests(SimpleTestCase):
    @patch("core.serializers.Currency.objects")
    def test_write_serializer_rounds_rate_to_four_decimals(self, mock_currency) -> None:
        from core.serializers import CurrencyWriteSerializer

        mock_currency.filter.return_value.exists.return_value = False
        ser = CurrencyWriteSerializer(
            data={
                "code": "AED",
                "name": "UAE Dirham",
                "arabic_name": "درهم",
                "conversion_rate_to_egp": "14.117514",
            }
        )
        self.assertTrue(ser.is_valid(), ser.errors)
        self.assertEqual(str(ser.validated_data["conversion_rate_to_egp"]), "14.1175")
        self.assertEqual(ser.validated_data["code"], "AED")


class SupplierPreviewTests(SimpleTestCase):
    @patch("core.import_services.suppliers._resolve_opening_equity_account")
    @patch("core.import_services.suppliers.Supplier.objects")
    @patch("core.import_services.suppliers.Currency.objects")
    def test_preview_suppliers(self, mock_currency, mock_supplier, _mock_equity) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_supplier.filter.return_value.first.return_value = None

        raw = (FIXTURES / "sample_suppliers.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_suppliers.csv")
        mapping = suppliers.suggested_mapping(headers)
        preview = suppliers.preview_rows(rows, headers, mapping, {})
        self.assertEqual(preview["summary"]["create"], 2)
        self.assertEqual(preview["parsed_rows"][0]["display_name"], "Acme Supplies")


class SupplierXlsImportTests(SimpleTestCase):
    def test_read_title_hints_skips_binary_xls(self) -> None:
        binary = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 200
        self.assertEqual(_read_title_hints(binary), [])

    def test_analyze_export_match_binary_xls_no_crash(self) -> None:
        binary = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 200
        headers = ["Supplier", "Company name", "Email", "Currency", "Open Balance"]
        info = analyze_export_match(selected_entity="suppliers", headers=headers, file_bytes=binary)
        self.assertFalse(info["export_mismatch"])
        self.assertEqual(info["detected_export_type"], "suppliers")

    def test_load_suppliers_qb_supplier_header_csv(self) -> None:
        raw = (FIXTURES / "sample_suppliers_qb_export.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "suppliers.csv")
        mapping = suppliers.suggested_mapping(headers)
        self.assertIn("Supplier", headers)
        self.assertEqual(len(rows), 3)
        self.assertEqual(mapping["display_name"], "Supplier")
        self.assertIsNone(mapping["first_name"])
        self.assertEqual(mapping["company_name"], "Company name")
        self.assertEqual(mapping["email"], "Email")
        self.assertEqual(mapping["currency"], "Currency")
        self.assertEqual(mapping["open_balance"], "Open Balance")

    def test_supplier_header_maps_display_name_only_once(self) -> None:
        headers = ["Supplier", "Company name", "Email", "Currency", "Open Balance"]
        mapping = suppliers.suggested_mapping(headers)
        self.assertEqual(mapping["display_name"], "Supplier")
        self.assertIsNone(mapping["first_name"])
        assigned = [header for header in mapping.values() if header]
        self.assertEqual(len(assigned), len(set(assigned)))

    @patch("core.import_services.suppliers._resolve_opening_equity_account")
    @patch("core.import_services.suppliers.Supplier.objects")
    @patch("core.import_services.suppliers.Currency.objects")
    def test_preview_suppliers_qb_currency_labels(self, mock_currency, mock_supplier, _mock_equity) -> None:
        usd = SimpleNamespace(id=2, code="USD")
        egp = SimpleNamespace(id=1, code="EGP")

        def currency_filter(**kwargs):
            qs = Mock()
            code = kwargs.get("code__iexact", "")
            name = kwargs.get("name__iexact", "")
            if code == "USD":
                qs.first.return_value = usd
            elif code == "EGP":
                qs.first.return_value = egp
            elif name == "United States Dollar":
                qs.first.return_value = usd
            elif name == "Egyptian Pound":
                qs.first.return_value = egp
            else:
                qs.first.return_value = None
            return qs

        mock_currency.filter.side_effect = currency_filter
        mock_supplier.filter.return_value.first.return_value = None

        raw = (FIXTURES / "sample_suppliers_qb_export.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "suppliers.csv")
        mapping = suppliers.suggested_mapping(headers)
        preview = suppliers.preview_rows(rows, headers, mapping, {})
        self.assertEqual(preview["summary"]["create"], 3)
        self.assertEqual(preview["parsed_rows"][0]["currency_id"], 2)
        self.assertEqual(preview["parsed_rows"][1]["reference_balance"], "-5130.00")

    def test_load_suppliers_html_xls(self) -> None:
        raw = (FIXTURES / "sample_suppliers_qb_html.xls").read_bytes()
        headers, rows = load_tabular_rows(raw, "suppliers.xls")
        self.assertIn("Vendor", headers)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["Vendor"], "Acme Supplies")

    @patch("core.import_services.suppliers._resolve_opening_equity_account")
    @patch("core.import_services.suppliers.Supplier.objects")
    @patch("core.import_services.suppliers.Currency.objects")
    def test_preview_suppliers_html_xls(self, mock_currency, mock_supplier, _mock_equity) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_supplier.filter.return_value.first.return_value = None

        raw = (FIXTURES / "sample_suppliers_qb_html.xls").read_bytes()
        headers, rows = load_tabular_rows(raw, "suppliers.xls")
        mapping = suppliers.suggested_mapping(headers)
        preview = suppliers.preview_rows(rows, headers, mapping, {})
        self.assertEqual(preview["summary"]["create"], 2)
        first = preview["parsed_rows"][0]
        self.assertEqual(first["display_name"], "Acme Supplies")
        self.assertEqual(first["email"], "john@acme.com")
        self.assertEqual(first["phone"], "+201001112233")
        self.assertEqual(first["first_name"], "John")


class AccountHistoryBalanceTests(SimpleTestCase):
    databases = {"default"}

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_balance_mismatch_warning(self, mock_resolve, mock_register, _mock_dup) -> None:
        mock_resolve.return_value = SimpleNamespace(
            id=1, code="11201", name="NBE EGP", starting_balance=Decimal("0"), receptionist_register=False
        )
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        rows = [
            {
                "__section_account__": "11201 NBE EGP",
                "Date": "2026-01-15",
                "Transaction Type": "Deposit",
                "Amount": "1000.00",
                "Balance": "999.00",
            }
        ]
        headers = ["Date", "Transaction Type", "Amount", "Balance"]
        mapping = account_history.suggested_mapping(headers)
        mapping["section_account"] = "__section_account__"
        preview = account_history.preview_rows(rows, headers, mapping, {})
        self.assertTrue(any("differs from QuickBooks balance" in w for w in preview["parsed_rows"][0]["warnings"]))

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_balance_mismatch_strict_is_error(self, mock_resolve, mock_register, _mock_dup) -> None:
        mock_resolve.return_value = SimpleNamespace(
            id=1,
            code="11201",
            name="NBE EGP",
            starting_balance=Decimal("0"),
            account_type="cash_and_equivalents",
            receptionist_register=False,
        )
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        rows = [
            {
                "__section_account__": "11201 NBE EGP",
                "Date": "2026-01-15",
                "Transaction Type": "Payment",
                "Amount": "1000.00",
                "Balance": "999.00",
                "Name": "Cash customer EGP: Unit8",
            }
        ]
        headers = ["Date", "Transaction Type", "Amount", "Balance", "Name"]
        mapping = account_history.suggested_mapping(headers)
        mapping["section_account"] = "__section_account__"
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {"is_general_ledger": True, "strict_balance_check": True, "allow_balance_mismatch": False, "update_coa_balances": True},
        )
        parsed = preview["parsed_rows"][0]
        self.assertEqual(parsed["action"], "error")
        self.assertTrue(any("differs from QuickBooks balance" in e for e in parsed["errors"]))

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.bank_services")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_beginning_balance_chain_validation(self, mock_resolve, mock_register, mock_bank_services, _mock_dup) -> None:
        bank = SimpleNamespace(
            id=1,
            code="11101",
            name="NBE EGP",
            starting_balance=Decimal("0"),
            account_type="cash_and_equivalents",
            receptionist_register=False,
        )
        mock_resolve.return_value = bank
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_bank_services.compute_account_balance.return_value = Decimal("500.00")

        rows = [
            {
                "__section_account__": "11101 NBE EGP",
                "Date": "2026-01-01",
                "Transaction Type": "Beginning Balance",
                "Amount": "0",
                "Balance": "450.00",
            }
        ]
        headers = ["Date", "Transaction Type", "Amount", "Balance"]
        mapping = account_history.suggested_mapping(headers)
        mapping["section_account"] = "__section_account__"
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {
                "is_general_ledger": True,
                "strict_balance_check": True,
                "allow_balance_mismatch": False,
                "update_coa_balances": True,
            },
        )
        parsed = preview["parsed_rows"][0]
        self.assertEqual(parsed["action"], "error")
        self.assertTrue(any("Beginning Balance" in e for e in parsed["errors"]))


class AccountResolveTests(SimpleTestCase):
    databases = {"default"}

    @patch("core.import_services.account_resolve.BankAccount.objects")
    def test_resolve_qb_code_space_name_label(self, mock_bank) -> None:
        account = SimpleNamespace(id=4, code="11101", name="Cash on hand EGP")

        def filter_side_effect(**kwargs):
            qs = Mock()
            if kwargs.get("code__iexact") == "11101" and kwargs.get("name__iexact") == "Cash on hand EGP":
                qs.first.return_value = account
                return qs
            if kwargs.get("code__iexact") == "11101":
                qs.first.return_value = account
                return qs
            qs.first.return_value = None
            return qs

        mock_bank.filter.side_effect = filter_side_effect
        resolved = resolve_bank_account("11101 Cash on hand EGP")
        self.assertEqual(resolved, account)

    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history.resolve_split_account")
    def test_preview_returns_error_rows(self, mock_split, mock_resolve, mock_register) -> None:
        mock_resolve.return_value = None
        mock_split.return_value = (None, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        raw = (FIXTURES / "sample_account_history.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_history.csv")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(rows, headers, mapping, {})
        self.assertTrue(preview["error_rows"])
        self.assertTrue(preview["missing_accounts"])

    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history.resolve_split_account")
    def test_preview_csv_with_resolved_account(self, mock_split, mock_resolve, mock_register) -> None:
        mock_resolve.return_value = SimpleNamespace(id=1, code="11201", starting_balance=Decimal("0"))
        mock_split.return_value = (None, "Split account not found: Opening balance equity")
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        raw = (FIXTURES / "sample_account_history.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_account_history.csv")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(rows, headers, mapping, {})
        self.assertEqual(preview["summary"]["create"], 2)
        self.assertFalse(preview["missing_accounts"])

    def test_xls_date_cell_formatted(self) -> None:
        import xlrd
        from unittest.mock import MagicMock

        from core.import_services.base import _format_xls_cell

        sheet = MagicMock()
        cell = MagicMock()
        cell.ctype = xlrd.XL_CELL_DATE
        cell.value = 46036.0
        sheet.cell.return_value = cell
        sheet.book.datemode = 0
        formatted = _format_xls_cell(sheet, 0, 0)
        self.assertRegex(formatted, r"^\d{4}-\d{2}-\d{2}$")

    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history._get_or_create_tx_type")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_commit_creates_register_entries(
        self,
        mock_resolve,
        mock_split,
        mock_tx_type,
        mock_register,
    ) -> None:
        bank = SimpleNamespace(id=4, code="11101")
        mock_resolve.return_value = bank
        mock_split.return_value = (None, None)
        mock_tx_type.return_value = SimpleNamespace(id=10)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_register.create.return_value = SimpleNamespace(id=100)

        parsed = [
            {
                "action": "create",
                "section_account": "11101 Cash on hand EGP",
                "entry_date": "2026-01-15",
                "transaction_type": "Deposit",
                "amount": "1000.00",
                "memo": "Opening deposit",
                "split_account_raw": "Opening balance equity",
                "errors": [],
            }
        ]
        user = SimpleNamespace(id=1)
        commit_fn = getattr(account_history.commit_rows, "__wrapped__", account_history.commit_rows)
        result = commit_fn(parsed, {}, user)
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["affected_account_ids"], [4])
        mock_register.create.assert_called_once()

    def test_expand_section_skips_total_row(self) -> None:
        rows = [
            {"__section_account__": "11101 Cash on hand EGP", "__raw__": "TOTAL | | | | | | 1000.00 |"},
        ]
        expanded = account_history._expand_section_rows(rows, ["__section_account__", "__raw__"])
        self.assertEqual(expanded, [])


class ParseImportDateTests(SimpleTestCase):
    def test_dd_mm_yyyy_june_second(self) -> None:
        self.assertEqual(parse_import_date("02/06/2026"), date(2026, 6, 2))

    def test_register_date_single_digit_june(self) -> None:
        self.assertEqual(parse_register_import_date("2/6/2026"), date(2026, 6, 2))

    def test_register_date_not_us_feb_six(self) -> None:
        self.assertNotEqual(parse_register_import_date("2/6/2026"), date(2026, 2, 6))

    def test_strips_recorded_at_time_suffix(self) -> None:
        self.assertEqual(parse_import_date("07/06/2026 11:32:07"), date(2026, 6, 7))

    def test_register_parser_strips_recorded_at_time_suffix(self) -> None:
        self.assertEqual(parse_register_import_date("07/06/2026 11:32:07"), date(2026, 6, 7))

    def test_iso_datetime_string(self) -> None:
        self.assertEqual(parse_import_date("2026-06-02 00:00:00"), date(2026, 6, 2))

    def test_register_iso_datetime_string(self) -> None:
        self.assertEqual(parse_register_import_date("2026-06-02 00:00:00"), date(2026, 6, 2))

    def test_fuzzy_date_skips_recorded_at_header(self) -> None:
        headers = ["Recorded At", "Transaction Type", "Amount"]
        matched = fuzzy_find_header(headers, ("date", "transaction date"), exclude_recorded_date_headers=True)
        self.assertIsNone(matched)

    def test_suggested_mapping_prefers_date_over_recorded_at(self) -> None:
        headers = ["Date", "Transaction Type", "Recorded At", "Amount"]
        mapping = account_history.suggested_mapping(headers, {"bank_account_id": 7})
        self.assertEqual(mapping.get("entry_date"), "Date")
        self.assertEqual(mapping.get("recorded_at"), "Recorded At")

    def test_register_scoped_mapping_rejects_recorded_at_as_entry_date(self) -> None:
        headers = ["Recorded At", "Transaction Type", "Amount"]
        mapping = account_history.suggested_mapping(headers, {"bank_account_id": 7})
        self.assertIsNone(mapping.get("entry_date"))


class RegisterXlsxImportTests(SimpleTestCase):
    def _build_xlsx(self, headers: list[str], data_rows: list[list[object]]) -> bytes:
        import io

        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(headers)
        for row in data_rows:
            ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def test_xlsx_account_history_preserves_text_date(self) -> None:
        raw = self._build_xlsx(["Date", "Amount", "Memo"], [["2/6/2026", "100", "test"]])
        headers, rows = load_tabular_rows(raw, "register.xlsx", entity="account_history")
        self.assertIn("Date", headers)
        self.assertEqual(rows[0]["Date"], "2/6/2026")

    def test_xlsx_account_history_formats_datetime_as_dd_mm(self) -> None:
        from datetime import datetime

        raw = self._build_xlsx(["Date", "Memo"], [[datetime(2026, 6, 2), "note"]])
        headers, rows = load_tabular_rows(raw, "register.xlsx", entity="account_history")
        self.assertEqual(rows[0]["Date"], "02/06/2026")

    def test_xlsx_without_transaction_type_header_still_uses_dd_mm(self) -> None:
        from datetime import datetime

        raw = self._build_xlsx(["Date", "Memo", "Amount"], [[datetime(2026, 6, 2), "note", "50"]])
        _headers, rows = load_tabular_rows(raw, "register.xlsx", entity="account_history")
        self.assertEqual(rows[0]["Date"], "02/06/2026")

    def test_xlsx_us_mm_dd_format_swaps_to_egyptian_june(self) -> None:
        import io
        from datetime import datetime

        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(["Date", "Transaction Type", "Amount"])
        date_cell = ws.cell(row=2, column=1, value=datetime(2026, 2, 6))
        date_cell.number_format = "mm-dd-yy"
        ws.cell(row=2, column=2, value="Payment")
        ws.cell(row=2, column=3, value=800)
        buf = io.BytesIO()
        wb.save(buf)
        _headers, rows = load_tabular_rows(buf.getvalue(), "11107-rawdata.xlsx", entity="account_history")
        self.assertEqual(rows[0]["Date"], "02/06/2026")
        self.assertEqual(parse_register_import_date(rows[0]["Date"]), date(2026, 6, 2))


class RegisterCsvImportTests(SimpleTestCase):
    def test_load_csv_register_style_headers(self) -> None:
        raw = (FIXTURES / "sample_register_rawdata.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "sample_register_rawdata.csv", entity="account_history")
        self.assertIn("Date", headers)
        self.assertEqual(len(rows), 2)

    def test_load_csv_blank_date_header_variant(self) -> None:
        raw = (FIXTURES / "sample_register_blank_date_header.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "blank.csv", entity="account_history")
        self.assertEqual(headers[0], "Date")
        self.assertEqual(len(rows), 1)

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_preview_register_csv_with_bank_account_id(
        self, mock_default, mock_resolve, mock_split, mock_register, _mock_dup
    ) -> None:
        bank = SimpleNamespace(id=7, code="11107", name="Units Rental Revenues", starting_balance=Decimal("0"))
        mock_default.return_value = bank
        mock_resolve.return_value = bank
        mock_split.return_value = (None, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        raw = (FIXTURES / "sample_register_rawdata.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "11107 Units Rental Revenues - rawdata.csv", entity="account_history")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {"bank_account_id": 7, "import_filename": "11107 Units Rental Revenues - rawdata.csv"},
        )
        self.assertEqual(preview["summary"]["create"], 2)
        self.assertEqual(preview["summary"]["error"], 0)
        self.assertFalse(preview["missing_accounts"])
        payment = preview["parsed_rows"][0]
        self.assertEqual(payment["entry_name"], "Cash customer EGP: Unit8")
        self.assertEqual(payment["side"], "debit")
        self.assertEqual(payment["target_document"], "register_only")
        self.assertEqual(payment["entry_date"], "2026-06-02")

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_expense_row_credit_side_and_category_split(
        self, mock_default, mock_resolve, mock_split, mock_register, _mock_dup
    ) -> None:
        split = SimpleNamespace(id=99, code="61015", name="Maintainence")
        bank = SimpleNamespace(id=7, code="11107", name="Units Rental Revenues", starting_balance=Decimal("0"))
        mock_default.return_value = bank
        mock_resolve.return_value = bank
        mock_split.return_value = (split, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        raw = (FIXTURES / "sample_register_rawdata.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "11107 rawdata.csv", entity="account_history")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(rows, headers, mapping, {"bank_account_id": 7})
        expense = preview["parsed_rows"][1]
        self.assertEqual(expense["transaction_type"], "Expense")
        self.assertEqual(expense["action"], "create")
        # Register-page imports now always create the linked document (Expense page),
        # so an Expense row routes to the expense target rather than a raw register row.
        self.assertEqual(expense["target_document"], "expense")
        self.assertEqual(expense["side"], "credit")

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.route_gl_row")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_expense_row_routes_when_linked_documents_on(
        self, mock_default, mock_resolve, mock_split, mock_register, _mock_route, _mock_dup
    ) -> None:
        split = SimpleNamespace(id=99, code="61015", name="Maintainence")
        bank = SimpleNamespace(id=7, code="11107", name="Units Rental Revenues", starting_balance=Decimal("0"))
        mock_default.return_value = bank
        mock_resolve.return_value = bank
        mock_split.return_value = (split, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        raw = (FIXTURES / "sample_register_rawdata.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "11107 rawdata.csv", entity="account_history")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {"bank_account_id": 7, "create_linked_documents": True},
        )
        expense = preview["parsed_rows"][1]
        self.assertEqual(expense["action"], "create")
        self.assertEqual(expense["target_document"], "expense")

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history._register_row_exists", return_value=True)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_reimport_linked_on_marks_existing_register_rows(
        self,
        mock_default,
        mock_resolve,
        mock_split,
        mock_register,
        _mock_exists,
        _mock_dup_router,
    ) -> None:
        split = SimpleNamespace(id=99, code="61015", name="Maintainence")
        bank = SimpleNamespace(id=7, code="11107", name="Units Rental Revenues", starting_balance=Decimal("0"))
        mock_default.return_value = bank
        mock_resolve.return_value = bank
        mock_split.return_value = (split, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        raw = (FIXTURES / "sample_register_rawdata.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "11107 rawdata.csv", entity="account_history")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {"bank_account_id": 7, "create_linked_documents": True},
        )
        expense = preview["parsed_rows"][1]
        self.assertEqual(expense["action"], "skip")
        self.assertEqual(expense["skip_reason"], "already_exists")
        self.assertEqual(preview["summary"]["already_exists"], 2)
        self.assertEqual(preview["summary"]["create"], 0)

    def test_resolve_amount_and_side_prefers_debit_column(self) -> None:
        row = {"Debit": "800", "Credit": "", "Amount": "800"}
        mapping = {"debit": "Debit", "credit": "Credit", "amount": "Amount"}
        side, amount = account_history._resolve_amount_and_side(row, mapping)
        self.assertEqual(side, "debit")
        self.assertEqual(amount, Decimal("800"))

    def test_register_system_fields_when_bank_account_scoped(self) -> None:
        fields = account_history.system_fields_for_options({"bank_account_id": 7})
        keys = [field["key"] for field in fields]
        self.assertIn("unit", keys)
        self.assertIn("product_service", keys)
        self.assertIn("debit", keys)
        self.assertNotIn("balance", keys)

    def test_suggested_mapping_register_skips_name_inference(self) -> None:
        headers = ["Date", "Transaction Type", "unit 5", "Memo/Description", "Category"]
        mapping = account_history.suggested_mapping(headers, {"bank_account_id": 7})
        self.assertEqual(mapping.get("unit"), "unit 5")
        self.assertIsNone(mapping.get("name"))

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_register_payment_defaults_category_and_entry_name(
        self, mock_default, mock_resolve, mock_split, mock_register, _mock_dup
    ) -> None:
        bank = SimpleNamespace(id=7, code="11107", name="Units Rental Revenues", starting_balance=Decimal("0"))
        mock_default.return_value = bank
        mock_resolve.return_value = bank
        mock_split.return_value = (None, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        raw = (FIXTURES / "sample_register_rawdata.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "11107 rawdata.csv", entity="account_history")
        mapping = account_history.suggested_mapping(headers, {"bank_account_id": 7})
        preview = account_history.preview_rows(rows, headers, mapping, {"bank_account_id": 7})
        payment = preview["parsed_rows"][0]
        self.assertEqual(payment["entry_name"], "Cash customer EGP: Unit8")
        self.assertEqual(payment["split_account_id"], 7)
        self.assertTrue(preview["register_import_mode"])
        self.assertFalse(preview["records_only_mode"])

    def test_register_scoped_import_forces_live_coa_balances(self) -> None:
        from core.import_services.base import apply_import_balance_policy

        options = account_history.effective_register_import_options({"bank_account_id": 7})
        self.assertTrue(options["update_coa_balances"])
        # Register-page imports always create linked documents (Expense/Bill/
        # Transfer/Invoice/Payment) and treat every row as new data: no GL dedup,
        # only an exact full-column re-import is skipped.
        self.assertTrue(options["create_linked_documents"])
        self.assertFalse(options["skip_duplicates"])
        self.assertFalse(options["update_existing"])
        self.assertTrue(options["register_full_row_dedup"])
        with patch("core.models.BankRegisterEntry") as mock_entry:
            mock_entry.objects.aggregate.return_value = {"m": 0}
            _, freeze_balances = apply_import_balance_policy(options)
        self.assertFalse(freeze_balances)

    def test_register_scoped_import_not_blocked_when_account_has_gl_rows(self) -> None:
        # With linked-document creation on, the supplemental-import guard must NOT
        # block a register import even if the account already has GL rows -- the
        # router's row-level dedup prevents double-counting instead.
        options = account_history.effective_register_import_options({"bank_account_id": 7})
        parsed_rows = [{"action": "create", "errors": [], "skip_reason": None}]
        with patch(
            "core.import_services.account_history._account_has_gl_register_rows",
            return_value=True,
        ):
            block = account_history._guard_supplemental_register_import(parsed_rows, options)
        self.assertIsNone(block)


class RegisterFullRowDedupTests(SimpleTestCase):
    databases = {"default"}

    """Register-page imports: full-column dedup only, never against GL data."""

    def _row(self, **overrides: object) -> dict:
        row: dict = {
            "action": "create",
            "bank_account_code": "11107",
            "entry_date": "2025-01-15",
            "transaction_type": "Expense",
            "num": "100",
            "entry_name": "ACME Travel",
            "memo": "Hotel block",
            "split_account_raw": "51101 Cost of Tours",
            "product_service": "",
            "amount": "1500.00",
            "side": SIDE_DEBIT,
        }
        row.update(overrides)
        return row

    def test_register_fingerprint_namespaced_and_sensitive(self) -> None:
        from core.import_services.gl_transaction_router import (
            REGISTER_ROW_FINGERPRINT_PREFIX,
            build_gl_row_fingerprint_from_row,
            build_register_row_fingerprint,
        )

        base = self._row()
        fp = build_register_row_fingerprint(base)
        self.assertTrue(fp.startswith(REGISTER_ROW_FINGERPRINT_PREFIX))
        # Never collides with the GL fingerprint namespace.
        self.assertNotEqual(fp, build_gl_row_fingerprint_from_row(base))
        # Stable for an identical row.
        self.assertEqual(fp, build_register_row_fingerprint(self._row()))
        # Any changed column yields a different fingerprint -> created as new.
        self.assertNotEqual(fp, build_register_row_fingerprint(self._row(memo="Different memo")))
        self.assertNotEqual(fp, build_register_row_fingerprint(self._row(amount="1500.01")))

    def test_gl_colliding_row_still_creates(self) -> None:
        # A row whose loose key matches an existing GL row (existing_hashes hit)
        # must NOT be skipped under register full-row dedup.
        row = self._row()
        account_history._preview_apply_upsert_match(
            row,
            bank_account=SimpleNamespace(id=7, code="11107"),
            amount_raw=Decimal("1500.00"),
            side=SIDE_DEBIT,
            update_existing=False,
            skip_duplicates=False,
            create_linked_documents=True,
            existing_hashes={"some-gl-entry-fingerprint"},
            fp="some-gl-entry-fingerprint",
            gl_known_keys=frozenset(),
            register_full_row_dedup=True,
            register_fingerprints=set(),
        )
        self.assertEqual(row["action"], "create")
        self.assertTrue(str(row.get("register_row_fingerprint", "")).startswith("QB-REG-"))

    def test_exact_reimport_skips(self) -> None:
        from core.import_services.gl_transaction_router import build_register_row_fingerprint

        row = self._row()
        existing = {build_register_row_fingerprint(self._row())}
        account_history._preview_apply_upsert_match(
            row,
            bank_account=SimpleNamespace(id=7, code="11107"),
            amount_raw=Decimal("1500.00"),
            side=SIDE_DEBIT,
            update_existing=False,
            skip_duplicates=False,
            create_linked_documents=True,
            existing_hashes=set(),
            fp="entry-fp",
            gl_known_keys=frozenset(),
            register_full_row_dedup=True,
            register_fingerprints=existing,
        )
        self.assertEqual(row["action"], "skip")
        self.assertEqual(row["skip_reason"], "reimport_duplicate")

    def test_changed_column_creates(self) -> None:
        from core.import_services.gl_transaction_router import build_register_row_fingerprint

        # Prior import had the original row; a row with a changed column is new.
        existing = {build_register_row_fingerprint(self._row())}
        row = self._row(memo="Updated memo", amount="2000.00")
        account_history._preview_apply_upsert_match(
            row,
            bank_account=SimpleNamespace(id=7, code="11107"),
            amount_raw=Decimal("2000.00"),
            side=SIDE_DEBIT,
            update_existing=False,
            skip_duplicates=False,
            create_linked_documents=True,
            existing_hashes=set(),
            fp="entry-fp",
            gl_known_keys=frozenset(),
            register_full_row_dedup=True,
            register_fingerprints=existing,
        )
        self.assertEqual(row["action"], "create")


from core.models import Bill


class SupplierOpeningBalanceImportTests(SimpleTestCase):
    def _commit_parsed_row(self, parsed_row: dict, options: dict | None = None) -> dict:
        commit_fn = getattr(suppliers.commit_rows, "__wrapped__", suppliers.commit_rows)
        return commit_fn(parsed_row, options or {"import_balances": True, "update_existing": True}, SimpleNamespace(id=1))

    @patch("core.import_services.suppliers.BillCategoryLine.objects")
    @patch("core.import_services.suppliers.Bill.objects")
    @patch("core.import_services.suppliers.resolve_split_account")
    @patch("core.import_services.suppliers.Currency.objects")
    @patch("core.import_services.suppliers.Supplier.objects")
    def test_commit_creates_opening_bill_from_open_balance(
        self,
        mock_supplier,
        mock_currency,
        mock_split,
        mock_bill,
        mock_line,
    ) -> None:
        equity = SimpleNamespace(id=5)
        mock_split.return_value = (equity, None)
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_supplier.filter.return_value.first.return_value = None
        supplier_obj = SimpleNamespace(
            id=10,
            currency_id=1,
            street_address_1="",
            street_address_2="",
            city="",
            province="",
            postal_code="",
            country="",
        )
        mock_supplier.create.return_value = supplier_obj
        mock_bill.filter.return_value.first.return_value = None
        created_bill = SimpleNamespace(id=99, category_lines=Mock(all=Mock(return_value=Mock(delete=Mock()))))
        mock_bill.create.return_value = created_bill

        parsed = [
            {
                "action": "create",
                "display_name": "Beta Vendor",
                "currency_id": 1,
                "reference_balance": "-5130.00",
                "is_active": True,
                "errors": [],
            }
        ]
        result = self._commit_parsed_row(parsed, {"import_balances": True, "import_opening_bills": True, "update_existing": True})
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["opening_bills"], 1)
        mock_bill.create.assert_called_once()
        create_kwargs = mock_bill.create.call_args.kwargs
        self.assertEqual(create_kwargs["bill_no"], suppliers.OPENING_BILL_NO)
        self.assertEqual(create_kwargs["total"], Decimal("-5130.00"))
        self.assertEqual(create_kwargs["balance_due"], Decimal("-5130.00"))
        mock_line.create.assert_called_once()

    @patch("core.import_services.suppliers.Bill.objects")
    @patch("core.import_services.suppliers.Currency.objects")
    @patch("core.import_services.suppliers.Supplier.objects")
    def test_commit_skips_opening_bill_when_import_balances_false(
        self,
        mock_supplier,
        mock_currency,
        mock_bill,
    ) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_supplier.filter.return_value.first.return_value = None
        mock_obj = SimpleNamespace(id=10, currency_id=1)
        mock_supplier.create.return_value = mock_obj

        parsed = [
            {
                "action": "create",
                "display_name": "Beta Vendor",
                "currency_id": 1,
                "reference_balance": "1500.00",
                "is_active": True,
                "errors": [],
            }
        ]
        result = self._commit_parsed_row(parsed, {"import_balances": False, "update_existing": True})
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["opening_bills"], 0)
        mock_bill.create.assert_not_called()
        mock_bill.filter.assert_not_called()
        self.assertFalse(hasattr(mock_obj, "reported_open_balance"))

    @patch("core.import_services.suppliers.Bill.objects")
    @patch("core.import_services.suppliers.Currency.objects")
    @patch("core.import_services.suppliers.Supplier.objects")
    def test_commit_reference_balance_only_without_opening_bills(
        self,
        mock_supplier,
        mock_currency,
        mock_bill,
    ) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_supplier.filter.return_value.first.return_value = None
        mock_obj = SimpleNamespace(id=10, currency_id=1, save=Mock())
        mock_supplier.create.return_value = mock_obj

        parsed = [
            {
                "action": "create",
                "display_name": "Beta Vendor",
                "currency_id": 1,
                "reference_balance": "1500.00",
                "is_active": True,
                "errors": [],
            }
        ]
        result = self._commit_parsed_row(parsed, {"import_balances": True, "update_existing": True})
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["opening_bills"], 0)
        mock_bill.create.assert_not_called()
        mock_obj.save.assert_called()
    @patch("core.import_services.suppliers.BillCategoryLine.objects")
    @patch("core.import_services.suppliers.Bill.objects")
    @patch("core.import_services.suppliers.resolve_split_account")
    @patch("core.import_services.suppliers.Currency.objects")
    @patch("core.import_services.suppliers.Supplier.objects")
    def test_commit_updates_existing_opening_bill_on_reimport(
        self,
        mock_supplier,
        mock_currency,
        mock_split,
        mock_bill,
        mock_line,
    ) -> None:
        equity = SimpleNamespace(id=5)
        mock_split.return_value = (equity, None)
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        existing_supplier = SimpleNamespace(
            id=10,
            currency_id=1,
            street_address_1="",
            street_address_2="",
            city="",
            province="",
            postal_code="",
            country="",
            save=Mock(),
        )
        mock_supplier.filter.return_value.first.return_value = existing_supplier
        existing_bill = SimpleNamespace(
            id=99,
            currency_id=1,
            subtotal=Decimal("1500.00"),
            tax_total=Decimal("0"),
            total=Decimal("1500.00"),
            balance_due=Decimal("1500.00"),
            status=Bill.STATUS_OPEN,
            category_lines=Mock(all=Mock(return_value=Mock(delete=Mock()))),
            save=Mock(),
        )
        mock_bill.filter.return_value.first.return_value = existing_bill

        parsed = [
            {
                "action": "update",
                "display_name": "Al Moudira Hotel",
                "currency_id": 1,
                "reference_balance": "2000.00",
                "is_active": True,
                "errors": [],
            }
        ]
        result = self._commit_parsed_row(parsed, {"import_balances": True, "import_opening_bills": True, "update_existing": True})
        self.assertEqual(result["updated"], 1)
        self.assertEqual(result["opening_bills"], 1)
        mock_bill.create.assert_not_called()
        existing_bill.save.assert_called_once()
        self.assertEqual(existing_bill.total, Decimal("2000.00"))
        self.assertEqual(existing_bill.balance_due, Decimal("2000.00"))
        mock_line.create.assert_called_once()


class SupplierTransactionImportTests(SimpleTestCase):
    def test_load_supplier_transaction_list_csv(self) -> None:
        from core.import_services.supplier_transactions import load_supplier_report_rows

        raw = (FIXTURES / "sample_supplier_transaction_list.csv").read_bytes()
        headers, rows = load_supplier_report_rows(raw)
        self.assertIn("__section_supplier__", headers)
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["__section_supplier__"], "Al Moudira Hotel")
        self.assertEqual(rows[1]["Transaction type"], "Bill Payment (Cheque)")

    def test_detect_supplier_transaction_export(self) -> None:
        from core.import_services.file_detection import EXPORT_SUPPLIER_TRANSACTIONS, detect_export_type
        from core.import_services.supplier_transactions import load_supplier_report_rows

        raw = (FIXTURES / "sample_supplier_transaction_list.csv").read_bytes()
        headers, _ = load_supplier_report_rows(raw)
        detected = detect_export_type(headers=headers, file_bytes=raw)
        self.assertEqual(detected, EXPORT_SUPPLIER_TRANSACTIONS)

    @patch("core.import_services.supplier_transactions.is_bank_cash_account", return_value=True)
    @patch("core.import_services.supplier_transactions.is_cross_import_duplicate", return_value=False)
    @patch("core.import_services.supplier_transactions.Expense.objects")
    @patch("core.import_services.supplier_transactions.BillPayment.objects")
    @patch("core.import_services.supplier_transactions.Bill.objects")
    @patch("core.import_services.supplier_transactions.resolve_bank_account")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    @patch("core.import_services.supplier_transactions.Currency.objects")
    def test_preview_supplier_transactions(
        self,
        mock_currency,
        mock_supplier,
        mock_bank,
        mock_bill,
        mock_payment,
        _mock_expense,
        _mock_cross,
        _mock_bank_cash,
    ) -> None:
        from core.import_services.supplier_transactions import load_supplier_report_rows

        usd = SimpleNamespace(id=2, code="USD")
        egp = SimpleNamespace(id=1, code="EGP")
        mock_currency.filter.return_value.first.side_effect = [usd, usd, usd, egp]
        mock_supplier.filter.return_value.first.return_value = SimpleNamespace(
            id=10, currency_id=2, currency=usd, default_expense_category_id=None
        )
        mock_bank.return_value = SimpleNamespace(
            id=5,
            code="11102",
            currency_id=2,
            currency=usd,
            account_type="cash_and_equivalents",
        )
        mock_bill.filter.return_value.exists.return_value = False
        mock_payment.filter.return_value.exists.return_value = False
        _mock_expense.filter.return_value.exists.return_value = False

        raw = (FIXTURES / "sample_supplier_transaction_list.csv").read_bytes()
        headers, rows = load_supplier_report_rows(raw)
        mapping = supplier_transactions.suggested_mapping(headers)
        preview = supplier_transactions.preview_rows(rows, headers, mapping, {})
        self.assertGreaterEqual(preview["summary"]["create"], 1)
        self.assertIn("missing_suppliers", preview)


class GlLinkedImportTests(SimpleTestCase):
    databases = {"default"}

    def test_prefetch_gl_import_duplicate_keys_extracts_markers(self) -> None:
        from core.import_services.gl_transaction_router import prefetch_gl_import_duplicate_keys, qb_gl_memo_marker

        key_a = "QB-GL-11101-2026-01-01-Expense-abc"
        key_b = "QB-GL-11101-2026-01-02-Payment-def"
        key_closed = "QB-GL-21100-2026-04-20-Bill-closed"
        with patch("core.import_services.gl_transaction_router.Expense.objects") as mock_expense, patch(
            "core.import_services.gl_transaction_router.JournalEntry.objects"
        ) as mock_journal, patch("core.import_services.gl_transaction_router.Bill.objects") as mock_bill_model, patch(
            "core.import_services.gl_transaction_router.BillPayment.objects"
        ) as mock_bill_payment, patch(
            "core.import_services.gl_transaction_router.InvoicePayment.objects"
        ) as mock_invoice, patch("core.import_services.gl_transaction_router.BankTransfer.objects") as mock_transfer:
            mock_bill_model.filter.return_value.values_list.return_value.iterator.return_value = [
                (99, f"Bill {qb_gl_memo_marker(key_closed)}", Decimal("0")),
            ]
            for mock_model in (mock_journal, mock_invoice, mock_transfer):
                mock_model.filter.return_value.values_list.return_value.iterator.return_value = [
                    (1, f"Note {qb_gl_memo_marker(key_b)}"),
                ]
            mock_bill_payment.filter.return_value.values_list.return_value.iterator.return_value = [
                (2, f"QuickBooks import: {key_b}"),
            ]
            mock_expense.filter.return_value.values_list.return_value.iterator.return_value = [
                (3, f"Imported {qb_gl_memo_marker(key_a)}"),
            ]
            keys = prefetch_gl_import_duplicate_keys()
        self.assertIn(key_a, keys)
        self.assertIn(key_b, keys)
        self.assertNotIn(key_closed, keys)

    def test_preview_route_skips_duplicate_without_marker_db_lookup(self) -> None:
        from core.import_services.gl_transaction_router import preview_route

        row = {
            "transaction_type": "Expense",
            "bank_account_code": "11101",
            "entry_date": "2026-01-01",
            "amount": "100",
            "side": "debit",
            "num": "",
            "entry_name": "Vendor",
            "memo": "Test",
        }
        known_key = "QB-GL-11101-2026-01-01-Expense-dup"
        with patch(
            "core.import_services.gl_transaction_router.build_gl_row_fingerprint_from_row",
            return_value=known_key,
        ), patch(
            "core.import_services.gl_transaction_router.find_gl_import_match",
        ) as mock_match, patch(
            "core.import_services.gl_transaction_router._find_document_by_marker",
        ) as mock_marker:
            meta = preview_route(
                row,
                known_keys=frozenset({known_key}),
                doc_index={known_key: ("expense", 42, f"[QB:GL:{known_key}]")},
                update_existing=False,
                skip_duplicates=True,
            )
        self.assertEqual(meta["match_action"], "skip")
        mock_match.assert_not_called()
        mock_marker.assert_not_called()

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.bank_services.compute_account_balance")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_gl_bank_section_filter(self, mock_resolve, mock_split, mock_register, mock_balance, _mock_dup_router) -> None:
        bank = SimpleNamespace(id=1, code="11101", name="NBE EGP", account_type="cash_and_equivalents", starting_balance=Decimal("0"))
        expense_acct = SimpleNamespace(id=2, code="61011", name="Admin", account_type="expense", starting_balance=Decimal("0"))

        def resolve_side(label: str):
            if "11101" in label:
                return bank
            if "61011" in label:
                return expense_acct
            return None

        mock_resolve.side_effect = resolve_side
        mock_split.return_value = (SimpleNamespace(id=3, code="61011"), None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_balance.return_value = Decimal("46147.50")

        raw = (FIXTURES / "sample_general_ledger_bank.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "SkyLine Tours_General Ledger_Jan-June.csv")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {
                "import_filename": "SkyLine Tours_General Ledger_Jan-June.csv",
                "bank_sections_only": True,
                "create_linked_documents": False,
            },
        )
        sections = {row.get("section_account") for row in preview["parsed_rows"]}
        self.assertTrue(any("11101" in str(s) for s in sections))
        self.assertFalse(any("61011" in str(s) for s in sections))

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.bank_services.compute_account_balance")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_gl_bank_sections_only_toggle_row_counts(
        self, mock_resolve, mock_split, mock_register, mock_balance, _mock_dup_router
    ) -> None:
        bank = SimpleNamespace(id=1, code="11101", name="NBE EGP", account_type="cash_and_equivalents", starting_balance=Decimal("0"))
        expense_acct = SimpleNamespace(id=2, code="61011", name="Admin", account_type="expense", starting_balance=Decimal("0"))
        petty = SimpleNamespace(id=3, code="11201", name="Petty Cash", account_type="cash_and_equivalents", starting_balance=Decimal("0"))

        def resolve_side(label: str):
            if "11101" in label:
                return bank
            if "61011" in label:
                return expense_acct
            if "11201" in label:
                return petty
            return None

        mock_resolve.side_effect = resolve_side
        mock_split.return_value = (SimpleNamespace(id=4, code="61011"), None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_balance.return_value = Decimal("46147.50")

        raw = (FIXTURES / "sample_general_ledger_bank.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "SkyLine Tours_General Ledger_Jan-June.csv")
        mapping = account_history.suggested_mapping(headers)
        base_options = {"import_filename": "SkyLine Tours_General Ledger_Jan-June.csv", "create_linked_documents": False}

        preview_bank_only = account_history.preview_rows(
            rows, headers, mapping, {**base_options, "bank_sections_only": True}
        )
        preview_all_sections = account_history.preview_rows(
            rows, headers, mapping, {**base_options, "bank_sections_only": False}
        )

        self.assertGreater(preview_all_sections["total_rows"], preview_bank_only["total_rows"])
        self.assertGreater(preview_bank_only["summary"]["skipped_non_bank_sections"], 0)
        self.assertEqual(preview_all_sections["summary"]["skipped_non_bank_sections"], 0)
        self.assertGreater(preview_bank_only["summary"]["parsed_transaction_rows"], 0)
        self.assertEqual(
            preview_bank_only["summary"]["parsed_transaction_rows"],
            preview_all_sections["summary"]["parsed_transaction_rows"],
        )
        self.assertGreaterEqual(preview_bank_only["summary"]["beginning_balance_rows"], 1)

    def test_load_gl_csv_qb_section_format(self) -> None:
        raw = (FIXTURES / "sample_general_ledger_qb_sections.csv").read_bytes()
        headers, rows = load_tabular_rows(
            raw,
            "SkyLine Tours_General Ledger_Jan-June.csv",
            entity="account_history",
        )
        self.assertIn("__section_account__", headers)
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(row.get("__section_account__") for row in rows))
        self.assertEqual(rows[0]["__section_account__"], "11101 Cash on hand EGP")
        self.assertEqual(rows[-1]["__section_account__"], "11102 Cash on hand USD")

    @patch("core.import_services.account_history.preview_route")
    @patch("core.import_services.account_history.bank_services.compute_account_balance")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_gl_qb_sections_no_section_header_errors(
        self, mock_resolve, mock_split, mock_register, mock_balance, mock_preview_route
    ) -> None:
        bank_11101 = SimpleNamespace(
            id=1,
            code="11101",
            name="Cash on hand EGP",
            account_type="cash_and_equivalents",
            starting_balance=Decimal("0"),
        )
        bank_11102 = SimpleNamespace(
            id=2,
            code="11102",
            name="Cash on hand USD",
            account_type="cash_and_equivalents",
            starting_balance=Decimal("0"),
        )
        expense_acct = SimpleNamespace(
            id=3,
            code="61011",
            name="General & Admin Exp",
            account_type="expense",
            starting_balance=Decimal("0"),
        )

        def resolve_side(label: str):
            if "11101" in label:
                return bank_11101
            if "11102" in label:
                return bank_11102
            if "61011" in label:
                return expense_acct
            return None

        mock_resolve.side_effect = resolve_side
        mock_split.return_value = (expense_acct, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_balance.return_value = Decimal("0")
        mock_preview_route.return_value = {
            "target_document": "expense",
            "linked_summary": "Expense",
            "idempotency_key": "test-key",
        }

        raw = (FIXTURES / "sample_general_ledger_qb_sections.csv").read_bytes()
        headers, rows = load_tabular_rows(
            raw,
            "SkyLine Tours_General Ledger_Jan-June.csv",
            entity="account_history",
        )
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {
                "import_filename": "SkyLine Tours_General Ledger_Jan-June.csv",
                "bank_sections_only": True,
                "create_linked_documents": True,
            },
        )
        self.assertEqual(preview["summary"]["error"], 0)
        self.assertGreaterEqual(preview["summary"]["skipped_non_bank_sections"], 1)
        sections = {row.get("section_account") for row in preview["parsed_rows"]}
        self.assertTrue(any("11101" in str(s) for s in sections))
        self.assertTrue(any("11102" in str(s) for s in sections))
        self.assertFalse(any("61011" in str(s) for s in sections))
        exchange_rows = [row for row in preview["parsed_rows"] if row.get("bank_account_code") == "11102"]
        self.assertEqual(len(exchange_rows), 1)

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.preview_route")
    @patch("core.import_services.account_history.bank_services.compute_account_balance")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_gl_strict_balance_error(
        self, mock_resolve, mock_split, mock_register, mock_balance, mock_preview_route, _mock_dup
    ) -> None:
        bank = SimpleNamespace(id=1, code="11101", name="NBE EGP", account_type="cash_and_equivalents", starting_balance=Decimal("46147.50"))
        mock_resolve.return_value = bank
        mock_split.return_value = (SimpleNamespace(id=3, code="61011"), None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_balance.return_value = Decimal("46147.50")
        mock_preview_route.return_value = {
            "target_document": "expense",
            "linked_summary": "Expense",
            "idempotency_key": "test-key",
        }

        rows = [
            {
                "__section_account__": "11101 NBE EGP",
                "Transaction date": "2025-01-05",
                "Transaction type": "Expense",
                "Number": "101",
                "Description": "Supplies",
                "Split account": "61011 Admin",
                "Credit": "50.00",
                "Balance": "999.00",
            }
        ]
        headers = ["Transaction date", "Transaction type", "Number", "Description", "Split account", "Credit", "Balance"]
        mapping = account_history.suggested_mapping(headers)
        mapping["section_account"] = "__section_account__"
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {"import_filename": "SkyLine Tours_General Ledger_test.csv", "strict_balance_check": True, "update_coa_balances": True},
        )
        row = preview["parsed_rows"][0]
        self.assertEqual(row["action"], "error")
        self.assertGreaterEqual(preview["summary"].get("balance_errors", 0), 1)

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    def test_preview_route_expense(self, _mock_dup) -> None:
        from core.import_services.gl_transaction_router import preview_route

        meta = preview_route(
            {
                "transaction_type": "Expense",
                "bank_account_code": "11101",
                "entry_date": "2025-01-05",
                "amount": "50.00",
                "side": "credit",
                "num": "101",
                "split_account_id": 3,
            }
        )
        self.assertEqual(meta["target_document"], "expense")

    def test_detect_general_ledger_label(self) -> None:
        raw = (FIXTURES / "sample_general_ledger_bank.csv").read_bytes()
        headers, _ = load_tabular_rows(raw, "SkyLine Tours_General Ledger_Jan-June.csv")
        info = analyze_export_match(selected_entity="account_history", headers=headers, file_bytes=raw)
        self.assertEqual(info["detected_export_label"], "QuickBooks General Ledger")

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.gl_transaction_router.create_expense")
    @patch("core.import_services.gl_transaction_router.resolve_split_account")
    @patch("core.import_services.gl_transaction_router.resolve_bank_account")
    def test_route_gl_expense_calls_create_expense(self, mock_resolve, mock_split, mock_create, _mock_dup) -> None:
        from core.import_services.gl_transaction_router import route_gl_row

        bank = SimpleNamespace(id=1, code="11101", currency_id=1, account_type="cash_and_equivalents")
        split = SimpleNamespace(id=3, code="61011")
        mock_resolve.return_value = bank
        mock_split.return_value = (split, None)
        mock_create.return_value = {"id": 99}

        result = route_gl_row(
            {
                "transaction_type": "Expense",
                "section_account": "11101 NBE EGP",
                "bank_account_id": 1,
                "bank_account_code": "11101",
                "entry_date": "2025-01-05",
                "amount": "50.00",
                "side": "credit",
                "num": "101",
                "split_account_raw": "61011 Admin",
                "memo": "Supplies",
            },
            user=Mock(),
        )
        self.assertEqual(result.status, "created")
        self.assertEqual(result.document_type, "expense")
        mock_create.assert_called_once()
        self.assertTrue(mock_create.call_args.kwargs.get("import_mode"))

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.gl_transaction_router.create_invoice_payment")
    @patch("core.import_services.gl_transaction_router.list_open_invoices")
    @patch("core.import_services.gl_transaction_router.resolve_bank_account")
    def test_route_gl_payment_no_open_invoices(
        self, mock_resolve, mock_list_invoices, mock_create_payment, _mock_dup
    ) -> None:
        from core.import_services.gl_transaction_router import route_gl_row

        bank = SimpleNamespace(id=7, code="11107", currency_id=1, account_type="cash_and_equivalents")
        mock_resolve.return_value = bank
        mock_list_invoices.return_value = {"results": []}
        mock_create_payment.return_value = {"id": 55}

        result = route_gl_row(
            {
                "transaction_type": "Payment",
                "section_account": "11107 Units Rental Revenues",
                "bank_account_id": 7,
                "bank_account_code": "11107",
                "entry_date": "2025-06-17",
                "amount": "3850.00",
                "side": "debit",
                "num": "",
                "entry_name": "Cash customer EGP:Unit 115",
                "memo": "Unit rental",
            },
            user=Mock(),
        )
        self.assertEqual(result.status, "skipped")
        self.assertEqual(result.document_type, "invoice_payment")
        self.assertEqual(result.message, "no_open_invoices")
        mock_create_payment.assert_not_called()


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "import-permission-test",
        }
    }
)
class ImportPermissionTests(SimpleTestCase):
    @patch("core.import_views.ImportPreviewView.get_throttles", return_value=[])
    @patch("core.import_views.write_audit")
    def test_preview_requires_file(self, _mock_audit, _mock_throttle) -> None:
        from rest_framework.test import APIRequestFactory, force_authenticate

        from core.import_views import ImportPreviewView

        request = APIRequestFactory().post("/api/imports/preview/")
        force_authenticate(request, user=Mock(is_authenticated=True, id=1, pk=1, effective_role="accounting_team"))
        response = ImportPreviewView.as_view()(request)
        self.assertEqual(response.status_code, 400)

    @patch("core.import_views.ImportPreviewView.get_throttles", return_value=[])
    @patch("core.import_views.write_audit")
    @patch("core.import_views.load_tabular_rows")
    @patch("core.import_views.read_upload_bytes")
    def test_preview_success_shape(self, mock_read, mock_load, _mock_audit, _mock_throttle) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIRequestFactory, force_authenticate

        from core.import_views import ImportPreviewView

        mock_read.return_value = (b"Number,Full name,Type\n1,Test,Bank\n", "test.csv")
        mock_load.return_value = (["Number", "Full name", "Type"], [{"Number": "1", "Full name": "Test", "Type": "Bank"}])

        factory = APIRequestFactory()
        request = factory.post(
            "/api/imports/preview/?entity=chart_of_accounts",
            {
                "entity": "chart_of_accounts",
                "file": SimpleUploadedFile("test.csv", b"Number,Full name,Type\n1,Test,Bank\n", content_type="text/csv"),
            },
            format="multipart",
        )
        force_authenticate(request, user=Mock(is_authenticated=True, id=1, pk=1, effective_role="accounting_team"))

        with patch("core.import_services.chart_of_accounts.Currency.objects") as mock_currency, patch(
            "core.import_services.chart_of_accounts.BankAccount.objects"
        ) as mock_bank:
            mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
            mock_bank.filter.return_value.exists.return_value = False
            mock_bank.values_list.return_value = []
            response = ImportPreviewView.as_view()(request)

        if response.status_code != 200:
            self.assertEqual(response.status_code, 200, msg=str(response.data))
        self.assertIn("preview_token", response.data["data"])

    @patch("core.import_views.ImportPreviewView.get_throttles", return_value=[])
    @patch("core.import_views.write_audit")
    @patch("core.import_views.load_tabular_rows")
    @patch("core.import_views.read_upload_bytes")
    def test_preview_mismatch_returns_400(self, mock_read, mock_load, _mock_audit, _mock_throttle) -> None:
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIRequestFactory, force_authenticate

        from core.import_views import ImportPreviewView

        raw = (FIXTURES / "sample_account_list_qb_title.csv").read_bytes()
        mock_read.return_value = (raw, "account list.csv")
        mock_load.return_value = load_tabular_rows(raw, "account list.csv")

        factory = APIRequestFactory()
        request = factory.post(
            "/api/imports/preview/?entity=account_history",
            {
                "entity": "account_history",
                "file": SimpleUploadedFile("account list.csv", raw, content_type="text/csv"),
            },
            format="multipart",
        )
        force_authenticate(request, user=Mock(is_authenticated=True, id=1, pk=1, effective_role="accounting_team"))
        response = ImportPreviewView.as_view()(request)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["data"]["code"], "import_export_mismatch")
        self.assertEqual(response.data["data"]["details"]["suggested_entity"], "chart_of_accounts")


class TransactionRoutingTests(SimpleTestCase):
    databases = {"default"}

    def test_requires_linked_document_bill_payment(self) -> None:
        from core.import_services.gl_transaction_router import requires_linked_document

        with patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False):
            self.assertTrue(requires_linked_document("Bill Payment (Cheque)"))

    def test_requires_linked_document_deposit(self) -> None:
        from core.import_services.gl_transaction_router import allows_register_only_receipt, requires_linked_document

        with patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False):
            self.assertTrue(requires_linked_document("Deposit"))
            self.assertFalse(requires_linked_document("Deposit", {"bank_account_id": 7}))
            self.assertTrue(allows_register_only_receipt("Payment", {"bank_account_id": 7}))
            self.assertFalse(allows_register_only_receipt("Payment", {}))

    def test_strict_balance_skipped_when_records_only(self) -> None:
        with patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False):
            with patch("core.import_services.account_history.BankRegisterEntry.objects") as mock_register:
                with patch("core.import_services.account_history.resolve_bank_account") as mock_resolve:
                    mock_resolve.return_value = SimpleNamespace(
                        id=1,
                        code="11201",
                        name="NBE EGP",
                        starting_balance=Decimal("0"),
                        account_type="cash_and_equivalents",
                        receptionist_register=False,
                    )
                    filtered = mock_register.filter.return_value
                    filtered.filter.return_value = filtered
                    filtered.exists.return_value = False
                    rows = [
                        {
                            "__section_account__": "11201 NBE EGP",
                            "Date": "2026-01-15",
                            "Transaction Type": "Payment",
                            "Amount": "1000.00",
                            "Balance": "999.00",
                        }
                    ]
                    headers = ["Date", "Transaction Type", "Amount", "Balance"]
                    mapping = account_history.suggested_mapping(headers)
                    mapping["section_account"] = "__section_account__"
                    preview = account_history.preview_rows(
                        rows,
                        headers,
                        mapping,
                        {
                            "is_general_ledger": True,
                            "strict_balance_check": True,
                            "update_coa_balances": False,
                        },
                    )
                    parsed = preview["parsed_rows"][0]
                    self.assertEqual(parsed["action"], "create")
                    self.assertTrue(preview["records_only_mode"])

    def test_starting_balance_blank_becomes_zero(self) -> None:
        from core.import_services.chart_of_accounts import _starting_balance_from_row

        value = _starting_balance_from_row({"reference_balance": ""}, import_balances=True, balance_mode="set_from_csv")
        self.assertEqual(value, Decimal("0.00"))

    def test_preview_route_bill_payment_target(self) -> None:
        from core.import_services.gl_transaction_router import preview_route

        with patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False):
            meta = preview_route(
                {
                    "transaction_type": "Bill Payment (Cheque)",
                    "bank_account_code": "11101",
                    "entry_date": "2025-01-01",
                    "amount": "100",
                    "side": "credit",
                    "num": "1",
                }
            )
        self.assertEqual(meta["target_document"], "bill_payment")


class ValidateCoaImportTests(SimpleTestCase):
    def test_parse_account_list_csv(self) -> None:
        from core.management.commands.validate_coa_import import _parse_account_list_csv

        path = FIXTURES / "sample_account_list.csv"
        if not path.exists():
            self.skipTest("fixture missing")
        parsed = _parse_account_list_csv(path)
        self.assertTrue(len(parsed) >= 1)


class ImportBalancePolicyTests(SimpleTestCase):
    databases = {"default"}

    def test_apply_import_balance_policy_defaults_to_freeze(self) -> None:
        from core.import_services.base import apply_import_balance_policy

        with patch("core.models.BankRegisterEntry") as mock_entry:
            mock_entry.objects.aggregate.return_value = {"m": 42}
            watermark, freeze = apply_import_balance_policy({})
            self.assertEqual(watermark, 42)
            self.assertTrue(freeze)

    def test_apply_import_balance_policy_respects_update_flag(self) -> None:
        from core.import_services.base import apply_import_balance_policy

        with patch("core.models.BankRegisterEntry") as mock_entry:
            mock_entry.objects.aggregate.return_value = {"m": 10}
            watermark, freeze = apply_import_balance_policy({"update_coa_balances": True})
            self.assertEqual(watermark, 10)
            self.assertFalse(freeze)

    def test_finalize_import_balance_policy_updates_rows(self) -> None:
        from core.import_services.base import finalize_import_balance_policy

        with patch("core.models.BankRegisterEntry") as mock_entry:
            mock_entry.objects.filter.return_value.update.return_value = 3
            count = finalize_import_balance_policy(watermark=5, freeze=True)
            self.assertEqual(count, 3)
            mock_entry.objects.filter.assert_called_once_with(id__gt=5)

    def test_finalize_import_balance_policy_skips_when_not_freezing(self) -> None:
        from core.import_services.base import finalize_import_balance_policy

        count = finalize_import_balance_policy(watermark=5, freeze=False)
        self.assertEqual(count, 0)

    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap", return_value={"register_rows": 0, "bills": 0, "bill_payments": 0, "bill_payment_lines": 0, "expenses": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_supplier_commit_freezes_balances_by_default(
        self, mock_supplier, mock_apply, mock_finalize, _mock_purge
    ) -> None:
        mock_apply.return_value = (100, True)
        mock_finalize.return_value = 2
        mock_supplier.filter.return_value.first.return_value = None
        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn(
            [{"action": "error", "errors": ["Supplier missing"]}],
            {},
            user=SimpleNamespace(id=1),
        )
        mock_apply.assert_called_once()
        mock_finalize.assert_called_once_with(watermark=100, freeze=True)
        self.assertEqual(result["frozen_register_rows"], 2)

    @patch("core.bank_services.BankRegisterEntry")
    def test_bulk_manual_balance_deltas_filters_affects_balance(self, mock_entry) -> None:
        from core.bank_services import _bulk_manual_balance_deltas

        mock_entry.objects.filter.return_value.values.return_value.annotate.return_value = []
        _bulk_manual_balance_deltas([1, 2])
        mock_entry.objects.filter.assert_called_once_with(bank_account_id__in=[1, 2], affects_balance=True)

    def test_row_net_skips_non_affecting_entries(self) -> None:
        from core.bank_services import _row_net

        net = _row_net({"debit": "100.00", "credit": "", "affects_balance": False})
        self.assertEqual(net, Decimal("0.00"))
        net2 = _row_net({"debit": "100.00", "credit": "", "affects_balance": True})
        self.assertEqual(net2, Decimal("100.00"))

    @patch("core.import_services.journal.finalize_import_balance_policy")
    @patch("core.import_services.journal.apply_import_balance_policy")
    @patch("core.import_services.journal.docs.import_journal_entries_from_csv")
    def test_journal_commit_freezes_balances_by_default(
        self, mock_import, mock_apply, mock_finalize
    ) -> None:
        mock_apply.return_value = (50, True)
        mock_finalize.return_value = 4
        mock_import.return_value = {"imported": 2, "entries": []}
        commit_fn = getattr(journal.commit_rows, "__wrapped__", journal.commit_rows)
        result = commit_fn([], {"csv_text": "journal_no,journal_date,account_code,debit,credit\n"}, user=SimpleNamespace(id=1))
        mock_apply.assert_called_once()
        mock_finalize.assert_called_once_with(watermark=50, freeze=True)
        self.assertEqual(result["frozen_register_rows"], 4)
        self.assertTrue(result["coa_balances_unchanged"])


class StrictImportCheckboxTests(SimpleTestCase):
    def test_refresh_parsed_rows_for_commit_reapplies_options(self) -> None:
        from core.import_services.base import refresh_parsed_rows_for_commit

        source_rows = [{"Date": "2026-01-01", "Transaction Type": "Expense", "Amount": "10"}]
        headers = ["Date", "Transaction Type", "Amount"]
        stale_parsed = [{"action": "error", "errors": ["stale"]}]
        payload = {
            "entity": "account_history",
            "source_rows": source_rows,
            "headers": headers,
            "column_mapping": {},
            "parsed_rows": stale_parsed,
            "options": {"create_linked_documents": False},
        }

        def preview_rows(rows, hdrs, mapping, options):  # type: ignore[no-untyped-def]
            _ = rows, hdrs, mapping
            if options.get("create_linked_documents"):
                return {"parsed_rows": [{"action": "create", "target_document": "expense"}]}
            return {"parsed_rows": [{"action": "create", "target_document": "register_only"}]}

        handler = {"preview_rows": preview_rows}
        refreshed = refresh_parsed_rows_for_commit(
            handler=handler,
            payload=payload,
            options={"create_linked_documents": True},
        )
        self.assertEqual(refreshed[0]["target_document"], "expense")

    def test_refresh_parsed_rows_skips_when_options_unchanged(self) -> None:
        from core.import_services.base import refresh_parsed_rows_for_commit

        cached_rows = [{"action": "create", "target_document": "expense", "row": 1}]
        payload = {
            "entity": "account_history",
            "source_rows": [{"Date": "2026-01-01"}],
            "headers": ["Date"],
            "column_mapping": {},
            "parsed_rows": cached_rows,
            "options": {"create_linked_documents": True, "update_coa_balances": False},
        }

        def preview_rows(*_args, **_kwargs):  # type: ignore[no-untyped-def]
            raise AssertionError("preview_rows should not run when options unchanged")

        handler = {"preview_rows": preview_rows}
        result = refresh_parsed_rows_for_commit(
            handler=handler,
            payload=payload,
            options={"create_linked_documents": True, "update_coa_balances": False},
        )
        self.assertIs(result, cached_rows)

    def test_commit_requires_preview_refresh_when_linked_toggle_changes(self) -> None:
        from core.import_services.base import commit_requires_preview_refresh

        self.assertTrue(
            commit_requires_preview_refresh(
                entity="account_history",
                cached_options={"create_linked_documents": False},
                commit_options={"create_linked_documents": True},
            )
        )
        self.assertFalse(
            commit_requires_preview_refresh(
                entity="account_history",
                cached_options={"create_linked_documents": True, "update_coa_balances": False},
                commit_options={"create_linked_documents": True, "update_coa_balances": False},
            )
        )

    def test_resolve_import_mode_defaults(self) -> None:
        from core.import_services.base import resolve_import_mode

        mode = resolve_import_mode("account_history", {})
        self.assertFalse(mode["create_linked_documents"])
        self.assertFalse(mode["post_coa_balance"])
        self.assertTrue(mode["local_only"])
        self.assertTrue(mode["freeze_register_balances"])

    @patch("core.import_services.supplier_transactions._parse_row")
    def test_supplier_preview_skips_payments_when_linked_off(self, mock_parse) -> None:
        mock_parse.return_value = {
            "action": "create",
            "tx_type": "bill_payment",
            "transaction_type": "Bill Payment (Cheque)",
            "warnings": [],
            "errors": [],
        }
        preview = supplier_transactions.preview_rows(
            [{"row": "1"}],
            ["Date"],
            {},
            {"create_linked_documents": False},
        )
        self.assertEqual(preview["parsed_rows"][0]["action"], "skip")
        self.assertTrue(any("linked documents" in w.lower() for w in preview["parsed_rows"][0]["warnings"]))

    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap", return_value={"register_rows": 0, "bills": 0, "bill_payments": 0, "bill_payment_lines": 0, "expenses": 0})
    @patch("core.import_services.supplier_transactions.apply_vendor_credits_fifo", return_value={"amount_applied": "0", "application_count": 0, "deposit_credits_closed": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.import_bill_payment_from_qb")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_supplier_commit_skips_bill_payment_when_linked_off(
        self, mock_supplier, mock_pay, mock_apply, mock_finalize, _mock_credits, _mock_purge
    ) -> None:
        mock_apply.return_value = (0, True)
        mock_finalize.return_value = 0
        mock_supplier.filter.return_value.first.return_value = SimpleNamespace(id=1)
        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn(
            [
                {
                    "action": "create",
                    "tx_type": "bill_payment",
                    "supplier_id": 1,
                    "txn_date": "2026-01-15",
                    "payment_account_id": 2,
                    "currency_id": 1,
                    "amount": "-100",
                    "idempotency_key": "QB-TEST",
                }
            ],
            {"create_linked_documents": False},
            user=SimpleNamespace(id=1),
        )
        mock_pay.assert_not_called()
        self.assertEqual(result["skipped"], 1)
        self.assertEqual(result["created"], 0)

    @patch("core.import_services.supplier_transactions.create_expense")
    @patch("core.import_services.supplier_transactions.Expense.objects")
    @patch("core.import_services.supplier_transactions._resolve_category_account")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_commit_expense_row_creates_expense(self, mock_supplier, mock_chart, mock_expense, mock_create_expense) -> None:
        supplier = SimpleNamespace(id=5, default_expense_category_id=None)
        mock_supplier.filter.return_value.first.return_value = supplier
        mock_chart.return_value = SimpleNamespace(id=99)
        mock_expense.filter.return_value.exists.return_value = False

        row = {
            "supplier_id": 5,
            "supplier_name": "Elgaafary Fly Travel",
            "idempotency_key": "QB-TEST-EXP",
            "txn_date": "2026-01-15",
            "amount": "-11500",
            "payment_account_id": 2,
            "currency_id": 1,
            "memo": "Flight tickets",
        }
        ok, reason = supplier_transactions._commit_expense_row(row, SimpleNamespace(id=1))
        self.assertTrue(ok, reason)
        self.assertEqual(reason, "")
        mock_create_expense.assert_called_once()
        payload = mock_create_expense.call_args[0][0]
        self.assertEqual(payload["supplier_id"], 5)
        self.assertIn("[QB:QB-TEST-EXP]", payload["memo"])

    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap", return_value={"register_rows": 0, "bills": 0, "bill_payments": 0, "bill_payment_lines": 0, "expenses": 0})
    @patch("core.import_services.supplier_transactions.apply_vendor_credits_fifo", return_value={"amount_applied": "0", "application_count": 0, "deposit_credits_closed": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.create_expense")
    @patch("core.import_services.supplier_transactions.Expense.objects")
    @patch("core.import_services.supplier_transactions._resolve_category_account")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_supplier_commit_creates_expense_when_linked_on(
        self,
        mock_supplier,
        mock_chart,
        mock_expense,
        mock_create_expense,
        mock_apply,
        mock_finalize,
        _mock_credits,
        _mock_purge,
    ) -> None:
        mock_apply.return_value = (0, True)
        mock_finalize.return_value = 0
        supplier = SimpleNamespace(id=5, default_expense_category_id=None)
        mock_supplier.filter.return_value.first.return_value = supplier
        mock_chart.return_value = SimpleNamespace(id=99)
        mock_expense.filter.return_value.exists.return_value = False

        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn(
            [
                {
                    "action": "create",
                    "tx_type": "expense",
                    "supplier_id": 5,
                    "supplier_name": "Elgaafary Fly Travel",
                    "txn_date": "2026-01-15",
                    "amount": "-11500",
                    "payment_account_id": 2,
                    "currency_id": 1,
                    "memo": "Flight tickets",
                    "idempotency_key": "QB-TEST-EXP",
                }
            ],
            {"create_linked_documents": True},
            user=SimpleNamespace(id=1),
        )
        mock_create_expense.assert_called_once()
        self.assertEqual(result["expenses"], 1)
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["errors"], 0)


class SupplierTransactionImportFixTests(SimpleTestCase):
    def test_normalize_amount_for_tx_type(self) -> None:
        self.assertEqual(supplier_transactions.normalize_amount_for_tx_type("bill", Decimal("-100")), Decimal("100"))
        self.assertEqual(
            supplier_transactions.normalize_amount_for_tx_type("bill_payment", Decimal("-100")), Decimal("100")
        )
        self.assertEqual(
            supplier_transactions.normalize_amount_for_tx_type("supplier_credit", Decimal("50")), Decimal("-50")
        )

    def test_pass_groups_separate_bill_and_payment_phases(self) -> None:
        bill_row = {"supplier_name": "A", "txn_date": "2026-01-15", "tx_type": "bill", "number": "99"}
        pay_row = {"supplier_name": "A", "txn_date": "2026-01-10", "tx_type": "bill_payment", "number": "1"}
        self.assertIn("bill", supplier_transactions._PASS1_TX_TYPES)
        self.assertIn("bill_payment", supplier_transactions._PASS2_TX_TYPES)
        self.assertNotIn("bill_payment", supplier_transactions._PASS1_TX_TYPES)

    @patch("core.import_services.supplier_transactions.resolve_split_account")
    @patch("core.models.BankAccount.objects")
    def test_resolve_category_account_avoids_opening_balance(self, mock_ba, mock_resolve) -> None:
        opening = SimpleNamespace(id=1, name="Opening Balance Equity", code="30000")
        expense = SimpleNamespace(id=2, name="Purchases", code="5100")
        mock_resolve.side_effect = [
            (opening, None),
            (expense, None),
        ]
        supplier = SimpleNamespace(default_expense_category_id=None)
        account = supplier_transactions._resolve_category_account(supplier)
        self.assertEqual(account.code, "5100")

    def test_resolve_row_currency_uses_supplier_for_plain_ap(self) -> None:
        supplier = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="USD"))
        code = supplier_transactions._resolve_row_currency_code(
            supplier,
            "bill",
            "21100 Accounts Payable (A/P)",
            None,
        )
        self.assertEqual(code, "USD")

    @patch("core.accounting_docs_services.create_vendor_credit_bill")
    @patch("core.accounting_docs_services.create_bill_payment")
    @patch("core.accounting_docs_services.BillPayment.objects")
    @patch("core.accounting_docs_services.Bill.objects")
    def test_import_bill_payment_skips_surplus_credit_when_disabled(
        self, mock_bill, mock_payment, mock_create_pay, mock_create_credit
    ) -> None:
        from core.accounting_docs_services import import_bill_payment_from_qb

        supplier = SimpleNamespace(id=1)
        mock_payment.filter.return_value.exists.return_value = False
        open_qs = Mock()
        open_qs.order_by.return_value.select_for_update.return_value = []
        mock_bill.filter.return_value = open_qs
        mock_bill.objects.filter.return_value.exists.return_value = False

        result = import_bill_payment_from_qb(
            supplier=supplier,
            payment_date=date(2026, 1, 15),
            signed_amount=Decimal("-500"),
            payment_account_id=2,
            currency_id=1,
            bill_no="1",
            memo="test",
            idempotency_key="QB-TEST-PAY",
            user=SimpleNamespace(id=1),
            allow_surplus_vendor_credit=False,
        )
        self.assertFalse(result["payment_created"])
        self.assertEqual(result["reason"], "no_open_bills")
        mock_create_credit.assert_not_called()
        mock_create_pay.assert_not_called()

    @patch("core.accounting_docs_services.create_bill_payment")
    @patch("core.accounting_docs_services.BillPayment.objects")
    @patch("core.accounting_docs_services._resolve_open_bill_for_payment", return_value=None)
    @patch("core.accounting_docs_services.Bill.objects")
    def test_import_bill_payment_allocates_same_currency_only(
        self, mock_bill, _mock_target, mock_payment, mock_create_pay
    ) -> None:
        from core.accounting_docs_services import import_bill_payment_from_qb

        supplier = SimpleNamespace(id=1)
        egp_bill = SimpleNamespace(id=5, balance_due=Decimal("200"), currency_id=1)
        mock_payment.filter.return_value.exists.return_value = False
        open_qs = Mock()
        open_qs.order_by.return_value.select_for_update.return_value = [egp_bill]
        mock_bill.filter.return_value = open_qs
        mock_create_pay.return_value = {"id": 99}

        result = import_bill_payment_from_qb(
            supplier=supplier,
            payment_date=date(2026, 1, 15),
            signed_amount=Decimal("-200"),
            payment_account_id=2,
            currency_id=1,
            bill_no="",
            memo="test",
            idempotency_key="QB-TEST-PAY-EGP",
            user=SimpleNamespace(id=1),
            allow_surplus_vendor_credit=False,
        )
        self.assertTrue(result["payment_created"])
        mock_create_pay.assert_called_once()
        call_lines = mock_create_pay.call_args[0][0]["lines"]
        self.assertEqual(call_lines[0]["bill_id"], 5)


class ZeroSkipSupplierImportTests(SimpleTestCase):
    def test_idempotency_keys_unique_for_same_date_amount_blank_number(self) -> None:
        txn_date = date(2026, 1, 15)
        amount = Decimal("1000.00")
        key_one = supplier_transactions._idempotency_key(
            "Sample Vendor",
            "bill",
            "",
            txn_date,
            amount,
            source_row=1,
            memo="Bill A",
        )
        key_two = supplier_transactions._idempotency_key(
            "Sample Vendor",
            "bill",
            "",
            txn_date,
            amount,
            source_row=2,
            memo="Bill B",
        )
        self.assertNotEqual(key_one, key_two)

    def test_load_supplier_report_rows_assigns_source_row(self) -> None:
        csv_text = supplier_transactions.template_csv()
        _headers, rows = supplier_transactions.load_supplier_report_rows(csv_text.encode("utf-8"))
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(rows[0]["__source_row__"], "1")
        self.assertEqual(rows[1]["__source_row__"], "2")

    @patch("core.import_services.supplier_transactions._parse_row")
    def test_preview_requires_clean_reset_only_for_db_duplicates(self, mock_parse) -> None:
        mock_parse.side_effect = [
            {
                "action": "create",
                "tx_type": "bill_payment",
                "transaction_type": "Bill Payment (Cheque)",
                "warnings": ["No open bills in database yet — payment will apply after bills from this import are created."],
                "errors": [],
                "skip_reason": None,
            },
            {
                "action": "skip",
                "tx_type": "bill",
                "transaction_type": "Bill",
                "warnings": ["Already in database (duplicate idempotency key)."],
                "errors": [],
                "skip_reason": "already_exists",
            },
        ]
        preview = supplier_transactions.preview_rows(
            [{"row": "1"}, {"row": "2"}],
            ["Date"],
            {},
            {"create_linked_documents": True},
        )
        health = preview["supplier_import_health"]
        self.assertEqual(health["duplicate_row_count"], 1)
        self.assertEqual(health["payment_at_risk_count"], 1)
        self.assertTrue(health["requires_clean_reset"])
        self.assertIn("will apply after bills", health["payment_at_risk_note"])

    @patch("core.import_services.supplier_transactions._parse_row")
    def test_preview_payment_at_risk_does_not_require_reset(self, mock_parse) -> None:
        mock_parse.return_value = {
            "action": "create",
            "tx_type": "bill_payment",
            "transaction_type": "Bill Payment (Cheque)",
            "warnings": ["No open bills in database yet — payment will apply after bills from this import are created."],
            "errors": [],
            "skip_reason": None,
        }
        preview = supplier_transactions.preview_rows(
            [{"row": "1"}],
            ["Date"],
            {},
            {"create_linked_documents": True},
        )
        health = preview["supplier_import_health"]
        self.assertEqual(health["duplicate_row_count"], 0)
        self.assertFalse(health["requires_clean_reset"])

    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap")
    @patch("core.import_services.supplier_transactions.apply_vendor_credits_fifo", return_value={"amount_applied": "0", "application_count": 0, "deposit_credits_closed": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    def test_commit_auto_purges_qb_ap_by_default(
        self, mock_apply, mock_finalize, _mock_credits, mock_purge
    ) -> None:
        mock_apply.return_value = (0, True)
        mock_finalize.return_value = 0
        mock_purge.return_value = {
            "register_rows": 1,
            "bills": 2,
            "bill_payments": 3,
            "bill_payment_lines": 4,
            "expenses": 5,
        }
        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn([], {}, user=SimpleNamespace(id=1))
        mock_purge.assert_called_once()
        self.assertEqual(result["commit_stats"]["purged_bills"], 2)
        self.assertEqual(result["commit_stats"]["purged_bill_payments"], 3)
        self.assertEqual(result["commit_stats"]["purged_expenses"], 5)

    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap", return_value={"register_rows": 0, "bills": 0, "bill_payments": 0, "bill_payment_lines": 0, "expenses": 0})
    @patch("core.import_services.supplier_transactions.apply_vendor_credits_fifo", return_value={"amount_applied": "0", "application_count": 0, "deposit_credits_closed": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.create_bill")
    @patch("core.import_services.supplier_transactions.Bill.objects")
    @patch("core.import_services.supplier_transactions._resolve_category_account")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_commit_creates_distinct_bills_for_colliding_rows(
        self,
        mock_supplier,
        mock_chart,
        mock_bill,
        mock_create_bill,
        mock_apply,
        mock_finalize,
        _mock_credits,
        _mock_purge,
    ) -> None:
        mock_apply.return_value = (0, True)
        mock_finalize.return_value = 0
        supplier = SimpleNamespace(id=550, default_expense_category_id=None, payment_term_id=None)
        mock_supplier.filter.return_value.first.return_value = supplier
        mock_supplier.get.return_value = supplier
        mock_chart.return_value = SimpleNamespace(id=99)
        mock_bill.filter.return_value.exists.return_value = False
        txn_date = date(2026, 1, 15)
        amount = Decimal("1000.00")
        rows = [
            {
                "action": "create",
                "tx_type": "bill",
                "supplier_id": 550,
                "supplier_name": "Sample Vendor",
                "txn_date": txn_date.isoformat(),
                "amount": str(amount),
                "currency_id": 1,
                "source_row": 1,
                "memo": "Bill A",
                "idempotency_key": supplier_transactions._idempotency_key(
                    "Sample Vendor", "bill", "", txn_date, amount, source_row=1, memo="Bill A"
                ),
            },
            {
                "action": "create",
                "tx_type": "bill",
                "supplier_id": 550,
                "supplier_name": "Sample Vendor",
                "txn_date": txn_date.isoformat(),
                "amount": str(amount),
                "currency_id": 1,
                "source_row": 2,
                "memo": "Bill B",
                "idempotency_key": supplier_transactions._idempotency_key(
                    "Sample Vendor", "bill", "", txn_date, amount, source_row=2, memo="Bill B"
                ),
            },
        ]
        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn(rows, {"create_linked_documents": True}, user=SimpleNamespace(id=1))
        self.assertEqual(result["bills"], 2)
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["commit_stats"]["bills_skipped_duplicate"], 0)
        self.assertEqual(mock_create_bill.call_count, 2)


class PaymentApplyImportTests(SimpleTestCase):
    @patch("core.import_services.supplier_transactions._already_imported", return_value=False)
    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap", return_value={"register_rows": 0, "bills": 0, "bill_payments": 0, "bill_payment_lines": 0, "expenses": 0})
    @patch("core.import_services.supplier_transactions.apply_vendor_credits_fifo", return_value={"amount_applied": "0", "application_count": 0, "deposit_credits_closed": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.import_bill_payment_from_qb")
    @patch("core.import_services.supplier_transactions._commit_bill_row", return_value=1001)
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_chronological_commit_applies_payment_after_bill_in_csv_order(
        self,
        mock_supplier,
        mock_bill,
        mock_pay,
        mock_apply,
        mock_finalize,
        _mock_credits,
        _mock_purge,
        _mock_already,
    ) -> None:
        mock_apply.return_value = (0, True)
        mock_finalize.return_value = 0
        supplier = SimpleNamespace(id=1, display_name="Vendor A")
        mock_supplier.filter.return_value.first.return_value = supplier
        mock_pay.return_value = {"payment_created": True}

        rows = [
            {
                "action": "create",
                "tx_type": "bill",
                "supplier_id": 1,
                "supplier_name": "Vendor A",
                "source_row": 1,
                "txn_date": "2026-01-10",
                "amount": "1000",
                "currency_id": 1,
            },
            {
                "action": "create",
                "tx_type": "bill_payment",
                "supplier_id": 1,
                "supplier_name": "Vendor A",
                "source_row": 2,
                "txn_date": "2026-01-15",
                "amount": "-1000",
                "currency_id": 1,
                "payment_account_id": 2,
                "idempotency_key": "QB-PAY-1",
            },
        ]
        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn(rows, {"create_linked_documents": True}, user=SimpleNamespace(id=1))

        self.assertEqual(result["bills"], 1)
        self.assertEqual(result["bill_payments"], 1)
        mock_bill.assert_called_once()
        mock_pay.assert_called_once()
        pay_kwargs = mock_pay.call_args.kwargs
        self.assertTrue(pay_kwargs.get("import_mode"))

    @patch("core.import_services.supplier_transactions._already_imported", return_value=False)
    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap", return_value={"register_rows": 0, "bills": 0, "bill_payments": 0, "bill_payment_lines": 0, "expenses": 0})
    @patch("core.import_services.supplier_transactions.apply_vendor_credits_fifo", return_value={"amount_applied": "0", "application_count": 0, "deposit_credits_closed": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.import_bill_payment_from_qb")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    @patch("core.models.Currency.objects")
    def test_unapplied_payments_tracked_when_no_open_bills(
        self,
        mock_currency,
        mock_supplier,
        mock_pay,
        mock_apply,
        mock_finalize,
        _mock_credits,
        _mock_purge,
        _mock_already,
    ) -> None:
        mock_apply.return_value = (0, True)
        mock_finalize.return_value = 0
        supplier = SimpleNamespace(id=570, display_name="Heavy Pay Vendor")
        mock_supplier.filter.return_value.first.return_value = supplier
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(code="USD")
        mock_pay.return_value = {
            "payment_created": False,
            "reason": "no_open_bills",
            "surplus_skipped": "749000.00",
            "deferred": True,
        }

        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn(
            [
                {
                    "action": "create",
                    "tx_type": "bill_payment",
                    "supplier_id": 570,
                    "supplier_name": "Heavy Pay Vendor",
                    "source_row": 99,
                    "txn_date": "2026-01-20",
                    "amount": "-749000",
                    "currency_id": 2,
                    "payment_account_id": 3,
                    "idempotency_key": "QB-PAY-570",
                }
            ],
            {"create_linked_documents": True},
            user=SimpleNamespace(id=1),
        )

        self.assertEqual(result["commit_stats"]["payments_skipped_no_bills"], 0)
        self.assertEqual(result["commit_stats"]["fixable_payment_skips"], 0)
        self.assertEqual(len(result["commit_stats"]["unapplied_payments"]), 1)
        self.assertEqual(result["commit_stats"]["unapplied_payments"][0]["amount"], "749000.00")
        self.assertTrue(result["commit_stats"]["unapplied_payments"][0].get("orphan"))

    @patch("core.import_services.account_resolve.resolve_bank_in_supplier_currency")
    @patch("core.accounting_docs_services._open_bills_for_payment")
    @patch("core.accounting_docs_services.create_bill_payment")
    @patch("core.accounting_docs_services.BillPayment.objects")
    @patch("core.accounting_docs_services.Bill.objects")
    def test_import_payment_currency_fallback_uses_supplier_currency(
        self,
        mock_bill,
        mock_payment,
        mock_create_pay,
        mock_open_bills,
        mock_resolve_bank,
    ) -> None:
        from core.accounting_docs_services import import_bill_payment_from_qb

        supplier = SimpleNamespace(id=1, currency_id=2)
        usd_bill = SimpleNamespace(id=10, balance_due=Decimal("500"), currency_id=2)
        mock_payment.filter.return_value.exists.return_value = False
        mock_exists = Mock()
        mock_exists.exists.return_value = True
        mock_bill.filter.return_value = mock_exists
        mock_open_bills.side_effect = [[], [usd_bill]]
        mock_resolve_bank.return_value = SimpleNamespace(id=99)
        mock_create_pay.return_value = {"id": 1}

        result = import_bill_payment_from_qb(
            supplier=supplier,
            payment_date=date(2026, 1, 15),
            signed_amount=Decimal("-500"),
            payment_account_id=5,
            currency_id=1,
            bill_no="",
            memo="test",
            idempotency_key="QB-FX-PAY",
            user=SimpleNamespace(id=1),
            allow_surplus_vendor_credit=False,
            import_mode=True,
            payment_account_label="11101 Cash on hand EGP",
        )

        self.assertTrue(result["payment_created"])
        self.assertTrue(result["currency_fallback_used"])
        self.assertEqual(mock_open_bills.call_count, 2)
        mock_create_pay.assert_called_once()

    def test_open_bills_for_payment_excludes_future_bill_dates(self) -> None:
        from datetime import date
        from unittest.mock import MagicMock, patch

        from core.accounting_docs_services import _open_bills_for_payment
        from core.models import Bill

        future_bill = MagicMock(
            spec=Bill,
            id=1,
            bill_date=date(2026, 4, 20),
            balance_due=Decimal("4650000"),
        )
        past_bill = MagicMock(
            spec=Bill,
            id=2,
            bill_date=date(2025, 1, 15),
            balance_due=Decimal("400000"),
        )
        with patch("core.accounting_docs_services.Bill.objects") as mock_bill:
            mock_qs = MagicMock()
            mock_qs.order_by.return_value = mock_qs
            mock_qs.select_for_update.return_value = [future_bill, past_bill]
            mock_bill.filter.return_value = mock_qs
            result = _open_bills_for_payment(
                supplier_id=970,
                currency_id=1,
                bill_ref="",
                payment_date=date(2025, 2, 9),
            )
        self.assertEqual([bill.id for bill in result], [2])


class GlBackfillPaymentRepairTests(TestCase):
    def test_plan_anachronistic_gl_payment_repair(self) -> None:
        from core.gl_backfill_repair_services import plan_anachronistic_gl_payment_repair

        result = plan_anachronistic_gl_payment_repair()
        self.assertIn("lines_to_remove", result)
        self.assertIn("samples", result)


class PaymentDeferralImportTests(SimpleTestCase):
    @patch("core.import_services.supplier_transactions._already_imported", return_value=False)
    @patch("core.import_services.qb_ap_purge.purge_qb_supplier_ap", return_value={"register_rows": 0, "bills": 0, "bill_payments": 0, "bill_payment_lines": 0, "expenses": 0})
    @patch("core.import_services.supplier_transactions.apply_vendor_credits_fifo", return_value={"amount_applied": "0", "application_count": 0, "deposit_credits_closed": 0})
    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_deferred_bill_payment_from_qb")
    @patch("core.import_services.supplier_transactions.import_bill_payment_from_qb")
    @patch("core.import_services.supplier_transactions._commit_bill_row", return_value=1001)
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_payment_before_bill_deferred_then_applied(
        self,
        mock_supplier,
        mock_bill,
        mock_pay,
        mock_deferred,
        mock_apply,
        mock_finalize,
        _mock_credits,
        _mock_purge,
        _mock_already,
    ) -> None:
        mock_apply.return_value = (0, True)
        mock_finalize.return_value = 0
        supplier = SimpleNamespace(id=42, display_name="Fairmont Nile City Cairo")
        mock_supplier.filter.return_value.first.return_value = supplier
        mock_pay.return_value = {
            "payment_created": False,
            "reason": "no_open_bills",
            "deferred": True,
            "surplus_skipped": "76800.00",
        }
        mock_deferred.return_value = {"payment_created": True}

        rows = [
            {
                "action": "create",
                "tx_type": "bill_payment",
                "supplier_id": 42,
                "supplier_name": "Fairmont Nile City Cairo",
                "source_row": 89,
                "txn_date": "2026-01-05",
                "amount": "-76800",
                "currency_id": 2,
                "payment_account_id": 3,
                "idempotency_key": "QB-FM-PAY",
                "number": "100",
                "memo": "Fairmont payment",
            },
            {
                "action": "create",
                "tx_type": "bill",
                "supplier_id": 42,
                "supplier_name": "Fairmont Nile City Cairo",
                "source_row": 90,
                "txn_date": "2026-01-05",
                "amount": "76800",
                "currency_id": 2,
            },
        ]
        commit_fn = getattr(supplier_transactions.commit_rows, "__wrapped__", supplier_transactions.commit_rows)
        result = commit_fn(rows, {"create_linked_documents": True}, user=SimpleNamespace(id=1))

        self.assertEqual(result["bills"], 1)
        self.assertEqual(result["bill_payments"], 1)
        self.assertEqual(result["commit_stats"]["payments_deferred_applied"], 1)
        self.assertEqual(result["commit_stats"]["fixable_payment_skips"], 0)
        self.assertEqual(result["commit_stats"]["payments_skipped_no_bills"], 0)
        mock_pay.assert_called_once()
        mock_deferred.assert_called_once()
        self.assertEqual(mock_deferred.call_args.kwargs.get("target_bill_id"), 1001)
        mock_bill.assert_called_once()

    def test_csv_simulator_fairmont_payment_before_bill_open_zero(self) -> None:
        from core.import_services.csv_ap_simulator import simulate_supplier_ap_from_rows

        rows = [
            {
                "supplier_name": "Fairmont Nile City Cairo",
                "tx_type": "bill_payment",
                "amount": "-76800",
                "source_row": 89,
                "currency_code": "USD",
                "action": "create",
            },
            {
                "supplier_name": "Fairmont Nile City Cairo",
                "tx_type": "bill",
                "amount": "76800",
                "source_row": 90,
                "currency_code": "USD",
                "action": "create",
            },
        ]
        result = simulate_supplier_ap_from_rows(rows, rates_by_code={"USD": Decimal("50"), "EGP": Decimal("1")})
        fairmont = next(v for v in result["vendors"] if "Fairmont" in v["supplier_name"])
        self.assertEqual(fairmont["expected_open_native"], "0.00")
        self.assertEqual(result["payments_deferred_applied"], 1)

    def test_csv_simulator_upscale_open_bills_only(self) -> None:
        from core.import_services.csv_ap_simulator import simulate_supplier_ap_from_rows

        rows = [
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "930000",
                "source_row": 492,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "930000",
                "source_row": 493,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "930000",
                "source_row": 494,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "930000",
                "source_row": 495,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "930000",
                "source_row": 496,
                "currency_code": "EGP",
                "action": "create",
            },
        ]
        result = simulate_supplier_ap_from_rows(rows, rates_by_code={"EGP": Decimal("1")})
        upscale = next(v for v in result["vendors"] if v["supplier_name"] == "up scale")
        self.assertEqual(upscale["expected_open_native"], "4650000.00")
        self.assertEqual(upscale["unapplied_orphan_count"], 0)

    def test_csv_simulator_orphan_payments_flush_at_supplier_end(self) -> None:
        from core.import_services.csv_ap_simulator import simulate_supplier_ap_from_rows

        rows = [
            {
                "supplier_name": "up scale",
                "tx_type": "bill_payment",
                "amount": "-100000",
                "source_row": 1,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill_payment",
                "amount": "-200000",
                "source_row": 2,
                "currency_code": "EGP",
                "action": "create",
            },
        ]
        result = simulate_supplier_ap_from_rows(rows, rates_by_code={"EGP": Decimal("1")})
        upscale = next(v for v in result["vendors"] if v["supplier_name"] == "up scale")
        self.assertEqual(upscale["expected_open_native"], "0.00")
        self.assertEqual(upscale["unapplied_orphan_count"], 2)

    def test_csv_simulator_upscale_deferred_payments_do_not_wipe_closing_bills(self) -> None:
        from core.import_services.csv_ap_simulator import simulate_supplier_ap_from_rows

        rows = [
            {
                "supplier_name": "up scale",
                "tx_type": "bill_payment",
                "amount": "-600000",
                "source_row": 489,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill_payment",
                "amount": "-200000",
                "source_row": 490,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "2400000",
                "source_row": 492,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "500000",
                "source_row": 493,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "750000",
                "source_row": 494,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "500000",
                "source_row": 495,
                "currency_code": "EGP",
                "action": "create",
            },
            {
                "supplier_name": "up scale",
                "tx_type": "bill",
                "amount": "500000",
                "source_row": 496,
                "currency_code": "EGP",
                "action": "create",
            },
        ]
        result = simulate_supplier_ap_from_rows(rows, rates_by_code={"EGP": Decimal("1")})
        upscale = next(v for v in result["vendors"] if v["supplier_name"] == "up scale")
        self.assertEqual(upscale["expected_open_native"], "4650000.00")
        self.assertEqual(upscale["unapplied_orphan_count"], 2)
        self.assertEqual(result["payments_deferred_applied"], 0)

    def test_csv_simulator_four_season_partial_open_balance(self) -> None:
        from core.import_services.csv_ap_simulator import simulate_supplier_ap_from_rows

        rows = [
            {
                "supplier_name": "FOUR SEASOIN USD",
                "tx_type": "bill",
                "amount": "27124.20",
                "source_row": 1,
                "currency_code": "USD",
                "action": "create",
            },
            {
                "supplier_name": "FOUR SEASOIN USD",
                "tx_type": "bill_payment",
                "amount": "-27000",
                "source_row": 2,
                "currency_code": "USD",
                "action": "create",
            },
            {
                "supplier_name": "FOUR SEASOIN USD",
                "tx_type": "bill",
                "amount": "2009.20",
                "source_row": 3,
                "currency_code": "USD",
                "action": "create",
            },
            {
                "supplier_name": "FOUR SEASOIN USD",
                "tx_type": "bill_payment",
                "amount": "-2000",
                "source_row": 4,
                "currency_code": "USD",
                "action": "create",
            },
        ]
        result = simulate_supplier_ap_from_rows(rows, rates_by_code={"USD": Decimal("52"), "EGP": Decimal("1")})
        vendor = next(v for v in result["vendors"] if v["supplier_name"] == "FOUR SEASOIN USD")
        self.assertEqual(vendor["expected_open_native"], "133.40")


class TransferPreviewStrictTests(SimpleTestCase):
    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_transfer_preview_error_when_split_empty(
        self, mock_default, mock_resolve, mock_split, mock_register, _mock_dup
    ) -> None:
        bank = SimpleNamespace(
            id=7,
            code="11107",
            name="Units Rental",
            starting_balance=Decimal("0"),
            account_type="cash_and_equivalents",
        )
        mock_default.return_value = bank
        mock_resolve.return_value = bank
        mock_split.return_value = (None, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        rows = [
            {
                "Date": "2026-01-10",
                "Transaction Type": "Transfer",
                "Amount": "23000.00",
                "Split": "",
            }
        ]
        headers = ["Date", "Transaction Type", "Amount", "Split"]
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {"bank_account_id": 7, "create_linked_documents": True},
        )
        parsed = preview["parsed_rows"][0]
        self.assertEqual(parsed["action"], "create")
        self.assertEqual(parsed["target_document"], "register_only")

    @patch("core.import_services.gl_transaction_router.find_gl_import_match", return_value=None)
    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_transfer_preview_journal_when_split_not_bank(
        self, mock_default, mock_resolve, mock_split, mock_register, _mock_dup, _mock_match
    ) -> None:
        bank = SimpleNamespace(
            id=7,
            code="11107",
            name="Units Rental",
            starting_balance=Decimal("0"),
            account_type="cash_and_equivalents",
        )
        equity = SimpleNamespace(
            id=99,
            code="30000",
            name="Opening Balance Equity",
            account_type="equity",
        )
        mock_default.return_value = bank
        mock_resolve.return_value = bank
        mock_split.return_value = (equity, None)
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False

        rows = [
            {
                "Date": "2026-01-10",
                "Transaction Type": "Transfer",
                "Amount": "11000.00",
                "Split": "30000 Opening Balance Equity",
            }
        ]
        headers = ["Date", "Transaction Type", "Amount", "Split"]
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {"create_linked_documents": True, "bank_account_id": 7, "skip_duplicates": False},
        )
        parsed = preview["parsed_rows"][0]
        self.assertEqual(parsed["action"], "create")
        self.assertEqual(parsed["target_document"], "journal_entry")
        self.assertTrue(any("Journal Entry" in parsed.get("linked_summary", "") for _ in [1]))


class GlRowSplitResolveTests(SimpleTestCase):
    @patch("core.import_services.gl_transaction_router.BankAccount.objects")
    def test_resolve_row_split_prefers_split_account_id(self, mock_bank) -> None:
        from core.import_services.gl_transaction_router import _resolve_row_split

        account = SimpleNamespace(id=12, code="11102", account_type="cash_and_equivalents")
        mock_bank.filter.return_value.first.return_value = account
        resolved, _ = _resolve_row_split({"split_account_id": 12, "split_account_raw": ""})
        self.assertIs(resolved, account)


class GlUpsertFingerprintTests(SimpleTestCase):
    databases = {"default"}

    def test_payment_fingerprint_differs_by_customer_name(self) -> None:
        from core.import_services.gl_transaction_router import build_gl_row_fingerprint

        base = {
            "bank_code": "11107",
            "entry_date": "2025-10-01",
            "tx_type": "Payment",
            "number": "",
            "amount": "1500.00",
            "side": "debit",
            "memo": "booking",
            "split_account_raw": "13100 Accounts Receivable  EGP",
        }
        key_a = build_gl_row_fingerprint(**base, entry_name="Cash customer EGP:Unit 5")
        key_b = build_gl_row_fingerprint(**base, entry_name="Cash customer EGP:Unit 6")
        self.assertNotEqual(key_a, key_b)

    def test_legacy_key_collides_without_name(self) -> None:
        from core.import_services.gl_transaction_router import (
            build_gl_row_fingerprint,
            build_legacy_idempotency_key,
        )

        legacy = build_legacy_idempotency_key(
            bank_code="11107",
            entry_date="2025-10-01",
            tx_type="Payment",
            number="",
            amount="1500.00",
            side="debit",
        )
        full_a = build_gl_row_fingerprint(
            bank_code="11107",
            entry_date="2025-10-01",
            tx_type="Payment",
            number="",
            amount="1500.00",
            side="debit",
            entry_name="Cash customer EGP:Unit 5",
            memo="a",
            split_account_raw="AR",
        )
        full_b = build_gl_row_fingerprint(
            bank_code="11107",
            entry_date="2025-10-01",
            tx_type="Payment",
            number="",
            amount="1500.00",
            side="debit",
            entry_name="Cash customer EGP:Unit 6",
            memo="b",
            split_account_raw="AR",
        )
        self.assertEqual(legacy, build_legacy_idempotency_key(
            bank_code="11107",
            entry_date="2025-10-01",
            tx_type="Payment",
            number="",
            amount="1500.00",
            side="debit",
        ))
        self.assertNotEqual(full_a, full_b)
        self.assertNotEqual(full_a, legacy)

    def test_fingerprint_stable_for_identical_rows(self) -> None:
        from core.import_services.gl_transaction_router import build_gl_row_fingerprint

        kwargs = {
            "bank_code": "21100",
            "entry_date": "2025-06-01",
            "tx_type": "Bill",
            "number": "B-1",
            "amount": "1000.00",
            "side": "credit",
            "entry_name": "Vendor ABC",
            "memo": "test",
            "split_account_raw": "51100",
        }
        self.assertEqual(build_gl_row_fingerprint(**kwargs), build_gl_row_fingerprint(**kwargs))

    @patch("core.import_services.gl_transaction_router.find_gl_import_match")
    def test_preview_route_update_when_exact_match(self, mock_match) -> None:
        from core.import_services.gl_transaction_router import GlImportMatch, preview_route

        mock_match.return_value = GlImportMatch(
            key="QB-GL-test",
            match_kind="exact",
            document_type="invoice_payment",
            document_id=42,
        )
        meta = preview_route(
            {
                "transaction_type": "Payment",
                "bank_account_code": "11107",
                "entry_date": "2025-10-01",
                "amount": "1500.00",
                "side": "debit",
                "num": "",
                "entry_name": "Cash customer EGP:Unit 5",
                "memo": "booking",
            },
            update_existing=True,
            skip_duplicates=False,
        )
        self.assertEqual(meta["match_action"], "update")
        self.assertEqual(meta["target_document"], "invoice_payment")

    @patch("core.import_services.account_history.prefetch_gl_import_duplicate_keys", return_value=frozenset())
    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.bank_services")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.gl_transaction_router.find_gl_import_match")
    def test_preview_two_payments_same_amount_both_create(
        self, mock_find, mock_resolve, mock_register, mock_bank_services, mock_split, _mock_dup, _mock_prefetch
    ) -> None:
        mock_find.return_value = None
        mock_split.return_value = (SimpleNamespace(id=99, code="13100"), None)
        bank = SimpleNamespace(
            id=7,
            code="11107",
            name="Units Rental Revenues",
            starting_balance=Decimal("0"),
            account_type="cash_and_equivalents",
            receptionist_register=False,
        )
        mock_resolve.return_value = bank
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_bank_services.compute_account_balance.return_value = Decimal("0")

        rows = [
            {
                "__section_account__": "11107 Units Rental Revenues",
                "Transaction date": "2025-10-01",
                "Transaction type": "Payment",
                "Name": "Cash customer EGP:Unit 5",
                "Memo/Description": "Unit 5 booking",
                "Split": "13100 Accounts Receivable  EGP",
                "Amount": "1500.00",
                "Balance": "1500.00",
            },
            {
                "__section_account__": "11107 Units Rental Revenues",
                "Transaction date": "2025-10-01",
                "Transaction type": "Payment",
                "Name": "Cash customer EGP:Unit 6",
                "Memo/Description": "Unit 6 booking",
                "Split": "13100 Accounts Receivable  EGP",
                "Amount": "1500.00",
                "Balance": "3000.00",
            },
        ]
        headers = [
            "Transaction date",
            "Transaction type",
            "Name",
            "Memo/Description",
            "Split",
            "Amount",
            "Balance",
        ]
        mapping = account_history.suggested_mapping(headers)
        mapping["section_account"] = "__section_account__"
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {
                "import_filename": "SkyLine Tours_General LedgerOctober 2025.csv",
                "update_coa_balances": False,
                "update_existing": True,
                "skip_duplicates": False,
            },
        )
        actions = [row["action"] for row in preview["parsed_rows"]]
        self.assertEqual(actions, ["create", "create"])
        self.assertEqual(preview["summary"]["create"], 2)

    @patch("core.import_services.account_history.prefetch_gl_import_duplicate_keys")
    @patch("core.import_services.account_history.find_gl_import_match", return_value=None)
    @patch("core.import_services.account_history.BankAccount.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.bank_services")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_preview_register_scoped_skips_gl_duplicate_prefetch(
        self,
        mock_resolve,
        _mock_register,
        mock_bank_services,
        mock_split,
        mock_bank_account_objects,
        _mock_find_match,
        mock_prefetch,
    ) -> None:
        mock_split.return_value = (SimpleNamespace(id=99, code="13100"), None)
        bank = SimpleNamespace(
            id=7,
            code="11107",
            name="Units Rental Revenues",
            starting_balance=Decimal("0"),
            account_type="cash_and_equivalents",
            receptionist_register=False,
        )
        mock_resolve.return_value = bank
        mock_bank_account_objects.filter.return_value.first.return_value = bank
        mock_bank_services.compute_account_balance.return_value = Decimal("0")

        rows = [
            {
                "__section_account__": "11107 Units Rental Revenues",
                "Transaction date": "2025-10-01",
                "Transaction type": "Payment",
                "Name": "Cash customer EGP:Unit 5",
                "Memo/Description": "Unit 5 booking",
                "Split": "13100 Accounts Receivable  EGP",
                "Amount": "1500.00",
                "Balance": "1500.00",
            },
        ]
        headers = [
            "Transaction date",
            "Transaction type",
            "Name",
            "Memo/Description",
            "Split",
            "Amount",
            "Balance",
        ]
        mapping = account_history.suggested_mapping(headers)
        mapping["section_account"] = "__section_account__"

        account_history.preview_rows(
            rows,
            headers,
            mapping,
            {
                "import_filename": "SkyLine Tours_General LedgerOctober 2025.csv",
                "update_coa_balances": False,
                "create_linked_documents": True,
                "update_existing": True,
                "bank_account_id": 7,
            },
        )
        mock_prefetch.assert_not_called()

    @patch("core.import_services.account_history.prefetch_gl_import_duplicate_keys", return_value=frozenset())
    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.bank_services")
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.gl_transaction_router.find_gl_import_match")
    def test_beginning_balance_seeds_running_balance(
        self, mock_find, mock_resolve, mock_register, mock_bank_services, mock_split, _mock_dup, _mock_prefetch
    ) -> None:
        mock_find.return_value = None
        mock_split.return_value = (SimpleNamespace(id=99, code="13100"), None)
        bank = SimpleNamespace(
            id=7,
            code="11107",
            name="Units Rental Revenues",
            starting_balance=Decimal("7500000"),
            account_type="cash_and_equivalents",
            receptionist_register=False,
        )
        mock_resolve.return_value = bank
        filtered = mock_register.filter.return_value
        filtered.filter.return_value = filtered
        filtered.exists.return_value = False
        mock_bank_services.compute_account_balance.return_value = Decimal("0")

        rows = [
            {
                "__section_account__": "11107 Units Rental Revenues",
                "Transaction date": "",
                "Transaction type": "Beginning Balance",
                "Amount": "",
                "Balance": "1398268.40",
            },
            {
                "__section_account__": "11107 Units Rental Revenues",
                "Transaction date": "2025-10-01",
                "Transaction type": "Payment",
                "Name": "Cash customer EGP:Unit 2",
                "Memo/Description": "booking",
                "Split": "13100 Accounts Receivable  EGP",
                "Amount": "900.00",
                "Balance": "1399168.40",
            },
        ]
        headers = ["Transaction date", "Transaction type", "Name", "Memo/Description", "Split", "Amount", "Balance"]
        mapping = account_history.suggested_mapping(headers)
        mapping["section_account"] = "__section_account__"
        preview = account_history.preview_rows(
            rows,
            headers,
            mapping,
            {
                "import_filename": "SkyLine Tours_General LedgerOctober 2025.csv",
                "update_coa_balances": False,
            },
        )
        payment_row = preview["parsed_rows"][1]
        self.assertNotIn(
            "differs from QuickBooks balance",
            " ".join(payment_row.get("warnings") or []),
        )
        self.assertEqual(payment_row.get("computed_running_balance"), "1399168.40")


class GlBackfillPathTests(SimpleTestCase):
    databases = {"default"}

    def test_resolve_includes_2026_monthly_with_jan_june2025_combined(self) -> None:
        from core.import_services.gl_backfill import resolve_gl_csv_paths

        csv_dir = FIXTURES / "gl_backfill_paths"
        csv_dir.mkdir(parents=True, exist_ok=True)
        combined = csv_dir / "SkyLine Tours_General Ledger_Jan-June2025.csv"
        monthly_2026 = csv_dir / "SkyLine Tours_General LedgerJAN2026.csv"
        monthly_2025 = csv_dir / "SkyLine Tours_General LedgerJAN2025.csv"
        march_typo = csv_dir / "SkyLine Tours_General LedgerMARCH.2026csv"
        july = csv_dir / "SkyLine Tours_General Ledger_July-August-2025.csv"
        for path in (combined, monthly_2026, monthly_2025, march_typo, july):
            path.write_text("Date,Type\n", encoding="utf-8")
        try:
            paths = resolve_gl_csv_paths(csv_dir)
            names = [path.name for path in paths]
            self.assertIn(combined.name, names)
            self.assertIn(july.name, names)
            self.assertIn(monthly_2026.name, names)
            self.assertIn(march_typo.name, names)
            self.assertNotIn(monthly_2025.name, names)
        finally:
            for path in (combined, monthly_2026, monthly_2025, march_typo, july):
                path.unlink(missing_ok=True)

    def test_monthly_file_year_month_parses_march_typo_extension(self) -> None:
        from core.import_services.gl_backfill import _monthly_file_year_month

        period = _monthly_file_year_month("SkyLine Tours_General LedgerMARCH.2026csv")
        self.assertEqual(period, (2026, 3))

    def test_resolve_tabular_extension_accepts_typo_csv_names(self) -> None:
        self.assertEqual(resolve_tabular_extension("SkyLine Tours_General LedgerMARCH.2026csv"), "csv")
        self.assertEqual(resolve_tabular_extension("SkyLine Tours_General LedgerMARCH2026.csv"), "csv")

    def test_load_tabular_rows_accepts_march_typo_csv_filename(self) -> None:
        raw = (FIXTURES / "sample_general_ledger_qb_sections.csv").read_bytes()
        headers, rows = load_tabular_rows(
            raw,
            "SkyLine Tours_General LedgerMARCH.2026csv",
            entity="account_history",
        )
        self.assertTrue(any("Transaction date" in (header or "") for header in headers))
        self.assertGreater(len(rows), 0)

    def test_backfill_sort_key_orders_bills_before_payments(self) -> None:
        from core.import_services.gl_backfill import _backfill_sort_key

        rows = [
            {"entry_date": "2025-01-01", "_target": "bill_payment", "num": "1"},
            {"entry_date": "2025-01-01", "_target": "bill", "num": "2"},
        ]
        rows.sort(key=_backfill_sort_key)
        self.assertEqual(rows[0]["_target"], "bill")
        self.assertEqual(rows[1]["_target"], "bill_payment")

    @patch("core.import_services.gl_backfill.transaction.atomic")
    @patch("core.import_services.gl_backfill.route_gl_row")
    @patch("core.import_services.gl_backfill._scan_gl_ap_candidates")
    @patch("core.import_services.gl_backfill.prefetch_gl_import_keys_by_type")
    def test_confirm_wraps_route_in_atomic(self, mock_keys, mock_scan, mock_route, mock_atomic) -> None:
        from contextlib import contextmanager

        from core.import_services.gl_backfill import backfill_gl_ap_documents
        from core.import_services.gl_transaction_router import RouteResult

        @contextmanager
        def _fake_atomic():
            yield

        mock_atomic.side_effect = _fake_atomic
        mock_keys.return_value = {"bill": frozenset(), "bill_payment": frozenset()}
        mock_scan.return_value = (
            [
                {
                    "idempotency_key": "k1",
                    "_target": "bill_payment",
                    "entry_date": "2025-01-01",
                    "entry_name": "Vendor",
                }
            ],
            SimpleNamespace(total=1, bills=0, bill_payments=1),
            None,
        )
        mock_route.return_value = RouteResult(status="created", document_type="bill_payment", document_id=1)

        stats = backfill_gl_ap_documents([Path("dummy.csv")], SimpleNamespace(id=1), confirm=True)
        mock_atomic.assert_called()
        self.assertEqual(stats["bill_payments_created"], 1)


class GlBackfillSupplierResolveTests(TestCase):
    def test_ap_backfill_scan_skips_full_preview_list(self) -> None:
        """ap_backfill_scan should not build duplicate full-file preview rows."""
        raw = (FIXTURES / "sample_general_ledger_qb_sections.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "General Ledger.csv", entity="account_history")
        mapping = account_history.suggested_mapping(headers)
        options = {
            "create_linked_documents": True,
            "import_ap_sections": True,
            "bank_sections_only": True,
            "skip_duplicates": False,
            "update_existing": False,
            "update_coa_balances": False,
            "is_general_ledger": True,
            "ap_backfill_scan": True,
            "gl_known_keys": frozenset(),
        }
        preview = account_history.preview_rows(rows, headers, mapping, options)
        self.assertTrue(preview.get("ap_backfill_scan"))
        parsed = preview.get("parsed_rows") or []
        self.assertLess(len(parsed), len(rows))
        for row in parsed:
            self.assertIn(row.get("target_document"), {"bill", "bill_payment"})

    @patch("core.import_services.gl_backfill.gc.collect")
    @patch("core.import_services.gl_backfill.preview_rows")
    @patch("core.import_services.gl_backfill.load_tabular_rows")
    def test_scan_frees_preview_per_file(self, mock_load, mock_preview, mock_gc) -> None:
        import tempfile

        from core.import_services.gl_backfill import _scan_gl_ap_candidates

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "a.csv"
            csv_path.write_bytes(b"Date\n")
            mock_load.return_value = (["Date"], [{"Date": "1/1/2025"}])
            mock_preview.return_value = {
                "ap_backfill_scan": True,
                "parsed_rows": [
                    {
                        "target_document": "bill",
                        "action": "create",
                        "errors": [],
                        "entry_date": "2025-01-01",
                        "idempotency_key": "k1",
                    }
                ],
            }
            paths = [csv_path, csv_path]
            _, tally, _ = _scan_gl_ap_candidates(paths, {"bill": frozenset(), "bill_payment": frozenset()})
            self.assertEqual(mock_preview.call_count, 2)
            self.assertGreaterEqual(mock_gc.call_count, 2)
            self.assertEqual(tally.total, 2)

    def test_resolve_supplier_up_scale_matches_upscale(self) -> None:
        from core.import_services.gl_transaction_router import _alphanumeric_fold, resolve_supplier
        from core.models import Currency, Supplier

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={
                "name": "Egyptian Pound",
                "conversion_rate_to_egp": "1",
                "is_fixed": True,
            },
        )
        supplier, _ = Supplier.objects.get_or_create(
            display_name="upscale",
            defaults={"company_name": "upscale", "currency": currency, "is_active": True},
        )
        found = resolve_supplier("up scale", "")
        self.assertIsNotNone(found)
        self.assertEqual(_alphanumeric_fold(found.display_name), "upscale")

    def test_closed_bill_fingerprint_allows_new_gl_bill(self) -> None:
        from core.import_services.gl_transaction_router import route_gl_row
        from core.models import Currency, Supplier

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={
                "name": "Egyptian Pound",
                "conversion_rate_to_egp": "1",
                "is_fixed": True,
            },
        )
        supplier, _ = Supplier.objects.get_or_create(
            display_name="upscale-gl-backfill-test",
            defaults={"company_name": "upscale-gl-backfill-test", "currency": currency, "is_active": True},
        )
        user = SimpleNamespace(id=1)
        fingerprint = "QB-GL-21100-2026-04-20-Bill-deadbeef"
        closed_bill = SimpleNamespace(
            id=99,
            supplier_id=supplier.id,
            bill_no="GL-OLD",
            balance_due=Decimal("0"),
            memo=f"[QB:GL:{fingerprint}]",
            save=Mock(),
        )
        row = {
            "transaction_type": "Bill",
            "bank_account_code": "21100",
            "bank_account_id": None,
            "section_account": "21100 Accounts Payable EGP",
            "entry_date": "2026-04-20",
            "amount": "4650000",
            "side": "credit",
            "num": "",
            "entry_name": "upscale-gl-backfill-test",
            "memo": "Monthly accrual",
            "supplier": "",
            "idempotency_key": fingerprint,
            "_target": "bill",
        }
        ap_account = SimpleNamespace(id=99, code="21100", name="AP EGP", account_type="accounts_payable", currency_id=currency.id)
        expense_account = SimpleNamespace(id=100, code="61011", name="Admin", account_type="expense")
        with patch(
            "core.import_services.gl_transaction_router.find_matching_open_bill",
            return_value=None,
        ), patch("core.import_services.gl_transaction_router.Bill.objects") as mock_bill, patch(
            "core.import_services.gl_transaction_router._allocate_gl_bill_no",
            side_effect=["GL-OLD", "GL-OLD-R"],
        ), patch(
            "core.import_services.gl_transaction_router.resolve_bank_account",
            return_value=ap_account,
        ), patch(
            "core.import_services.gl_transaction_router.resolve_split_account",
            return_value=(expense_account, None),
        ), patch("core.import_services.gl_transaction_router.create_bill", return_value={"id": 42}) as mock_create:
            mock_bill.filter.return_value.first.return_value = closed_bill
            result = route_gl_row(row, user, update_existing=False, skip_duplicates=False)
        self.assertEqual(result.status, "created")
        mock_create.assert_called_once()


class GlBackfillConfirmFromCacheTests(TestCase):
    @patch("core.import_services.gl_backfill._confirm_candidates")
    @patch("core.import_services.gl_backfill.prefetch_open_bill_identity_keys")
    @patch("core.import_services.gl_backfill.prefetch_gl_import_keys_by_type")
    def test_confirm_from_cache_applies_without_confirm_flag(
        self, mock_keys, mock_identities, mock_confirm
    ) -> None:
        import json
        import tempfile

        from core.import_services.gl_backfill import backfill_gl_ap_documents

        mock_keys.return_value = {"bill": frozenset(), "bill_payment": frozenset()}
        mock_identities.return_value = frozenset()
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / ".gl_backfill_candidates.jsonl"
            cache_path.write_text(
                json.dumps(
                    {
                        "idempotency_key": "k-bill",
                        "_target": "bill",
                        "entry_date": "2025-01-01",
                        "entry_name": "Vendor",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            stats = backfill_gl_ap_documents(
                [],
                SimpleNamespace(id=1),
                confirm=False,
                confirm_from_cache=cache_path,
            )
        self.assertFalse(stats.get("dry_run"))
        mock_confirm.assert_called_once()

    @patch("core.import_services.gl_backfill._confirm_candidates")
    @patch("core.import_services.gl_backfill._scan_gl_ap_candidates")
    @patch("core.import_services.gl_backfill.prefetch_open_bill_identity_keys")
    @patch("core.import_services.gl_backfill.prefetch_gl_import_keys_by_type")
    def test_confirm_without_cache_path_defaults_to_csv_dir(
        self, mock_keys, mock_identities, mock_scan, mock_confirm
    ) -> None:
        import tempfile

        from core.import_services.gl_backfill import backfill_gl_ap_documents, default_cache_path

        mock_keys.return_value = {"bill": frozenset(), "bill_payment": frozenset()}
        mock_identities.return_value = frozenset()
        expected_cache = None
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "SkyLine Tours_General Ledger JAN2026.csv"
            csv_path.write_text("dummy", encoding="utf-8")
            expected_cache = default_cache_path(Path(tmp))

            def _fake_scan(paths, keys_by_type, **kwargs):
                self.assertEqual(kwargs.get("cache_path"), expected_cache)
                self.assertFalse(kwargs.get("retain_in_memory"))
                return None, SimpleNamespace(total=2, bills=1, bill_payments=1), expected_cache

            mock_scan.side_effect = _fake_scan
            stats = backfill_gl_ap_documents([csv_path], SimpleNamespace(id=1), confirm=True)

        self.assertFalse(stats.get("dry_run"))
        self.assertEqual(stats["candidates"], 2)
        self.assertEqual(str(stats["cache_path"]), str(expected_cache))
        mock_confirm.assert_called_once()

    @patch("core.import_services.gl_backfill._confirm_candidates")
    @patch("core.import_services.gl_backfill._scan_gl_ap_candidates")
    @patch("core.import_services.gl_backfill.prefetch_open_bill_identity_keys")
    @patch("core.import_services.gl_backfill.prefetch_gl_import_keys_by_type")
    def test_confirm_zero_candidates_skips_without_assert(
        self, mock_keys, mock_identities, mock_scan, mock_confirm
    ) -> None:
        from core.import_services.gl_backfill import backfill_gl_ap_documents

        mock_keys.return_value = {"bill": frozenset(), "bill_payment": frozenset()}
        mock_identities.return_value = frozenset()
        mock_scan.return_value = (None, SimpleNamespace(total=0, bills=0, bill_payments=0), None)

        stats = backfill_gl_ap_documents([Path("dummy.csv")], SimpleNamespace(id=1), confirm=True)

        self.assertFalse(stats.get("dry_run"))
        self.assertEqual(stats["candidates"], 0)
        mock_confirm.assert_not_called()

    @patch("core.import_services.gl_backfill.transaction.atomic")
    @patch("core.import_services.gl_backfill.route_gl_row")
    @patch("core.import_services.gl_backfill.prefetch_open_bill_identity_keys")
    @patch("core.import_services.gl_backfill.prefetch_gl_import_keys_by_type")
    def test_open_bill_identity_prevents_duplicate_create(
        self, mock_keys, mock_identities, mock_route, mock_atomic
    ) -> None:
        from contextlib import contextmanager

        from core.import_services.gl_backfill import backfill_gl_ap_documents
        from core.import_services.gl_transaction_router import RouteResult

        @contextmanager
        def _fake_atomic():
            yield

        mock_atomic.side_effect = _fake_atomic
        mock_keys.return_value = {"bill": frozenset(), "bill_payment": frozenset()}
        mock_identities.return_value = frozenset()
        mock_route.return_value = RouteResult(
            status="created",
            document_type="bill",
            document_id=1,
            message="Linked GL fingerprint to existing open bill",
        )

        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "candidates.jsonl"
            cache_path.write_text(
                json.dumps(
                    {
                        "idempotency_key": "new-key",
                        "_target": "bill",
                        "entry_date": "2026-04-20",
                        "entry_name": "up scale",
                        "amount": "4650000",
                        "transaction_type": "Bill",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            stats = backfill_gl_ap_documents(
                [],
                SimpleNamespace(id=1),
                confirm_from_cache=cache_path,
            )
        self.assertEqual(stats["bills_created"], 1)
        mock_route.assert_called_once()


class GlOpenBillDedupTests(TestCase):
    def test_find_matching_open_bill_links_same_supplier_date_amount(self) -> None:
        from datetime import date

        from core.import_services.gl_transaction_router import find_matching_open_bill, link_gl_fingerprint_to_bill
        from core.models import Bill, Currency, Supplier

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        supplier = Supplier.objects.create(
            display_name="dedup-test-vendor",
            company_name="dedup-test-vendor",
            currency=currency,
            is_active=True,
        )
        bill = Bill.objects.create(
            supplier=supplier,
            currency=currency,
            bill_date=date(2026, 4, 20),
            due_date=date(2026, 5, 20),
            bill_no="DEDUP-1",
            total=Decimal("4650000"),
            balance_due=Decimal("4650000"),
            status=Bill.STATUS_OPEN,
            memo="Imported bill",
        )
        match = find_matching_open_bill(
            supplier_id=supplier.id,
            bill_date=date(2026, 4, 20),
            amount=Decimal("4650000"),
            fingerprint_key="QB-GL-test",
        )
        self.assertEqual(match.id, bill.id)
        link_gl_fingerprint_to_bill(match, "QB-GL-test")
        bill.refresh_from_db()
        self.assertIn("[QB:GL:QB-GL-test]", bill.memo)

    def test_candidate_scan_skips_when_open_bill_identity_exists(self) -> None:
        from core.import_services.gl_backfill import _candidate_from_preview_row
        from core.import_services.gl_transaction_router import open_bill_identity_key
        from core.models import Bill, Currency, Supplier

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        supplier = Supplier.objects.create(
            display_name="scan-dedup-vendor",
            company_name="scan-dedup-vendor",
            currency=currency,
            is_active=True,
        )
        bill_date = date(2026, 4, 20)
        amount = Decimal("1000")
        Bill.objects.create(
            supplier=supplier,
            currency=currency,
            bill_date=bill_date,
            due_date=bill_date,
            bill_no="SCAN-1",
            total=amount,
            balance_due=amount,
            status=Bill.STATUS_OPEN,
        )
        identity = open_bill_identity_key(supplier_id=supplier.id, bill_date=bill_date, amount=amount)
        preview_row = {
            "target_document": "bill",
            "action": "create",
            "errors": [],
            "entry_date": bill_date.isoformat(),
            "entry_name": "scan-dedup-vendor",
            "amount": str(amount),
            "transaction_type": "Bill",
        }
        candidate = _candidate_from_preview_row(
            preview_row,
            Path("test.csv"),
            {"bill": frozenset(), "bill_payment": frozenset()},
            open_bill_identities=frozenset({identity}),
        )
        self.assertIsNone(candidate)


class SupplierTransactionDedupeDisplayTests(SimpleTestCase):
    def test_dedupe_collapses_duplicate_expenses_same_date_amount(self) -> None:
        from core.accounting_docs_services import _dedupe_supplier_transaction_rows

        rows = [
            {
                "date": "2025-11-01",
                "type": "Expense",
                "amount": "33230",
                "memo": "[QB:GL:fp-cash]",
                "_sort_id": 3185,
            },
            {
                "date": "2025-11-01",
                "type": "Expense",
                "amount": "33230",
                "memo": "[QB:GL:fp-flight]",
                "_sort_id": 3192,
            },
        ]
        deduped = _dedupe_supplier_transaction_rows(rows)
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["_sort_id"], 3192)

    def test_dedupe_drops_expense_when_bill_same_date_amount(self) -> None:
        from core.accounting_docs_services import _dedupe_supplier_transaction_rows

        rows = [
            {
                "date": "2025-11-01",
                "type": "Bill",
                "amount": "33230",
                "memo": "[QB:GL:fp-bill]",
                "_sort_id": 100,
            },
            {
                "date": "2025-11-01",
                "type": "Expense",
                "amount": "33230",
                "memo": "",
                "_sort_id": 200,
            },
        ]
        deduped = _dedupe_supplier_transaction_rows(rows)
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["type"], "Bill")


class GlExpenseImportDedupTests(TestCase):
    def test_route_gl_expense_skips_when_matching_bill_exists(self) -> None:
        from core.import_services.gl_transaction_router import route_gl_row
        from core.models import Bill, Currency, Supplier

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        supplier = Supplier.objects.create(
            display_name="elgaafary-dedup-test",
            company_name="elgaafary-dedup-test",
            currency=currency,
            is_active=True,
        )
        Bill.objects.create(
            supplier=supplier,
            currency=currency,
            bill_date=date(2025, 11, 1),
            due_date=date(2025, 12, 1),
            bill_no="B-33230",
            total=Decimal("33230"),
            balance_due=Decimal("33230"),
            status=Bill.STATUS_OPEN,
            memo="AP bill",
        )
        cash = SimpleNamespace(id=1, code="11101", currency_id=currency.id)
        split = SimpleNamespace(id=2, code="61011")
        row = {
            "transaction_type": "Expense",
            "bank_account_code": "11101",
            "bank_account_id": cash.id,
            "section_account": "11101 Cash",
            "entry_date": "2025-11-01",
            "amount": "33230",
            "side": "credit",
            "num": "",
            "entry_name": "elgaafary-dedup-test",
            "memo": "cash payment",
            "supplier": "",
            "idempotency_key": "QB-GL-exp-dedup",
        }
        with patch(
            "core.import_services.gl_transaction_router.resolve_bank_account",
            return_value=cash,
        ), patch(
            "core.import_services.gl_transaction_router._resolve_row_split",
            return_value=(split, None),
        ), patch("core.import_services.gl_transaction_router.create_expense") as mock_create:
            result = route_gl_row(row, SimpleNamespace(id=1), update_existing=False, skip_duplicates=False)
        self.assertEqual(result.status, "skipped")
        self.assertIn("AP bill", result.message or "")
        mock_create.assert_not_called()


class ResetAndReimportGlCommandTests(TestCase):
    def test_dry_run_without_confirm(self) -> None:
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("reset_and_reimport_gl", stdout=out)
        output = out.getvalue()
        self.assertIn("Dry run only", output)
        self.assertIn("register_entries", output)

    @patch("core.import_services.gl_reimport.execute_qb_reset")
    def test_reset_only_with_confirm(self, mock_reset) -> None:
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("reset_and_reimport_gl", confirm=True, reset_only=True, stdout=out)
        mock_reset.assert_called_once()
        self.assertIn("Reset complete", out.getvalue())

    @patch("core.import_services.gl_reimport.import_gl_files", return_value={"created": 0})
    @patch("core.import_services.gl_reimport.import_suppliers_master", return_value={"created": 1})
    @patch("core.import_services.gl_reimport.import_chart_of_accounts", return_value={"updated": 5})
    @patch("core.import_services.gl_reimport.execute_qb_reset")
    def test_skip_reset_recovery_path(self, mock_reset, _mock_coa, _mock_sup, _mock_gl) -> None:
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command(
            "reset_and_reimport_gl",
            confirm=True,
            skip_reset=True,
            skip_projects=True,
            skip_backfill=True,
            skip_repair=True,
            skip_validate=True,
            skip_gl=True,
            stdout=out,
        )
        mock_reset.assert_not_called()
        _mock_coa.assert_called_once()
        _mock_sup.assert_called_once()
        self.assertIn("Re-import pipeline complete", out.getvalue())

    def test_dry_run_lists_coa_and_suppliers_steps(self) -> None:
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("reset_and_reimport_gl", stdout=out)
        output = out.getvalue()
        self.assertIn("--skip-reset", output)
        self.assertIn("COA", output)


class ResolveProjectFromGlTests(TestCase):
    def test_matches_unit_number_in_name_column(self) -> None:
        from core.models import Currency, Customer, CustomerProject
        from core.project_services import resolve_project_from_gl

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        customer = Customer.objects.create(name="Skyline Guest", currency=currency)
        project = CustomerProject.objects.create(
            customer=customer,
            name="Unit 108",
            external_ref="108",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        matched = resolve_project_from_gl(name="Unit 108 maintenance", memo="")
        self.assertEqual(matched.id, project.id)

    def test_matches_external_ref_from_memo(self) -> None:
        from core.models import Currency, Customer, CustomerProject
        from core.project_services import resolve_project_from_gl

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        customer = Customer.objects.create(name="Owner B", currency=currency)
        project = CustomerProject.objects.create(
            customer=customer,
            name="Fill 108",
            external_ref="108",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        matched = resolve_project_from_gl(name="", memo="Fill #108 plumbing")
        self.assertEqual(matched.id, project.id)


class CreateExpenseImportModeTests(TestCase):
    def test_import_mode_returns_minimal_payload(self) -> None:
        from core.expense_services import create_expense
        from core.models import BankAccount, Currency, UsersProfile

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        account = BankAccount.objects.create(
            code="11199",
            name="Test Cash",
            account_type="cash_and_equivalents",
            currency=currency,
            starting_balance=Decimal("0"),
        )
        split = BankAccount.objects.create(
            code="61999",
            name="Test Expense",
            account_type="expenses",
            currency=currency,
            starting_balance=Decimal("0"),
        )
        profile = UsersProfile.objects.select_related("user").filter(role__iexact="admin").first()
        user = profile.user if profile else None
        if not user:
            from django.contrib.auth import get_user_model

            User = get_user_model()
            user = User.objects.filter(is_active=True).first()
        result = create_expense(
            {
                "payment_account_id": account.id,
                "payment_date": "2025-06-01",
                "currency_id": currency.id,
                "memo": "import test",
                "lines": [{"chart_account_id": split.id, "amount": "10.00", "description": "test"}],
            },
            user,
            import_mode=True,
        )
        self.assertEqual(set(result.keys()), {"id", "ref_no", "total", "payment_date"})
        self.assertNotIn("lines", result)


class UpscaleBillAfterResetTests(TestCase):
    def test_backfill_creates_upscale_open_bill(self) -> None:
        from core.import_services.gl_backfill import backfill_gl_ap_documents
        from core.import_services.gl_transaction_router import RouteResult
        from core.models import Currency, Supplier

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        Supplier.objects.create(
            display_name="upscale-reset-test",
            company_name="upscale-reset-test",
            currency=currency,
            is_active=True,
        )

        import json
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "candidates.jsonl"
            cache_path.write_text(
                json.dumps(
                    {
                        "idempotency_key": "QB-GL-upscale-reset",
                        "_target": "bill",
                        "entry_date": "2026-04-20",
                        "entry_name": "upscale-reset-test",
                        "amount": "4650000",
                        "transaction_type": "Bill",
                        "bank_account_code": "21100",
                        "side": "credit",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            with patch(
                "core.import_services.gl_backfill.route_gl_row",
                return_value=RouteResult(status="created", document_type="bill", document_id=99),
            ) as mock_route:
                stats = backfill_gl_ap_documents(
                    [],
                    SimpleNamespace(id=1),
                    confirm_from_cache=cache_path,
                )
            mock_route.assert_called_once()
        self.assertEqual(stats["bills_created"], 1)
        self.assertFalse(stats.get("dry_run"))


class ValidateGlSupplierApCommandTests(TestCase):
    """Exit-code behavior for validate_gl_supplier_ap management command."""

    def _run_validate(self, **kwargs):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("validate_gl_supplier_ap", stdout=out, **kwargs)
        return out.getvalue()

    @patch("core.management.commands.validate_gl_supplier_ap.calc_supplier_open_balance")
    @patch("core.management.commands.validate_gl_supplier_ap.Supplier")
    @patch("core.management.commands.validate_gl_supplier_ap.suppliers_dashboard_summary")
    @patch("core.management.commands.validate_gl_supplier_ap._load_unpaid_xls_summary")
    @patch("core.management.commands.validate_gl_supplier_ap.simulate_gl_ap_from_files")
    @patch("core.management.commands.validate_gl_supplier_ap.resolve_gl_csv_paths")
    def test_passes_when_unpaid_xls_banner_matches_despite_simulator_drift(
        self,
        mock_resolve_paths,
        mock_simulate,
        mock_xls_summary,
        mock_banner,
        mock_supplier_cls,
        mock_calc_balance,
    ) -> None:
        import tempfile

        from django.core.management import call_command
        from io import StringIO

        with tempfile.TemporaryDirectory() as tmp:
            xls_path = Path(tmp) / "Unpaid Bills.xls"
            xls_path.write_bytes(b"dummy")
            mock_resolve_paths.return_value = [Path(tmp) / "gl.csv"]
            mock_simulate.return_value = {
                "expected_bills_owed_egp_native": Decimal("4571040.00"),
                "vendors": [
                    {
                        "supplier_name": "up scale",
                        "expected_open_native": "4650000.00",
                        "currency_code": "EGP",
                        "expected_open_egp": "4650000.00",
                    },
                    {
                        "supplier_name": "usd-vendor",
                        "expected_open_native": "100.00",
                        "currency_code": "USD",
                        "expected_open_egp": "5000.00",
                    },
                ],
            }
            mock_xls_summary.return_value = {"count": 23, "egp_total": Decimal("4650000.00")}
            mock_banner.return_value = {
                "unpaid": {"combined_egp_total": "4650000.00"},
            }
            supplier = SimpleNamespace(id=1, currency_id=1, currency=SimpleNamespace(code="EGP"))
            mock_supplier_cls.objects.filter.return_value.first.return_value = supplier
            mock_calc_balance.return_value = Decimal("4650000.00")

            out = StringIO()
            call_command(
                "validate_gl_supplier_ap",
                compare_db=True,
                vendor_only=True,
                egp_banner=True,
                unpaid_xls=str(xls_path),
                csv_dir=tmp,
                stdout=out,
            )
            output = out.getvalue()

        self.assertIn("PASS (Unpaid Bills.xls banner)", output)
        self.assertIn("WARN (GL simulator drift)", output)
        self.assertIn("4650000.00", output)

    @patch("core.management.commands.validate_gl_supplier_ap.calc_supplier_open_balance")
    @patch("core.management.commands.validate_gl_supplier_ap.Supplier")
    @patch("core.management.commands.validate_gl_supplier_ap.suppliers_dashboard_summary")
    @patch("core.management.commands.validate_gl_supplier_ap._load_unpaid_xls_summary")
    @patch("core.management.commands.validate_gl_supplier_ap.simulate_gl_ap_from_files")
    @patch("core.management.commands.validate_gl_supplier_ap.resolve_gl_csv_paths")
    def test_strict_simulator_fails_on_per_vendor_drift(
        self,
        mock_resolve_paths,
        mock_simulate,
        mock_xls_summary,
        mock_banner,
        mock_supplier_cls,
        mock_calc_balance,
    ) -> None:
        import tempfile

        from django.core.management import call_command
        from django.core.management.base import CommandError
        from io import StringIO

        with tempfile.TemporaryDirectory() as tmp:
            xls_path = Path(tmp) / "Unpaid Bills.xls"
            xls_path.write_bytes(b"dummy")
            mock_resolve_paths.return_value = [Path(tmp) / "gl.csv"]
            mock_simulate.return_value = {
                "expected_bills_owed_egp_native": Decimal("4571040.00"),
                "vendors": [
                    {
                        "supplier_name": "usd-vendor",
                        "expected_open_native": "100.00",
                        "currency_code": "USD",
                        "expected_open_egp": "5000.00",
                    },
                ],
            }
            mock_xls_summary.return_value = {"count": 1, "egp_total": Decimal("4650000.00")}
            mock_banner.return_value = {
                "unpaid": {"combined_egp_total": "4650000.00"},
            }
            supplier = SimpleNamespace(id=2, currency_id=1, currency=SimpleNamespace(code="USD"))
            mock_supplier_cls.objects.filter.return_value.first.return_value = supplier
            mock_calc_balance.return_value = Decimal("0.00")

            out = StringIO()
            with self.assertRaises(CommandError):
                call_command(
                    "validate_gl_supplier_ap",
                    compare_db=True,
                    vendor_only=True,
                    egp_banner=True,
                    strict_simulator=True,
                    unpaid_xls=str(xls_path),
                    csv_dir=tmp,
                    stdout=out,
                )

    @patch("core.management.commands.validate_gl_supplier_ap.suppliers_dashboard_summary")
    @patch("core.management.commands.validate_gl_supplier_ap._load_unpaid_xls_summary")
    @patch("core.management.commands.validate_gl_supplier_ap.simulate_gl_ap_from_files")
    @patch("core.management.commands.validate_gl_supplier_ap.resolve_gl_csv_paths")
    def test_fails_when_unpaid_xls_banner_mismatch(
        self,
        mock_resolve_paths,
        mock_simulate,
        mock_xls_summary,
        mock_banner,
    ) -> None:
        import tempfile

        from django.core.management import call_command
        from django.core.management.base import CommandError
        from io import StringIO

        with tempfile.TemporaryDirectory() as tmp:
            xls_path = Path(tmp) / "Unpaid Bills.xls"
            xls_path.write_bytes(b"dummy")
            mock_resolve_paths.return_value = [Path(tmp) / "gl.csv"]
            mock_simulate.return_value = {
                "expected_bills_owed_egp_native": Decimal("100.00"),
                "vendors": [],
            }
            mock_xls_summary.return_value = {"count": 1, "egp_total": Decimal("4650000.00")}
            mock_banner.return_value = {
                "unpaid": {"combined_egp_total": "100.00"},
            }

            out = StringIO()
            with self.assertRaises(CommandError):
                call_command(
                    "validate_gl_supplier_ap",
                    compare_db=True,
                    egp_banner=True,
                    unpaid_xls=str(xls_path),
                    csv_dir=tmp,
                    stdout=out,
                )


class ReportedProjectBalanceTests(TestCase):
    def test_reported_summary_overrides_live_zeros(self) -> None:
        from core.models import Currency, Customer, CustomerProject
        from core.project_services import serialize_project

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        customer = Customer.objects.create(name="Cash customer EGP", currency=currency, is_active=True)
        project = CustomerProject.objects.create(
            customer=customer,
            name="Unit 108",
            external_ref="108",
            reported_income=Decimal("5000"),
            reported_costs=Decimal("3000"),
            reported_profit=Decimal("2000"),
        )
        data = serialize_project(project, include_summary=True)
        self.assertEqual(data["income"], "5000.00")
        self.assertEqual(data["costs"], "3000.00")
        self.assertEqual(data["profit"], "2000.00")
        self.assertEqual(data["summary_source"], "quickbooks_import")
        self.assertEqual(data["live_income"], "0.00")


class ConsoleSafeTests(SimpleTestCase):
    def test_backslashreplace_for_latin1(self) -> None:
        from core.console_safe import console_safe

        arabic = "مورد تجريبي"
        safe = console_safe(arabic, encoding="latin-1")
        self.assertIn("\\", safe)
        safe.encode("latin-1")


class CoaCountGuardTests(SimpleTestCase):
    def test_guard_flags_excess_accounts(self) -> None:
        from unittest.mock import patch

        from core.import_services.chart_of_accounts import COA_MAX_ACCOUNT_COUNT, verify_coa_count_guard

        with patch("core.import_services.chart_of_accounts.BankAccount") as mock_bank:
            mock_bank.objects.count.return_value = COA_MAX_ACCOUNT_COUNT + 10
            guard = verify_coa_count_guard()
        self.assertTrue(guard["exceeded"])
        self.assertEqual(guard["coa_count"], COA_MAX_ACCOUNT_COUNT + 10)


class MigrationCheckpointTests(SimpleTestCase):
    def test_mark_and_resume_files(self) -> None:
        import tempfile
        from pathlib import Path

        from core.import_services.migration_checkpoint import (
            clear_checkpoint,
            get_completed_files,
            mark_file_complete,
        )

        with tempfile.TemporaryDirectory() as tmp:
            pipeline_id = "test_pipeline"
            mark_file_complete(pipeline_id, "file1.csv")
            self.assertIn("file1.csv", get_completed_files(pipeline_id))
            clear_checkpoint(pipeline_id)
            self.assertEqual(get_completed_files(pipeline_id), set())


class ProjectsPreviewStructureTests(SimpleTestCase):
    def test_preview_returns_full_parsed_rows_for_commit(self) -> None:
        from core.import_services.projects import preview_rows

        rows = [
            {
                "Project name": f"Unit {idx}",
                "Customer": "Cash customer EGP",
                "File / unit ref": str(idx),
            }
            for idx in range(60)
        ]
        headers = list(rows[0].keys())
        preview = preview_rows(rows, headers, {}, {})
        self.assertEqual(preview["total_rows"], 60)
        self.assertEqual(len(preview["parsed_rows"]), 60)
        self.assertEqual(len(preview["rows"]), 50)
        self.assertIn("summary", preview)


class ValidateUnicodeVendorOutputTests(TestCase):
    def test_arabic_vendor_name_does_not_crash_stdout(self) -> None:
        import io
        import tempfile
        from unittest.mock import patch

        from django.core.management import call_command
        from core.console_safe import console_safe

        arabic_name = "مورد العربية"
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "gl.csv").write_text("date,type\n", encoding="utf-8")
            with patch(
                "core.management.commands.validate_gl_supplier_ap.resolve_gl_csv_paths",
                return_value=[Path(tmp) / "gl.csv"],
            ), patch(
                "core.management.commands.validate_gl_supplier_ap.simulate_gl_ap_from_files",
                return_value={
                    "expected_bills_owed_egp_native": Decimal("0"),
                    "vendors": [
                        {
                            "supplier_name": arabic_name,
                            "expected_open_native": "100.00",
                            "currency_code": "EGP",
                            "expected_open_egp": "100.00",
                        }
                    ],
                },
            ):
                buf = io.StringIO()
                call_command("validate_gl_supplier_ap", csv_dir=tmp, stdout=buf)
                output = buf.getvalue()
                self.assertTrue(output.strip())
                # On cp1252/latin-1 consoles output uses backslashreplace, not raw Arabic
                safe = console_safe(arabic_name, encoding="latin-1")
                self.assertNotIn(arabic_name, safe)
                safe.encode("latin-1")


class SupplierMasterBannerIsolationTests(TestCase):
    def test_master_import_without_balances_creates_no_open_bills(self) -> None:
        from core.import_services import suppliers as suppliers_module
        from core.models import Bill, Currency, Supplier, UsersProfile

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        admin = UsersProfile.objects.filter(role__iexact="admin").select_related("user").first()
        user = admin.user if admin else None
        if not user:
            from django.contrib.auth import get_user_model

            user = get_user_model().objects.create(email="banner-test@example.com", is_active=True)
        open_bills_before = Bill.objects.filter(balance_due__gt=0).count()
        parsed = [
            {
                "action": "create",
                "display_name": "Banner Test Vendor Unique",
                "currency_id": currency.id,
                "reference_balance": "4650000.00",
                "errors": [],
            }
        ]
        suppliers_module.commit_rows(
            parsed,
            {"import_balances": False, "update_existing": True},
            user,
        )
        open_bills_after = Bill.objects.filter(balance_due__gt=0).count()
        self.assertEqual(open_bills_after, open_bills_before)
        supplier = Supplier.objects.filter(display_name="Banner Test Vendor Unique").first()
        self.assertIsNotNone(supplier)
        self.assertEqual(Bill.objects.filter(supplier=supplier, balance_due__gt=0).count(), 0)


class RegisterDedupHelperTests(SimpleTestCase):
    def test_normalize_register_memo_collapses_whitespace(self) -> None:
        self.assertEqual(account_history._normalize_register_memo("  rent   june  "), "rent june")

    def test_register_dedup_key_uses_normalized_memo(self) -> None:
        key = account_history._register_dedup_key(
            1,
            date(2025, 1, 1),
            Decimal("10.00"),
            "  rent   june  ",
            None,
            SIDE_DEBIT,
        )
        self.assertEqual(key[3], "rent june")
