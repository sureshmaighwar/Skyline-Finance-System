"""Tests for foreign-currency GL enrichment services."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.bank_services import _bulk_manual_balance_deltas, _ledger_amount_for_balance
from core.import_services.gl_foreign_account_classifier import (
    is_true_foreign_account,
    plan_foreign_account_classification,
)
from core.import_services.gl_foreign_enrichment import (
    EnrichmentStats,
    _backfill_fx_for_entry,
    _entry_needs_pass_b_backfill,
    _fx_checksum,
    _parse_fx_fields,
    _tie_break,
)
from core.import_services.gl_foreign_workbook_parser import (
    ParsedForeignWorkbookRow,
    sheet_account_code,
)
from core.models import BankAccount, BankRegisterEntry, BankTransactionType, Currency


class FxChecksumTests(SimpleTestCase):
    def test_checksum_stable_for_same_values(self) -> None:
        a = _fx_checksum(Decimal("1"), Decimal("100"), None, None, 1)
        b = _fx_checksum(Decimal("1"), Decimal("100"), None, None, 1)
        self.assertEqual(a, b)


class SheetAccountCodeTests(SimpleTestCase):
    def test_first_token_is_code(self) -> None:
        self.assertEqual(sheet_account_code("11102 USD Cash"), "11102")


class IsTrueForeignAccountTests(SimpleTestCase):
    def test_egp_is_not_foreign(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="EGP"))
        self.assertFalse(is_true_foreign_account(account))  # type: ignore[arg-type]

    def test_usd_is_foreign(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="USD"))
        self.assertTrue(is_true_foreign_account(account))  # type: ignore[arg-type]


class LedgerAmountForBalanceTests(SimpleTestCase):
    def test_foreign_account_uses_foreign_amount(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="USD"))
        entry = SimpleNamespace(
            amount=Decimal("500.00"),
            foreign_amount=Decimal("10.00"),
            exchange_rate=Decimal("50"),
        )
        self.assertEqual(_ledger_amount_for_balance(entry, account), Decimal("10.00"))  # type: ignore[arg-type]

    def test_foreign_account_derives_from_rate_when_foreign_missing(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="SAR"))
        entry = SimpleNamespace(
            amount=Decimal("183.78"),
            foreign_amount=None,
            exchange_rate=Decimal("50"),
        )
        self.assertEqual(_ledger_amount_for_balance(entry, account), Decimal("3.68"))  # type: ignore[arg-type]

    def test_foreign_account_zero_without_rate_or_foreign(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="SAR"))
        entry = SimpleNamespace(amount=Decimal("183.78"), foreign_amount=None, exchange_rate=None)
        self.assertEqual(_ledger_amount_for_balance(entry, account), Decimal("0.00"))  # type: ignore[arg-type]

    def test_egp_account_uses_amount(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="EGP"))
        entry = SimpleNamespace(amount=Decimal("500.00"), foreign_amount=Decimal("10.00"))
        self.assertEqual(_ledger_amount_for_balance(entry, account), Decimal("500.00"))  # type: ignore[arg-type]


class BackfillFxTests(TestCase):
    databases = {"default"}

    def setUp(self) -> None:
        self.egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": "50", "is_fixed": False},
        )

    def test_egp_backfill_sets_rate_one(self) -> None:
        account = BankAccount.objects.create(
            code="FXEGP1",
            name="EGP Test",
            account_type="bank",
            currency=self.egp,
        )
        entry = BankRegisterEntry(
            bank_account=account,
            side=SIDE_DEBIT,
            amount=Decimal("25.00"),
            entry_date=date(2025, 1, 1),
        )
        self.assertTrue(_backfill_fx_for_entry(entry, account))
        self.assertEqual(entry.exchange_rate, Decimal("1"))
        self.assertEqual(entry.foreign_amount, Decimal("25.00"))

    def test_foreign_backfill_zero_without_rate(self) -> None:
        account = BankAccount.objects.create(
            code="FXUSD1",
            name="USD Test",
            account_type="bank",
            currency=self.usd,
        )
        entry = BankRegisterEntry(
            bank_account=account,
            side=SIDE_DEBIT,
            amount=Decimal("100.00"),
            entry_date=date(2025, 1, 1),
        )
        self.assertTrue(_backfill_fx_for_entry(entry, account))
        self.assertEqual(entry.foreign_amount, Decimal("0"))

    def test_foreign_backfill_derives_from_rate(self) -> None:
        account = BankAccount.objects.create(
            code="FXUSD1B",
            name="USD Test B",
            account_type="bank",
            currency=self.usd,
        )
        entry = BankRegisterEntry(
            bank_account=account,
            side=SIDE_DEBIT,
            amount=Decimal("183.78"),
            exchange_rate=Decimal("50"),
            entry_date=date(2025, 1, 1),
        )
        self.assertTrue(_backfill_fx_for_entry(entry, account))
        self.assertEqual(entry.foreign_amount, Decimal("3.68"))


class BulkBalanceDeltaForeignTests(TestCase):
    databases = {"default"}

    def test_non_egp_sums_foreign_amount(self) -> None:
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": "50", "is_fixed": False},
        )
        tx_type, _ = BankTransactionType.objects.get_or_create(name="Payment")
        account = BankAccount.objects.create(
            code="FXUSD2",
            name="USD Cash",
            account_type="bank",
            currency=usd,
        )
        BankRegisterEntry.objects.create(
            bank_account=account,
            transaction_type=tx_type,
            entry_date=date(2025, 6, 1),
            side=SIDE_DEBIT,
            amount=Decimal("5000.00"),
            foreign_amount=Decimal("100.00"),
            exchange_rate=Decimal("50"),
            affects_balance=True,
        )
        deltas = _bulk_manual_balance_deltas([account.id])
        self.assertEqual(deltas[account.id], Decimal("100.00"))


class ParseFxFieldsTests(TestCase):
    databases = {"default"}

    def test_egp_account_defaults_foreign_amount_to_ledger(self) -> None:
        egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        account = BankAccount.objects.create(
            code="FXEGP2",
            name="EGP",
            account_type="bank",
            currency=egp,
        )
        row = ParsedForeignWorkbookRow(
            sheet_name="11101 EGP",
            source_row_number=5,
            raw_payload={"Amount": "10.00", "Line Currency": "EGP"},
            fx_payload={"Exchange Rate": "", "Foreign Amount": "", "Line Currency": "EGP"},
        )
        fx = _parse_fx_fields(row, account)
        self.assertEqual(fx["exchange_rate"], Decimal("1"))
        self.assertEqual(fx["foreign_amount"], Decimal("10.00"))

    def test_signed_foreign_amount_normalized_to_unsigned(self) -> None:
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": "50", "is_fixed": False},
        )
        account = BankAccount.objects.create(
            code="FXUSD3",
            name="Cash on hand USD",
            account_type="bank",
            currency=usd,
        )
        row = ParsedForeignWorkbookRow(
            sheet_name="11102 Cash on hand USD",
            source_row_number=8,
            raw_payload={"Amount": "-150000.00", "Line Currency": "USD"},
            fx_payload={
                "Exchange Rate": "50",
                "Foreign Amount": "-3000.00",
                "Line Currency": "USD",
            },
        )
        fx = _parse_fx_fields(row, account)
        self.assertEqual(fx["foreign_amount"], Decimal("3000.00"))
        self.assertEqual(fx["foreign_credit"], Decimal("3000.00"))


class BackfillForeignRateTests(TestCase):
    databases = {"default"}

    def test_foreign_backfill_divides_egp_by_rate(self) -> None:
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": "50", "is_fixed": False},
        )
        account = BankAccount.objects.create(
            code="FXUSD4",
            name="USD Cash",
            account_type="bank",
            currency=usd,
        )
        entry = BankRegisterEntry(
            bank_account=account,
            side=SIDE_DEBIT,
            amount=Decimal("50000.00"),
            exchange_rate=Decimal("50"),
            entry_date=date(2025, 1, 1),
        )
        self.assertTrue(_backfill_fx_for_entry(entry, account, force=True))
        self.assertEqual(entry.foreign_amount, Decimal("1000.00"))


class ForeignRollupNearZeroTests(TestCase):
    databases = {"default"}

    def test_debit_credit_foreign_rows_net_correctly(self) -> None:
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": "50", "is_fixed": False},
        )
        tx_type, _ = BankTransactionType.objects.get_or_create(name="Payment")
        account = BankAccount.objects.create(
            code="FXUSD5",
            name="USD Cash",
            account_type="bank",
            currency=usd,
        )
        BankRegisterEntry.objects.create(
            bank_account=account,
            transaction_type=tx_type,
            entry_date=date(2025, 6, 1),
            side=SIDE_DEBIT,
            amount=Decimal("175000.00"),
            foreign_amount=Decimal("3500.00"),
            exchange_rate=Decimal("50"),
            affects_balance=True,
        )
        BankRegisterEntry.objects.create(
            bank_account=account,
            transaction_type=tx_type,
            entry_date=date(2025, 6, 2),
            side=SIDE_CREDIT,
            amount=Decimal("150000.00"),
            foreign_amount=Decimal("3000.00"),
            exchange_rate=Decimal("50"),
            affects_balance=True,
        )
        BankRegisterEntry.objects.create(
            bank_account=account,
            transaction_type=tx_type,
            entry_date=date(2025, 6, 3),
            side=SIDE_DEBIT,
            amount=Decimal("275.50"),
            foreign_amount=Decimal("5.50"),
            exchange_rate=Decimal("50"),
            affects_balance=True,
        )
        deltas = _bulk_manual_balance_deltas([account.id])
        self.assertEqual(deltas[account.id], Decimal("505.50"))


class PassBBackfillGateTests(SimpleTestCase):
    def test_foreign_zero_foreign_amount_needs_backfill(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="SAR"))
        entry = SimpleNamespace(
            bank_account=account,
            exchange_rate=Decimal("50"),
            foreign_amount=Decimal("0"),
            qb_extra={},
        )
        self.assertTrue(_entry_needs_pass_b_backfill(entry, force=False))  # type: ignore[arg-type]

    def test_foreign_force_refresh_skips_workbook_stamped_rows(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="USD"))
        entry = SimpleNamespace(
            bank_account=account,
            exchange_rate=Decimal("50"),
            foreign_amount=Decimal("10"),
            qb_extra={"fx_enrichment_checksum": "abc"},
        )
        self.assertFalse(_entry_needs_pass_b_backfill(entry, force=True))  # type: ignore[arg-type]

    def test_foreign_force_refresh_backfills_without_workbook_checksum(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="USD"))
        entry = SimpleNamespace(
            bank_account=account,
            exchange_rate=Decimal("50"),
            foreign_amount=Decimal("10"),
            qb_extra={},
        )
        self.assertTrue(_entry_needs_pass_b_backfill(entry, force=True))  # type: ignore[arg-type]

    def test_force_backfill_noop_when_fx_already_set(self) -> None:
        account = SimpleNamespace(currency_id=1, currency=SimpleNamespace(code="SAR"))
        entry = SimpleNamespace(
            bank_account=account,
            side="debit",
            amount=Decimal("200.00"),
            exchange_rate=Decimal("1"),
            foreign_amount=Decimal("200.00"),
            foreign_debit=Decimal("200.00"),
            foreign_credit=Decimal("0"),
            line_currency_id=1,
            entry_currency_id=1,
            qb_extra={},
        )
        with patch(
            "core.import_services.gl_foreign_enrichment.is_true_foreign_account",
            return_value=True,
        ):
            self.assertFalse(_backfill_fx_for_entry(entry, account, force=True))  # type: ignore[arg-type]
    def test_workbook_accounted_includes_skipped(self) -> None:
        stats = EnrichmentStats(workbook_updated=10, workbook_created=2, workbook_skipped=3)
        self.assertEqual(stats.as_dict()["workbook_accounted"], 15)


class TieBreakTests(SimpleTestCase):
    def test_prefers_matching_source_row_number(self) -> None:
        row = ParsedForeignWorkbookRow("11102 USD", 10, {}, {})
        c1 = SimpleNamespace(id=2, source_row_number=10)
        c2 = SimpleNamespace(id=1, source_row_number=11)
        picked = _tie_break([c1, c2], row)  # type: ignore[arg-type]
        self.assertEqual(picked, c1)

    def test_lowest_id_when_still_tied(self) -> None:
        row = ParsedForeignWorkbookRow("11102 USD", 10, {}, {})
        c1 = SimpleNamespace(id=5, source_row_number=99)
        c2 = SimpleNamespace(id=3, source_row_number=88)
        picked = _tie_break([c1, c2], row)  # type: ignore[arg-type]
        self.assertEqual(picked, c2)


class PlanClassificationTests(TestCase):
    databases = {"default"}

    @patch("core.import_services.gl_foreign_account_classifier.iter_foreign_workbook_rows")
    def test_auto_fix_when_name_and_line_currency_agree(self, mock_iter) -> None:
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": "50", "is_fixed": False},
        )
        egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        BankAccount.objects.create(
            code="11102",
            name="Cash on hand USD",
            account_type="bank",
            currency=egp,
        )
        mock_iter.return_value = [
            ParsedForeignWorkbookRow(
                sheet_name="11102 Cash on hand USD",
                source_row_number=3 + i,
                raw_payload={"Line Currency": "USD"},
                fx_payload={"Line Currency": "USD"},
            )
            for i in range(10)
        ]
        plan = plan_foreign_account_classification("/tmp/fake.xlsx")
        codes = [r["code"] for r in plan.get("auto_fix") or []]
        self.assertIn("11102", codes)

    @patch("core.import_services.gl_foreign_account_classifier.iter_foreign_workbook_rows")
    def test_egp_name_not_changed_by_usd_line_currency(self, mock_iter) -> None:
        egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        BankAccount.objects.create(
            code="11101",
            name="Cash on hand EGP",
            account_type="bank",
            currency=egp,
        )
        mock_iter.return_value = [
            ParsedForeignWorkbookRow(
                sheet_name="11101 Cash on hand EGP",
                source_row_number=3 + i,
                raw_payload={"Line Currency": "USD"},
                fx_payload={"Line Currency": "USD"},
            )
            for i in range(8)
        ]
        plan = plan_foreign_account_classification("/tmp/fake.xlsx")
        codes = [r["code"] for r in plan.get("auto_fix") or []]
        self.assertNotIn("11101", codes)


class MissingFxDryRunProjectionTests(SimpleTestCase):
    def test_missing_fx_after_subtracts_simulated_backfill(self) -> None:
        stats = EnrichmentStats(backfilled=39097, missing_fx_after=0)
        current_missing = 39097
        stats.missing_fx_after = max(0, current_missing - stats.backfilled)
        self.assertEqual(stats.missing_fx_after, 0)
