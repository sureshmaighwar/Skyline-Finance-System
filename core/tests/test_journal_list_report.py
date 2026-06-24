"""Journal list report runner tests."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from core.financial_reports.journal_list import run_journal_list
from core.financial_reports.schemas import BaseReportParams


class JournalListReportTests(SimpleTestCase):
    @patch("core.financial_reports.journal_list.JournalEntry")
    def test_journal_list_returns_debit_credit_totals(self, mock_model: MagicMock) -> None:
        line_a = SimpleNamespace(debit=Decimal("60.00"), credit=Decimal("0"))
        line_b = SimpleNamespace(debit=Decimal("0"), credit=Decimal("60.00"))
        entry = SimpleNamespace(
            journal_date=date(2026, 6, 1),
            journal_no=42,
            id=1,
            memo="Opening balance",
            lines=MagicMock(all=MagicMock(return_value=[line_a, line_b])),
        )
        qs = mock_model.objects.filter.return_value
        qs.prefetch_related.return_value.order_by.return_value = [entry]

        result = run_journal_list(
            BaseReportParams(
                report_id="journal_list",
                from_date=date(2026, 6, 1),
                to_date=date(2026, 6, 30),
            )
        )
        self.assertEqual(result["rows"][0]["total_debit"], "60.00")
        self.assertEqual(result["rows"][0]["total_credit"], "60.00")
