"""Tests that COA QuickBooks reference balance (starting_balance) stays static after register activity."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import TestCase

from core.bank_constants import SIDE_DEBIT
from core.bank_services import compute_account_balance
from core.models import BankAccount, BankRegisterEntry, BankTransactionType, Currency


class CoaReferenceBalanceGuardTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.account = BankAccount.objects.create(
            code=f"COA{date.today().strftime('%H%M%S')}",
            name="COA Guard Bank",
            account_type="bank",
            currency=self.currency,
            reference_balance=Decimal("102497.44"),
            starting_balance=Decimal("0"),
        )
        self.payment_type, _ = BankTransactionType.objects.get_or_create(
            name="Payment",
            defaults={"kind": "payment", "is_active": True},
        )

    def test_register_activity_updates_live_balance_not_reference_balance(self) -> None:
        ref_balance = Decimal("102497.44")
        BankRegisterEntry.objects.create(
            bank_account=self.account,
            entry_date=date(2026, 6, 14),
            transaction_type=self.payment_type,
            side=SIDE_DEBIT,
            amount=Decimal("500.00"),
            memo="Deposit test",
            source_type=BankRegisterEntry.SOURCE_MANUAL,
        )
        self.account.refresh_from_db()
        self.assertEqual(self.account.reference_balance, ref_balance)
        self.assertEqual(self.account.starting_balance, Decimal("0"))
        live = compute_account_balance(self.account)
        self.assertEqual(live, Decimal("500.00"))

    def test_manual_register_row_does_not_mutate_reference_balance(self) -> None:
        ref_balance = Decimal("102497.44")
        BankRegisterEntry.objects.create(
            bank_account=self.account,
            entry_date=date(2026, 6, 15),
            transaction_type=self.payment_type,
            side=SIDE_DEBIT,
            amount=Decimal("250.00"),
            memo="Manual deposit",
            source_type=BankRegisterEntry.SOURCE_MANUAL,
        )
        self.account.refresh_from_db()
        self.assertEqual(self.account.reference_balance, ref_balance)
        self.assertEqual(self.account.starting_balance, Decimal("0"))
