"""Tests for QuickBooks-style expense voucher PDF generation."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings


@override_settings(
    FINANCE_COMPANY_NAME="SkyLine Tours",
    FINANCE_COMPANY_ADDRESS_LINE1="انقرة شارع الفرسان",
    FINANCE_REPORT_BASIS="Accrual",
)
class ExpenseVoucherPdfTests(SimpleTestCase):
    @patch("core.expense_voucher_pdf.get_expense_detail")
    def test_generate_expense_pdf_returns_pdf_bytes(self, mock_detail) -> None:
        from core.expense_voucher_pdf import generate_expense_pdf

        mock_detail.return_value = {
            "id": 29857,
            "ref_no": 29857,
            "payment_date": "2026-06-01",
            "payee_name": "Test Supplier",
            "payment_account_code": "10100",
            "payment_account_name": "Cash",
            "payment_account_balance": "0.00",
            "currency_code": "EGP",
            "memo": "مصروفات",
            "total": "1500.00",
            "lines": [
                {
                    "account_code": "61001",
                    "account_name": "Payroll",
                    "description": "Arabic memo test",
                    "amount": "1500.00",
                }
            ],
        }

        pdf_bytes = generate_expense_pdf(29857)
        self.assertIsInstance(pdf_bytes, bytes)
        self.assertGreater(len(pdf_bytes), 500)
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
