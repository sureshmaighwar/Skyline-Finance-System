"""Tests for bank register services."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT, TRANSACTION_KIND_EXPENSE, TRANSACTION_KIND_PAYMENT

from core.bank_services import (
    REGISTER_DEFAULT_ORDERING,
    _apply_running_balance,
    _build_receptionist_memo,
    _compute_balance_map_chronological,
    _resolve_register_ordering,
    _sort_light_items,
    default_side_for_kind,
)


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


class RegisterBalanceMapTests(SimpleTestCase):
    def _items(self) -> list[dict]:
        return [
            {
                "kind": "manual",
                "entry_id": 1,
                "entry_date": "2026-06-01",
                "recorded_at": "2026-06-01T10:00:00",
                "debit": "100.00",
                "credit": "",
            },
            {
                "kind": "manual",
                "entry_id": 2,
                "entry_date": "2026-06-02",
                "recorded_at": "2026-06-02T10:00:00",
                "debit": "50.00",
                "credit": "",
            },
            {
                "kind": "manual",
                "entry_id": 3,
                "entry_date": "2026-06-03",
                "recorded_at": "2026-06-03T10:00:00",
                "debit": "",
                "credit": "25.00",
            },
        ]

    def test_balance_map_newest_row_gets_ending_balance(self) -> None:
        items = self._items()
        balance_map, ending = _compute_balance_map_chronological(items, Decimal("1000"))
        self.assertEqual(ending, Decimal("1125.00"))
        self.assertEqual(balance_map[("manual", 3)], "1125.00")
        newest_first = _sort_light_items(items, "-entry_date")
        self.assertEqual(newest_first[0]["entry_id"], 3)
        self.assertEqual(balance_map[("manual", newest_first[0]["entry_id"])], str(ending))

    def test_balance_map_page_two_not_reset_to_opening(self) -> None:
        items = self._items()
        balance_map, _ = _compute_balance_map_chronological(items, Decimal("1000"))
        display = _sort_light_items(items, "-entry_date")
        page_two = display[2:3]
        self.assertEqual(len(page_two), 1)
        self.assertEqual(page_two[0]["entry_id"], 1)
        self.assertEqual(balance_map[("manual", 1)], "1100.00")

    def test_merged_register_respects_desc_entry_date(self) -> None:
        items = self._items()
        sorted_items = _sort_light_items(items, "-entry_date")
        self.assertEqual([i["entry_id"] for i in sorted_items], [3, 2, 1])

    def test_resolve_register_ordering_defaults_newest_first(self) -> None:
        self.assertEqual(_resolve_register_ordering({}), REGISTER_DEFAULT_ORDERING)
        self.assertEqual(_resolve_register_ordering({"ordering": "code"}), REGISTER_DEFAULT_ORDERING)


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
