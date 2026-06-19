"""Tests for FX conversion services."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from core.fx_services import (
    HOME_CURRENCY_CODE,
    amount_to_egp,
    build_journal_register_specs,
    convert_amount,
    document_rate_to_egp,
)


class FxConversionTests(SimpleTestCase):
    def test_document_rate_prefers_explicit_exchange_rate(self) -> None:
        rate = document_rate_to_egp("USD", Decimal("52"), rates_by_code={"USD": Decimal("50")})
        self.assertEqual(rate, Decimal("52.00"))

    def test_convert_usd_to_egp(self) -> None:
        result = convert_amount(
            Decimal("220000"),
            "USD",
            HOME_CURRENCY_CODE,
            Decimal("52"),
            rates_by_code={"USD": Decimal("52"), HOME_CURRENCY_CODE: Decimal("1")},
        )
        self.assertEqual(result, Decimal("11440000.00"))

    def test_amount_to_egp_for_foreign(self) -> None:
        self.assertEqual(amount_to_egp(Decimal("100"), "USD", Decimal("52")), Decimal("5200.00"))


class BuildJournalRegisterSpecsTests(SimpleTestCase):
    @patch("core.fx_services._currency_rates_by_code")
    def test_cross_currency_journal_line_amounts(self, mock_rates) -> None:
        mock_rates.return_value = {"USD": Decimal("52"), HOME_CURRENCY_CODE: Decimal("1")}
        usd_account = SimpleNamespace(
            currency=SimpleNamespace(code="USD"),
            currency_id=1,
        )
        egp_account = SimpleNamespace(
            currency=SimpleNamespace(code=HOME_CURRENCY_CODE),
            currency_id=2,
        )
        credit_line = SimpleNamespace(
            bank_account=usd_account,
            debit=Decimal("0"),
            credit=Decimal("220000"),
            description="USD credit",
        )
        debit_line = SimpleNamespace(
            bank_account=egp_account,
            debit=Decimal("220000"),
            credit=Decimal("0"),
            description="EGP debit",
        )
        specs = build_journal_register_specs(
            journal_currency_code="USD",
            exchange_rate=Decimal("52"),
            lines=[credit_line, debit_line],
            base_memo="Journal #1",
        )
        self.assertEqual(len(specs), 2)
        credit_spec = next(s for s in specs if s.side == "credit")
        debit_spec = next(s for s in specs if s.side == "debit")
        self.assertEqual(credit_spec.amount, Decimal("220000.00"))
        self.assertEqual(debit_spec.amount, Decimal("11440000.00"))
