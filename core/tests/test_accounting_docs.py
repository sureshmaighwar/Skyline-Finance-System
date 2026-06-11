"""Tests for accounting documents business logic."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from core.accounting_docs_services import (
    build_supplier_mailing_address,
    compute_bill_totals,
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
