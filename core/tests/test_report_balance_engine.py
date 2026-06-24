"""Tests for the EGP (home-currency) report balance engine."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from core.financial_reports.report_balance_engine import (
    _egp_signed_delta,
    _egp_starting_balance,
    account_balance_as_of,
    bulk_balances_as_of,
    bulk_register_deltas,
    trial_balance_debit_credit,
)


class TrialBalanceSplitTests(SimpleTestCase):
    def test_credit_normal_section(self) -> None:
        debit, credit = trial_balance_debit_credit("LIABILITY", Decimal("125.50"))
        self.assertEqual(debit, Decimal("0"))
        self.assertEqual(credit, Decimal("125.50"))

    def test_debit_normal_section(self) -> None:
        debit, credit = trial_balance_debit_credit("ASSET", Decimal("75.00"))
        self.assertEqual(debit, Decimal("75.00"))
        self.assertEqual(credit, Decimal("0"))


class EgpSignedDeltaTests(SimpleTestCase):
    def test_debit_is_positive(self) -> None:
        entry = SimpleNamespace(side="debit", amount=Decimal("10.00"))
        self.assertEqual(_egp_signed_delta(entry), Decimal("10.00"))

    def test_credit_is_negative(self) -> None:
        entry = SimpleNamespace(side="credit", amount=Decimal("10.00"))
        self.assertEqual(_egp_signed_delta(entry), Decimal("-10.00"))

    def test_uses_egp_amount_not_foreign(self) -> None:
        # A foreign account row still contributes its stored EGP amount, never the
        # native foreign_amount, so consolidated reports stay in home currency.
        entry = SimpleNamespace(side="debit", amount=Decimal("5000.00"), foreign_amount=Decimal("100.00"))
        self.assertEqual(_egp_signed_delta(entry), Decimal("5000.00"))


class StartingBalanceTests(SimpleTestCase):
    def test_home_currency_account_keeps_starting(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="EGP"), starting_balance=Decimal("250.00"))
        self.assertEqual(_egp_starting_balance(account), Decimal("250.00"))

    def test_foreign_account_starting_excluded(self) -> None:
        account = SimpleNamespace(currency_id=2, currency=SimpleNamespace(code="USD"), starting_balance=Decimal("99.00"))
        self.assertEqual(_egp_starting_balance(account), Decimal("0"))


class BulkRegisterDeltasTests(SimpleTestCase):
    @patch("core.financial_reports.report_balance_engine.BankRegisterEntry")
    def test_sums_signed_egp_amounts(self, mock_entry: MagicMock) -> None:
        rows = [
            SimpleNamespace(bank_account_id=1, side="debit", amount=Decimal("10.00")),
            SimpleNamespace(bank_account_id=1, side="credit", amount=Decimal("4.00")),
        ]
        base_qs = mock_entry.objects.filter.return_value.only.return_value
        base_qs.filter.return_value = base_qs
        base_qs.iterator.return_value = rows
        deltas = bulk_register_deltas([1], as_of=date(2026, 6, 20))
        self.assertEqual(deltas[1], Decimal("6.00"))


class BalanceAsOfTests(SimpleTestCase):
    @patch("core.financial_reports.report_balance_engine.bulk_register_deltas")
    def test_account_balance_adds_egp_starting(self, mock_deltas: MagicMock) -> None:
        account = SimpleNamespace(
            id=5, currency_id=1, currency=SimpleNamespace(code="EGP"), starting_balance=Decimal("100.00")
        )
        mock_deltas.return_value = {5: Decimal("12.34")}
        balance = account_balance_as_of(account, date(2026, 6, 20))
        self.assertEqual(balance, Decimal("112.34"))

    @patch("core.financial_reports.report_balance_engine.bulk_register_deltas")
    @patch("core.financial_reports.report_balance_engine.BankAccount")
    def test_bulk_balances_batch(self, mock_account: MagicMock, mock_deltas: MagicMock) -> None:
        account = SimpleNamespace(
            id=7, currency_id=1, currency=SimpleNamespace(code="EGP"), starting_balance=Decimal("1.00")
        )
        mock_account.objects.filter.return_value.select_related.return_value = [account]
        mock_deltas.return_value = {7: Decimal("2.00")}
        balances = bulk_balances_as_of([7], date(2026, 6, 20))
        self.assertEqual(balances[7], Decimal("3.00"))
