"""Tests for GL import routing fixes (amount sign, split fallback)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from core.import_services.gl_transaction_router import _resolve_row_split, route_gl_row
from core.models import BankAccount, Currency


class GlRoutingFixTests(TestCase):
    def setUp(self) -> None:
        self.currency = Currency.objects.create(
            code="EGP",
            name="Egyptian Pound",
            conversion_rate_to_egp=Decimal("1.0000"),
            is_fixed=True,
            is_active=True,
        )
        self.cash = BankAccount.objects.create(
            code="11101",
            name="Cash on hand EGP",
            account_type="cash_and_equivalents",
            detail_type="cash_on_hand",
            currency=self.currency,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )
        self.revenue = BankAccount.objects.create(
            code="41000",
            name="Cash Customers Revenues",
            account_type="income",
            detail_type="income",
            currency=self.currency,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )

    def test_resolve_row_split_uses_distribution_account(self) -> None:
        account, _ = _resolve_row_split(
            {
                "split_account_raw": "",
                "distribution_account": "41000 Cash Customers Revenues",
            }
        )
        self.assertIsNotNone(account)
        self.assertEqual(account.code, "41000")

    @patch("core.import_services.gl_transaction_router.create_invoice_payment")
    @patch("core.import_services.gl_transaction_router.list_open_invoices")
    @patch("core.import_services.gl_transaction_router.is_gl_import_duplicate", return_value=False)
    @patch("core.import_services.gl_transaction_router.find_gl_import_match", return_value=None)
    def test_negative_credit_amount_routes_invoice_payment(
        self,
        _mock_match,
        _mock_dup,
        mock_open_invoices,
        mock_create_payment,
    ) -> None:
        mock_open_invoices.return_value = {
            "results": [{"id": 1, "open_balance": "100.00"}],
        }
        mock_create_payment.return_value = {"id": 99}

        result = route_gl_row(
            {
                "transaction_type": "Payment",
                "bank_account_id": self.cash.id,
                "bank_account_code": "11101",
                "section_account": "11101 Cash on hand EGP",
                "entry_date": date(2026, 1, 1).isoformat(),
                "amount": "-250.00",
                "side": "credit",
                "num": "PMT-1",
                "entry_name": "Cash customer EGP: Guest",
                "memo": "Receive payment",
                "split_account_raw": "41000",
                "distribution_account": "41000 Cash Customers Revenues",
            },
            user=None,
            skip_duplicates=False,
            update_existing=False,
            post_register=False,
        )
        self.assertEqual(result.status, "created")
        self.assertEqual(result.document_type, "invoice_payment")
        mock_create_payment.assert_called_once()
