"""Tests for QuickBooks-style bulk import services."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings

from core.import_services import account_history, chart_of_accounts, journal, qb_label_maps, supplier_transactions, suppliers
from core.import_services.account_resolve import resolve_bank_account
from core.import_services.base import load_tabular_rows, normalize_header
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
        self.assertEqual(row["starting_balance"], "7506355.56")
        self.assertEqual(row["reference_balance"], "7506355.56")

    @patch("core.import_services.chart_of_accounts.transaction.atomic")
    @patch("core.import_services.chart_of_accounts.BankAccount.objects")
    @patch("core.import_services.chart_of_accounts.Currency.objects")
    def test_commit_sets_starting_balance_from_total_balance(self, mock_currency, mock_bank, _mock_atomic) -> None:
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
                "starting_balance": "7506355.56",
                "errors": [],
            }
        ]
        user = SimpleNamespace(id=1)
        commit_fn = getattr(chart_of_accounts.commit_rows, "__wrapped__", chart_of_accounts.commit_rows)
        result = commit_fn(parsed, {"import_balances": True}, user)
        self.assertEqual(result["created"], 1)
        self.assertEqual(str(created["starting_balance"]), "7506355.56")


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
    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_bank_account")
    def test_balance_mismatch_warning(self, mock_resolve, mock_register, _mock_dup) -> None:
        mock_resolve.return_value = SimpleNamespace(
            id=1, code="11201", name="NBE EGP", starting_balance=Decimal("0"), receptionist_register=False
        )
        mock_register.filter.return_value.exists.return_value = False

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
        mock_register.filter.return_value.exists.return_value = False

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
        mock_register.filter.return_value.exists.return_value = False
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
        mock_register.filter.return_value.exists.return_value = False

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
        mock_register.filter.return_value.exists.return_value = False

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
        mock_register.filter.return_value.exists.return_value = False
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
        mock_register.filter.return_value.exists.return_value = False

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
        mock_register.filter.return_value.exists.return_value = False

        raw = (FIXTURES / "sample_register_rawdata.csv").read_bytes()
        headers, rows = load_tabular_rows(raw, "11107 rawdata.csv", entity="account_history")
        mapping = account_history.suggested_mapping(headers)
        preview = account_history.preview_rows(rows, headers, mapping, {"bank_account_id": 7})
        expense = preview["parsed_rows"][1]
        self.assertEqual(expense["transaction_type"], "Expense")
        self.assertEqual(expense["action"], "create")
        self.assertEqual(expense["target_document"], "register_only")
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
        mock_register.filter.return_value.exists.return_value = False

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
        mock_register.filter.return_value.exists.return_value = False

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
        result = self._commit_parsed_row(parsed)
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["opening_bills"], 1)
        mock_bill.create.assert_called_once()
        create_kwargs = mock_bill.create.call_args.kwargs
        self.assertEqual(create_kwargs["bill_no"], suppliers.OPENING_BILL_NO)
        self.assertEqual(create_kwargs["total"], Decimal("-5130.00"))
        self.assertEqual(create_kwargs["balance_due"], Decimal("-5130.00"))
        mock_line.create.assert_called_once()

    @patch("core.import_services.suppliers.BillCategoryLine.objects")
    @patch("core.import_services.suppliers.Bill.objects")
    @patch("core.import_services.suppliers.Currency.objects")
    @patch("core.import_services.suppliers.Supplier.objects")
    def test_commit_skips_opening_bill_when_import_balances_false(
        self,
        mock_supplier,
        mock_currency,
        mock_bill,
        _mock_line,
    ) -> None:
        mock_currency.filter.return_value.first.return_value = SimpleNamespace(id=1)
        mock_supplier.filter.return_value.first.return_value = None
        mock_supplier.create.return_value = SimpleNamespace(id=10, currency_id=1)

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
        result = self._commit_parsed_row(parsed)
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
    ) -> None:
        from core.import_services.supplier_transactions import load_supplier_report_rows

        usd = SimpleNamespace(id=2, code="USD")
        egp = SimpleNamespace(id=1, code="EGP")
        mock_currency.filter.return_value.first.side_effect = [usd, usd, usd, egp]
        mock_supplier.filter.return_value.first.return_value = SimpleNamespace(id=10, currency_id=2)
        mock_bank.return_value = SimpleNamespace(id=5, code="11102")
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
    def test_prefetch_gl_import_duplicate_keys_extracts_markers(self) -> None:
        from core.import_services.gl_transaction_router import prefetch_gl_import_duplicate_keys, qb_gl_memo_marker

        key_a = "QB-GL-11101-2026-01-01-Expense-abc"
        key_b = "QB-GL-11101-2026-01-02-Payment-def"
        with patch("core.import_services.gl_transaction_router.Expense.objects") as mock_expense, patch(
            "core.import_services.gl_transaction_router.JournalEntry.objects"
        ) as mock_journal, patch("core.import_services.gl_transaction_router.BillPayment.objects") as mock_bill, patch(
            "core.import_services.gl_transaction_router.InvoicePayment.objects"
        ) as mock_invoice, patch("core.import_services.gl_transaction_router.BankTransfer.objects") as mock_transfer:
            mock_expense.filter.return_value.values_list.return_value.iterator.return_value = [
                f"Imported {qb_gl_memo_marker(key_a)}"
            ]
            for mock_model in (mock_journal, mock_bill, mock_invoice, mock_transfer):
                mock_model.filter.return_value.values_list.return_value.iterator.return_value = [
                    f"Note {qb_gl_memo_marker(key_b)}"
                ]
            keys = prefetch_gl_import_duplicate_keys()
        self.assertIn(key_a, keys)
        self.assertIn(key_b, keys)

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
        mock_register.filter.return_value.exists.return_value = False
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
        mock_register.filter.return_value.exists.return_value = False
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
        mock_register.filter.return_value.exists.return_value = False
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
        mock_register.filter.return_value.exists.return_value = False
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
        self.assertEqual(result.status, "created")
        self.assertEqual(result.document_type, "invoice_payment")
        mock_create_payment.assert_called_once()
        payload = mock_create_payment.call_args[0][0]
        self.assertEqual(payload["lines"], [])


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
                    mock_register.filter.return_value.exists.return_value = False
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

    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_supplier_commit_freezes_balances_by_default(
        self, mock_supplier, mock_apply, mock_finalize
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

    @patch("core.import_services.supplier_transactions.finalize_import_balance_policy")
    @patch("core.import_services.supplier_transactions.apply_import_balance_policy")
    @patch("core.import_services.supplier_transactions.import_bill_payment_from_qb")
    @patch("core.import_services.supplier_transactions.Supplier.objects")
    def test_supplier_commit_skips_bill_payment_when_linked_off(
        self, mock_supplier, mock_pay, mock_apply, mock_finalize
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
        mock_register.filter.return_value.exists.return_value = False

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
        self.assertEqual(parsed["action"], "error")
        self.assertTrue(any("Split column" in e for e in parsed["errors"]))

    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.account_history.BankRegisterEntry.objects")
    @patch("core.import_services.account_history.resolve_split_account")
    @patch("core.import_services.account_history.resolve_bank_account")
    @patch("core.import_services.account_history._default_bank_account")
    def test_transfer_preview_error_when_split_not_bank(
        self, mock_default, mock_resolve, mock_split, mock_register, _mock_dup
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
        mock_register.filter.return_value.exists.return_value = False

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
            {"bank_account_id": 7, "create_linked_documents": True},
        )
        parsed = preview["parsed_rows"][0]
        self.assertEqual(parsed["action"], "error")
        self.assertTrue(any("bank/cash account" in e for e in parsed["errors"]))


class GlRowSplitResolveTests(SimpleTestCase):
    @patch("core.import_services.gl_transaction_router.BankAccount.objects")
    def test_resolve_row_split_prefers_split_account_id(self, mock_bank) -> None:
        from core.import_services.gl_transaction_router import _resolve_row_split

        account = SimpleNamespace(id=12, code="11102", account_type="cash_and_equivalents")
        mock_bank.filter.return_value.first.return_value = account
        resolved, _ = _resolve_row_split({"split_account_id": 12, "split_account_raw": ""})
        self.assertIs(resolved, account)


class GlUpsertFingerprintTests(SimpleTestCase):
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
        mock_register.filter.return_value.exists.return_value = False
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
        mock_register.filter.return_value.exists.return_value = False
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
