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
    format_fx_rate_display,
    format_register_cross_rate_display,
    resolve_register_cross_rate,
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


class RegisterCrossRateTests(SimpleTestCase):
    def test_format_fx_rate_display_two_decimals(self) -> None:
        self.assertEqual(format_fx_rate_display(Decimal("12.5000")), "12.50")
        self.assertEqual(format_fx_rate_display(Decimal("0.08001")), "0.08")

    def test_egp_entry_on_sar_account_cross_rate(self) -> None:
        meta = resolve_register_cross_rate(
            "EGP",
            "SAR",
            rates_by_code={"EGP": Decimal("1"), "SAR": Decimal("12.5")},
        )
        self.assertEqual(meta["cross_rate_display"], "0.08")
        self.assertIn("SAR", meta["rate_label"])

    def test_format_register_cross_rate_display(self) -> None:
        rates = {"EGP": Decimal("1"), "USD": Decimal("52"), "SAR": Decimal("12.5")}
        label = format_register_cross_rate_display(
            entry_code="USD",
            account_code="SAR",
            exchange_rate=Decimal("52"),
            rates_by_code=rates,
        )
        self.assertEqual(label, "1 USD = 4.16 SAR")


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
