"""Tests for expense business logic and validation."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from core.expense_serializers import ExpenseCreateUpdateSerializer
from core.expense_services import compute_expense_totals, compute_line_totals
from core.models import Expense


class ComputeLineTotalsTests(SimpleTestCase):
    def test_exclusive_adds_tax_on_top(self):
        sub, tax, total = compute_line_totals(Decimal("1000"), Decimal("14"), Expense.TAX_EXCLUSIVE)
        self.assertEqual(sub, Decimal("1000.00"))
        self.assertEqual(tax, Decimal("140.00"))
        self.assertEqual(total, Decimal("1140.00"))

    def test_inclusive_extracts_tax_from_gross(self):
        sub, tax, total = compute_line_totals(Decimal("1000"), Decimal("14"), Expense.TAX_INCLUSIVE)
        self.assertEqual(total, Decimal("1000.00"))
        self.assertEqual(tax, Decimal("122.81"))
        self.assertEqual(sub, Decimal("877.19"))

    def test_out_of_scope_zero_tax(self):
        sub, tax, total = compute_line_totals(Decimal("1000"), Decimal("14"), Expense.TAX_OUT_OF_SCOPE)
        self.assertEqual(sub, Decimal("1000.00"))
        self.assertEqual(tax, Decimal("0.00"))
        self.assertEqual(total, Decimal("1000.00"))


class ComputeExpenseTotalsTests(SimpleTestCase):
    def test_sums_lines_without_db(self):
        currency = SimpleNamespace(code="EGP", conversion_rate_to_egp=Decimal("1.0000"))
        totals = compute_expense_totals(
            [{"amount": "1000", "tax_rate_id": None}],
            tax_mode=Expense.TAX_EXCLUSIVE,
            currency=currency,
        )
        self.assertEqual(totals["subtotal"], Decimal("1000.00"))
        self.assertEqual(totals["tax_total"], Decimal("0.00"))
        self.assertEqual(totals["total"], Decimal("1000.00"))
        self.assertEqual(totals["total_egp"], Decimal("1000.00"))


class ExpenseCreateUpdateSerializerTests(SimpleTestCase):
    def test_accepts_neither_payee_nor_supplier(self):
        ser = ExpenseCreateUpdateSerializer(
            data={
                "payment_account_id": 1,
                "payment_date": "2026-01-01",
                "currency_id": 1,
                "lines": [{"category_id": 1, "amount": "100.00"}],
            }
        )
        self.assertTrue(ser.is_valid(), ser.errors)

    def test_accepts_supplier_without_payee(self):
        ser = ExpenseCreateUpdateSerializer(
            data={
                "supplier_id": 1,
                "payment_account_id": 1,
                "payment_date": "2026-01-01",
                "currency_id": 1,
                "lines": [{"category_id": 1, "amount": "100.00"}],
            }
        )
        self.assertTrue(ser.is_valid(), ser.errors)

    def test_accepts_chart_account_id_without_category(self):
        ser = ExpenseCreateUpdateSerializer(
            data={
                "payment_account_id": 1,
                "payment_date": "2026-01-01",
                "currency_id": 1,
                "lines": [{"chart_account_id": 5, "category_id": None, "amount": "100.00"}],
            }
        )
        self.assertTrue(ser.is_valid(), ser.errors)

    def test_requires_category(self):
        ser = ExpenseCreateUpdateSerializer(
            data={
                "payee_room_id": 1,
                "payment_account_id": 1,
                "payment_date": "2026-01-01",
                "currency_id": 1,
                "lines": [{"amount": "100.00"}],
            }
        )
        self.assertFalse(ser.is_valid())
        self.assertIn("lines", ser.errors)

    def test_requires_positive_amount(self):
        ser = ExpenseCreateUpdateSerializer(
            data={
                "payee_room_id": 1,
                "payment_account_id": 1,
                "payment_date": "2026-01-01",
                "currency_id": 1,
                "lines": [{"category_id": 1, "amount": "0.00"}],
            }
        )
        self.assertFalse(ser.is_valid())
        self.assertIn("lines", ser.errors)

    def test_valid_payload(self):
        ser = ExpenseCreateUpdateSerializer(
            data={
                "payee_room_id": 1,
                "payment_account_id": 1,
                "payment_date": "2026-01-01",
                "currency_id": 1,
                "lines": [{"category_id": 1, "amount": "250.50"}],
            }
        )
        self.assertTrue(ser.is_valid(), ser.errors)


class CategorySummaryTests(SimpleTestCase):
    def test_prefers_chart_account_label(self) -> None:
        from core.expense_services import _category_summary

        line = SimpleNamespace(
            category_id=None,
            category=None,
            chart_account_id=5,
            chart_account=SimpleNamespace(code="51106", name="visa"),
        )
        self.assertEqual(_category_summary([line]), "51106 visa")

    def test_split_when_multiple_chart_accounts(self) -> None:
        from core.expense_services import _category_summary

        lines = [
            SimpleNamespace(
                category_id=None,
                category=None,
                chart_account_id=1,
                chart_account=SimpleNamespace(code="51106", name="visa"),
            ),
            SimpleNamespace(
                category_id=None,
                category=None,
                chart_account_id=2,
                chart_account=SimpleNamespace(code="61001", name="misc"),
            ),
        ]
        self.assertEqual(_category_summary(lines), "Split")
