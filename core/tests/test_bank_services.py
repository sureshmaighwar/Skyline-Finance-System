"""Tests for bank register services."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT, TRANSACTION_KIND_EXPENSE, TRANSACTION_KIND_PAYMENT

from core.bank_services import _apply_running_balance, _build_receptionist_memo, default_side_for_kind


class DefaultSideForKindTests(SimpleTestCase):
    def test_expense_is_credit(self):
        self.assertEqual(default_side_for_kind(TRANSACTION_KIND_EXPENSE), SIDE_CREDIT)

    def test_payment_is_debit(self):
        self.assertEqual(default_side_for_kind(TRANSACTION_KIND_PAYMENT), SIDE_DEBIT)


class RunningBalanceTests(SimpleTestCase):
    def test_debit_increases_balance(self):
        rows = [{"debit": "100.00", "credit": ""}, {"debit": "", "credit": "25.00"}]
        ending = _apply_running_balance(rows, Decimal("1000"))
        self.assertEqual(rows[0]["balance"], "1100.00")
        self.assertEqual(rows[1]["balance"], "1075.00")
        self.assertEqual(ending, Decimal("1075.00"))

    def test_arabic_memo_preserved_in_row(self):
        memo = "دفع نقدي للوحدة 8"
        rows = [{"debit": "50.00", "credit": "", "memo": memo}]
        _apply_running_balance(rows, Decimal("0"))
        self.assertEqual(rows[0]["memo"], memo)


class ReceptionistMemoTests(SimpleTestCase):
    def test_build_receptionist_memo_arabic(self):
        memo = _build_receptionist_memo(
            night_date=date(2026, 5, 20),
            room_name="Unit 8",
            amount_egp=Decimal("500.00"),
            remaining_nights=2,
            remaining_amount=Decimal("1000.00"),
        )
        self.assertIn("محجوز من", memo)
        self.assertIn("20/05/2026", memo)
        self.assertIn("21/05/2026", memo)
        self.assertIn("Unit 8", memo)
