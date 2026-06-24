"""Tests that foreign-currency COA accounts sync their QuickBooks reference balance
to the foreign register rollup (not the EGP equivalent), even when the account is
absent from the FX Summary sheet (e.g. BM Bank USD)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import TestCase

from core.coa_balance_validation_services import _coa_reference_sync_target
from core.models import BankAccount, Currency


class CoaReferenceSyncForeignTests(TestCase):
    def setUp(self) -> None:
        self.egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": "48.0"},
        )

    def _usd_account(self, code: str) -> BankAccount:
        return BankAccount.objects.create(
            code=code,
            name="BM Bank USD",
            account_type="bank",
            currency=self.usd,
            reference_balance=Decimal("650000.00"),  # stale EGP equivalent
            starting_balance=Decimal("0"),
        )

    def test_foreign_account_absent_from_fx_summary_targets_foreign_rollup(self) -> None:
        account = self._usd_account(f"BMBANKUSD{date.today().strftime('%H%M%S')}")
        live_foreign = Decimal("13635.00")

        target, live, source = _coa_reference_sync_target(
            account,
            gl_summary={},
            fx_summary={},  # BMBANKUSD not present in FX Summary
            all_deltas={account.id: live_foreign},
            gl_deltas={},
            tolerance=Decimal("0.01"),
        )

        self.assertEqual(source, "foreign_register_rollup")
        self.assertEqual(target, live_foreign)
        self.assertEqual(live, live_foreign)
        self.assertNotEqual(target, account.reference_balance)

    def test_foreign_account_present_in_fx_summary_uses_summary_value(self) -> None:
        code = f"FXUSD{date.today().strftime('%H%M%S')}"
        account = self._usd_account(code)
        summary_foreign = Decimal("13635.00")

        target, _live, source = _coa_reference_sync_target(
            account,
            gl_summary={},
            fx_summary={code: summary_foreign},
            all_deltas={account.id: Decimal("13635.00")},
            gl_deltas={},
            tolerance=Decimal("0.01"),
        )

        self.assertEqual(source, "fx_summary")
        self.assertEqual(target, summary_foreign)

    def test_foreign_account_register_mismatch_with_summary_is_skipped(self) -> None:
        code = f"FXUSD2{date.today().strftime('%H%M%S')}"
        account = self._usd_account(code)

        target, _live, source = _coa_reference_sync_target(
            account,
            gl_summary={},
            fx_summary={code: Decimal("99999.00")},
            all_deltas={account.id: Decimal("13635.00")},
            gl_deltas={},
            tolerance=Decimal("0.01"),
        )

        self.assertIsNone(target)
        self.assertEqual(source, "fx_summary_mismatch")
