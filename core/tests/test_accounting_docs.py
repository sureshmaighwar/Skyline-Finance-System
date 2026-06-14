"""Tests for accounting documents business logic."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from core.accounting_docs_services import (
    build_supplier_mailing_address,
    compute_bill_totals,
    suppliers_dashboard_summary,
    validate_je_balanced,
)
from core.models import Bill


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


class SuppliersDashboardSummaryTests(SimpleTestCase):
    @patch("core.accounting_docs_services.Currency.objects")
    @patch("core.accounting_docs_services.BillPayment.objects")
    @patch("core.accounting_docs_services._aggregate_money_by_currency")
    @patch("core.accounting_docs_services.Bill.objects")
    def test_suppliers_dashboard_summary(self, mock_bill, mock_agg, mock_payment, mock_currency) -> None:
        overdue_qs = Mock()
        open_bills_qs = Mock()
        open_base = Mock()
        filter_chain = Mock()
        filter_chain.exclude.return_value = open_bills_qs
        open_base.filter.side_effect = [overdue_qs, filter_chain]
        mock_bill.filter.return_value = open_base

        mock_agg.side_effect = [
            {"by_currency": {"USD": "100.00"}, "count": 1, "egp_total": "5000.00"},
            {"by_currency": {"EGP": "250.00"}, "count": 2, "egp_total": "250.00"},
        ]

        egp = SimpleNamespace(code="EGP", conversion_rate_to_egp=Decimal("1"))
        mock_currency.filter.return_value.first.return_value = egp
        mock_payment.filter.return_value.select_related.return_value = [
            SimpleNamespace(currency_id=1, currency=egp, total_amount=Decimal("75.00")),
        ]

        result = suppliers_dashboard_summary()

        self.assertEqual(result["unbilled"]["count"], 0)
        self.assertEqual(result["unpaid"]["overdue"]["count"], 1)
        self.assertEqual(result["unpaid"]["overdue"]["by_currency"]["USD"], "100.00")
        self.assertEqual(result["unpaid"]["open_bills"]["count"], 2)
        self.assertEqual(result["unpaid"]["open_bills"]["by_currency"]["EGP"], "250.00")
        self.assertEqual(result["paid_last_30"]["count"], 1)
        self.assertEqual(result["paid_last_30"]["by_currency"]["EGP"], "75.00")
        mock_agg.assert_any_call(overdue_qs)
        mock_agg.assert_any_call(open_bills_qs)
