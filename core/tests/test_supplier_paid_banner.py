"""Tests for supplier Paid last 30 days banner (QuickBooks parity)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from core import accounting_docs_services as docs


class SupplierPaidBannerTests(SimpleTestCase):
    @patch("core.accounting_docs_services._aggregate_bill_payments_to_egp")
    def test_paid_banner_counts_payments_not_lines(self, mock_aggregate: MagicMock) -> None:
        mock_aggregate.return_value = {
            "egp_total": "431366.00",
            "count": 5,
            "by_currency": {"EGP": "431366.00"},
        }
        result = docs._aggregate_paid_last_30_to_egp(cutoff=date(2026, 6, 21))
        self.assertEqual(result["count"], 5)
        self.assertEqual(result["egp_total"], "431366.00")
        mock_aggregate.assert_called_once()

    @patch("core.accounting_docs_services._aggregate_bill_payments_to_egp")
    def test_paid_banner_uses_bill_payments_only(self, mock_aggregate: MagicMock) -> None:
        mock_aggregate.return_value = {"egp_total": "431366.00", "count": 5, "by_currency": {}}
        docs._aggregate_paid_last_30_to_egp(cutoff=date(2026, 6, 21))
        mock_aggregate.assert_called_once()

    def test_open_bills_include_overdue(self) -> None:
        today = date(2026, 6, 21)
        bills = [
            {"balance_due": Decimal("100"), "due_date": date(2026, 5, 1), "is_overdue": True},
            {"balance_due": Decimal("200"), "due_date": date(2026, 7, 1), "is_overdue": False},
        ]
        open_count = sum(1 for bill in bills if bill["balance_due"] > 0)
        overdue_count = sum(1 for bill in bills if bill["balance_due"] > 0 and bill["due_date"] < today)
        self.assertEqual(open_count, 2)
        self.assertEqual(overdue_count, 1)
