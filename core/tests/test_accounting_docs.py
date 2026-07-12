"""Tests for accounting documents business logic."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase

from core.accounting_docs_services import (
    _aggregate_bills_by_currency_egp,
    _bill_balance_in_currency,
    build_supplier_mailing_address,
    calc_supplier_overdue_balance,
    compute_bill_totals,
    list_bills,
    resolve_bill_due_date,
    suppliers_dashboard_summary,
    validate_je_balanced,
)
from core.accounting_docs_serializers import BillCategoryLineWriteSerializer
from core.import_services.gl_transaction_router import _route_target_for_type
from core.models import Bill, Currency, Supplier
from datetime import date, timedelta


class ValidateJeBalancedTests(SimpleTestCase):
    def test_balanced_entry_passes(self):
        lines = [
            {"debit": Decimal("100.00"), "credit": Decimal("0")},
            {"debit": Decimal("0"), "credit": Decimal("100.00")},
        ]
        validate_je_balanced(lines)

    def test_unbalanced_entry_raises(self):
        lines = [
            {"debit": Decimal("100.00"), "credit": Decimal("0")},
            {"debit": Decimal("0"), "credit": Decimal("50.00")},
        ]
        with self.assertRaises(ValueError) as ctx:
            validate_je_balanced(lines)
        self.assertIn("not balanced", str(ctx.exception))

    def test_zero_total_raises(self):
        lines = [{"debit": Decimal("0"), "credit": Decimal("0")}]
        with self.assertRaises(ValueError):
            validate_je_balanced(lines)


class ComputeBillTotalsTests(SimpleTestCase):
    def test_sums_category_lines_exclusive(self):
        totals = compute_bill_totals(
            [{"amount": "100.00", "tax_rate_id": None}, {"amount": "50.00", "tax_rate_id": None}],
            [],
            amounts_are=Bill.AMOUNTS_EXCLUSIVE,
        )
        self.assertEqual(totals["subtotal"], Decimal("150.00"))
        self.assertEqual(totals["tax_total"], Decimal("0.00"))
        self.assertEqual(totals["total"], Decimal("150.00"))

    def test_item_line_qty_rate(self):
        totals = compute_bill_totals(
            [],
            [{"qty": "2", "rate": "25.00", "tax_rate_id": None}],
            amounts_are=Bill.AMOUNTS_EXCLUSIVE,
        )
        self.assertEqual(totals["total"], Decimal("50.00"))

    @patch("core.accounting_docs_services.ExpenseTaxRate.objects")
    def test_out_of_scope_ignores_tax_rate(self, mock_tax_rates):
        mock_tax_rates.filter.return_value.first.return_value = SimpleNamespace(rate_percent=Decimal("14.00"))
        totals = compute_bill_totals(
            [{"amount": "100.00", "tax_rate_id": 1}],
            [],
            amounts_are=Bill.AMOUNTS_OUT_OF_SCOPE,
        )
        self.assertEqual(totals["subtotal"], Decimal("100.00"))
        self.assertEqual(totals["tax_total"], Decimal("0.00"))
        self.assertEqual(totals["total"], Decimal("100.00"))


class SupplierMailingAddressTests(SimpleTestCase):
    def test_builds_multiline_address(self):
        supplier = SimpleNamespace(
            street_address_1="123 Main St",
            street_address_2="Suite 4",
            city="Cairo",
            province="Cairo",
            postal_code="11511",
            country="Egypt",
        )
        address = build_supplier_mailing_address(supplier)
        self.assertIn("123 Main St", address)
        self.assertIn("Suite 4", address)
        self.assertIn("Cairo", address)
        self.assertIn("Egypt", address)


class SupplierDisplayOpenBalanceTests(SimpleTestCase):
    def test_uses_live_open_bills_not_reported_snapshot(self) -> None:
        from core.accounting_docs_services import supplier_display_open_balance

        supplier = SimpleNamespace(
            id=1,
            reported_open_balance=Decimal("4650000.00"),
            currency_id=1,
            currency=SimpleNamespace(code="EGP"),
        )
        with patch(
            "core.accounting_docs_services.calc_supplier_open_balance",
            return_value=Decimal("-5130.00"),
        ) as mock_calc:
            balance = supplier_display_open_balance(supplier)
        mock_calc.assert_called_once_with(1)
        self.assertEqual(balance, Decimal("-5130.00"))

    def test_serialize_supplier_includes_balance_source(self) -> None:
        from core.accounting_docs_services import serialize_supplier

        supplier = SimpleNamespace(
            id=3,
            currency_id=1,
            currency=SimpleNamespace(code="EGP"),
            currency_locked=False,
            title="",
            first_name="",
            middle_name="",
            last_name="",
            suffix="",
            display_name="Acme",
            company_name="",
            email="",
            phone="",
            mobile="",
            fax="",
            other="",
            website="",
            email_cc="",
            email_bcc="",
            street_address_1="",
            street_address_2="",
            city="",
            province="",
            postal_code="",
            country="",
            notes="",
            business_id_no="",
            cost_rate_per_hr=None,
            billing_rate_per_hr=None,
            payment_term_id=None,
            account_no="",
            default_expense_category_id=None,
            is_active=True,
            updated_at=None,
            updated_by=None,
            reported_open_balance=Decimal("2500.00"),
        )
        with patch("core.accounting_docs_services.build_supplier_mailing_address", return_value=""):
            with patch(
                "core.accounting_docs_services.calc_supplier_open_balance",
                return_value=Decimal("2500.00"),
            ):
                data = serialize_supplier(supplier)
        self.assertEqual(data["open_balance"], "2500.00")
        self.assertEqual(data["open_balance_source"], "open_bills")


class SupplierFuzzyMatchTests(TestCase):
    def test_normalize_supplier_label_strips_currency_suffix(self) -> None:
        from core.reference_balance_services import normalize_supplier_label

        self.assertEqual(normalize_supplier_label("Fairmont Nile USD"), "fairmont nile")

    def test_resolve_supplier_matches_normalized_name(self) -> None:
        from core.reference_balance_services import resolve_supplier_for_qb_name

        currency, _ = Currency.objects.get_or_create(
            code="TST",
            defaults={"name": "Test", "conversion_rate_to_egp": "1"},
        )
        supplier = Supplier.objects.create(display_name="Parity Vendor Up Scale", currency=currency)
        matched = resolve_supplier_for_qb_name("Parity Vendor Up Scale USD")
        self.assertEqual(matched.id, supplier.id)

    def test_resolve_supplier_matches_account_no(self) -> None:
        from core.reference_balance_services import resolve_supplier_for_qb_name

        currency, _ = Currency.objects.get_or_create(
            code="TST2",
            defaults={"name": "Test2", "conversion_rate_to_egp": "1"},
        )
        supplier = Supplier.objects.create(
            display_name="Vendor X",
            account_no="V-9001",
            currency=currency,
        )
        matched = resolve_supplier_for_qb_name("Unknown Label", account_no="V-9001")
        self.assertEqual(matched.id, supplier.id)


class BillBalanceConversionTests(SimpleTestCase):
    @patch("core.accounting_docs_services._currency_rates_map")
    def test_converts_usd_bill_to_egp_supplier(self, mock_rates) -> None:
        mock_rates.return_value = {"USD": Decimal("50"), "EGP": Decimal("1")}
        bill = SimpleNamespace(
            currency_id=1,
            currency=SimpleNamespace(code="USD"),
            exchange_rate=Decimal("50"),
        )
        converted = _bill_balance_in_currency(Decimal("100.00"), bill, "EGP", rates_by_code=mock_rates.return_value)
        self.assertEqual(converted, Decimal("5000.00"))


class AggregateBillsByCurrencyEgpTests(SimpleTestCase):
    @patch("core.accounting_docs_services._currency_rates_map")
    def test_uses_bill_exchange_rate_for_egp_total(self, mock_rates) -> None:
        mock_rates.return_value = {"USD": Decimal("40"), "EGP": Decimal("1")}
        bill = SimpleNamespace(
            currency_id=1,
            currency=SimpleNamespace(code="USD"),
            exchange_rate=Decimal("50"),
            balance_due=Decimal("100.00"),
        )
        qs = Mock()
        qs.select_related.return_value = [bill]
        result = _aggregate_bills_by_currency_egp(qs)
        self.assertEqual(result["by_currency"]["USD"], "100.00")
        self.assertEqual(result["egp_total"], "5000.00")
        self.assertEqual(result["count"], 1)


class SuppliersDashboardSummaryTests(TestCase):
    @patch("core.accounting_docs_services._currency_rates_map")
    @patch("core.accounting_docs_services._rollup_supplier_ap_summary")
    @patch("core.accounting_docs_services._aggregate_paid_last_30_to_egp")
    @patch("core.accounting_docs_services._supplier_open_balances_reconciliation_egp")
    def test_suppliers_dashboard_summary(
        self,
        mock_reconciliation,
        mock_paid,
        mock_rollup,
        mock_rates,
    ) -> None:
        mock_rates.return_value = {"EGP": Decimal("1"), "USD": Decimal("50")}
        mock_rollup.return_value = {
            "overdue": {"by_currency": {"EGP": "500.00"}, "count": 3, "egp_total": "500.00"},
            "open_bills": {"by_currency": {"USD": "100.00"}, "count": 1, "egp_total": "5000.00"},
            "vendor_credits": {"by_currency": {"EGP": "-250.00"}, "count": 2, "egp_total": "-250.00"},
            "bills_owed_egp": Decimal("5500.00"),
            "net_ap_egp": Decimal("5250.00"),
            "vendor_credits_egp": "-250.00",
        }
        mock_paid.return_value = {"by_currency": {"EGP": "75.00"}, "count": 1, "egp_total": "75.00"}
        mock_reconciliation.return_value = Decimal("5250.00")

        result = suppliers_dashboard_summary()

        self.assertEqual(result["display_currency"], "EGP")
        self.assertEqual(result["reconciliation"]["supplier_open_balances_egp"], "5250.00")
        self.assertEqual(result["reconciliation"]["bills_owed_egp"], "5500.00")
        self.assertEqual(result["reconciliation"]["vendor_credits_egp"], "-250.00")
        self.assertEqual(result["vendor_credits"]["count"], 2)
        self.assertFalse(result["import_surplus_warning"])
        self.assertEqual(result["unpaid"]["overdue"]["count"], 3)
        self.assertEqual(result["unpaid"]["open_bills"]["count"], 1)

    @patch("core.accounting_docs_services._currency_rates_map")
    @patch("core.accounting_docs_services._aggregate_paid_last_30_to_egp")
    @patch("core.accounting_docs_services._rollup_supplier_ap_summary")
    @patch("core.accounting_docs_services._supplier_open_balances_reconciliation_egp")
    def test_import_surplus_warning_when_many_credits_no_bills_owed(
        self, mock_reconciliation, mock_rollup, mock_paid, mock_rates
    ) -> None:
        mock_rates.return_value = {"EGP": Decimal("1")}
        mock_rollup.return_value = {
            "overdue": {"by_currency": {}, "count": 0, "egp_total": "0.00"},
            "open_bills": {"by_currency": {}, "count": 0, "egp_total": "0.00"},
            "vendor_credits": {"by_currency": {"EGP": "-100.00"}, "count": 60, "egp_total": "-100.00"},
            "bills_owed_egp": Decimal("0"),
            "net_ap_egp": Decimal("-100.00"),
            "vendor_credits_egp": "-100.00",
        }
        mock_paid.return_value = {"by_currency": {}, "count": 0, "egp_total": "0.00"}
        mock_reconciliation.return_value = Decimal("-100.00")
        result = suppliers_dashboard_summary()
        self.assertTrue(result["import_surplus_warning"])


class ResolveBillDueDateTests(SimpleTestCase):
    def test_net_30_when_no_term(self) -> None:
        supplier = SimpleNamespace(payment_term_id=None)
        bill_date = date(2025, 1, 15)
        due = resolve_bill_due_date(bill_date, supplier)
        self.assertEqual(due, bill_date + timedelta(days=30))

    def test_explicit_due_date_wins(self) -> None:
        supplier = SimpleNamespace(payment_term_id=None)
        explicit = date(2025, 6, 1)
        due = resolve_bill_due_date(date(2025, 1, 1), supplier, explicit_due=explicit)
        self.assertEqual(due, explicit)


class BillCategoryLineSerializerTests(SimpleTestCase):
    def test_chart_account_clears_category_id(self) -> None:
        with patch("core.models.BankAccount.objects.filter") as mock_filter:
            mock_filter.return_value.exists.return_value = True
            ser = BillCategoryLineWriteSerializer(
                data={"chart_account_id": 128, "category_id": 128, "amount": "100.00"}
            )
            self.assertTrue(ser.is_valid(), ser.errors)
            self.assertIsNone(ser.validated_data.get("category_id"))
            self.assertEqual(ser.validated_data["chart_account_id"], 128)


class GlBillRouteTests(SimpleTestCase):
    def test_bill_type_routes_to_bill_document(self) -> None:
        meta = _route_target_for_type("Bill")
        self.assertEqual(meta["target_document"], "bill")
        self.assertIn("Bills page", meta["linked_summary"])


class ListBillsUnpaidFilterTests(TestCase):
    def setUp(self) -> None:
        self.currency_egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={
                "name": "Egyptian Pound",
                "conversion_rate_to_egp": Decimal("1.0000"),
                "is_fixed": True,
                "is_active": True,
            },
        )
        self.supplier = Supplier.objects.create(
            currency=self.currency_egp,
            display_name="Benben Aswan Hotel-1",
            is_active=True,
        )

    def test_unpaid_filter_excludes_vendor_credits_and_zero_balance(self) -> None:
        Bill.objects.create(
            supplier=self.supplier,
            currency=self.currency_egp,
            bill_date=date(2026, 1, 10),
            due_date=date(2026, 1, 10),
            bill_no="OPEN-1",
            total=Decimal("1000.00"),
            balance_due=Decimal("1000.00"),
            status=Bill.STATUS_OPEN,
        )
        Bill.objects.create(
            supplier=self.supplier,
            currency=self.currency_egp,
            bill_date=date(2026, 1, 11),
            due_date=date(2026, 1, 11),
            bill_no="CREDIT-1",
            total=Decimal("-5130.00"),
            balance_due=Decimal("-5130.00"),
            status=Bill.STATUS_OPEN,
        )
        Bill.objects.create(
            supplier=self.supplier,
            currency=self.currency_egp,
            bill_date=date(2026, 1, 12),
            due_date=date(2026, 1, 12),
            bill_no="PAID-ZERO",
            total=Decimal("500.00"),
            balance_due=Decimal("0.00"),
            status=Bill.STATUS_PAID,
        )
        result = list_bills(
            filters={"status": "unpaid", "supplier_id": self.supplier.id},
            page=1,
            limit=20,
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["bill_no"], "OPEN-1")
