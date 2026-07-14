"""Tests for the Transaction List by Customer (Units / Files) report."""

from __future__ import annotations

import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.test import TestCase, override_settings

from core.financial_reports.export import (
    build_report_csv_text,
    build_report_pdf_bytes,
    build_report_xlsx_bytes,
)
from core.financial_reports.number_format import parse_decimal_value
from core.financial_reports.schemas import BaseReportParams
from core.financial_reports.transaction_list_by_customer_units_files import (
    run_transaction_list_by_customer_units_files,
)
from core.models import Currency, Customer, CustomerProject, Invoice, InvoiceLine


def _isolated_gl_cache(testcase: TestCase) -> None:
    testcase._gl_cache_dir = tempfile.TemporaryDirectory()
    empty_csv = Path(testcase._gl_cache_dir.name) / "empty_csv"
    empty_csv.mkdir(parents=True, exist_ok=True)
    testcase.settings_override = override_settings(
        PROJECT_GL_CACHE_DIR=str(Path(testcase._gl_cache_dir.name) / "cache"),
        PROJECT_GL_CSV_DIR=str(empty_csv),
    )
    testcase.settings_override.enable()

    def _cleanup() -> None:
        testcase.settings_override.disable()
        testcase._gl_cache_dir.cleanup()

    testcase.addCleanup(_cleanup)


def _params(**filters) -> BaseReportParams:
    return BaseReportParams(
        report_id="transaction_list_by_customer_units_files",
        from_date=date(2025, 1, 1),
        to_date=date(2025, 12, 31),
        filters=filters,
        export_all=True,
    )


class TransactionListByCustomerUnitsFilesTests(TestCase):
    def setUp(self) -> None:
        _isolated_gl_cache(self)
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.customer = Customer.objects.create(name="Owner", currency=self.currency)
        self.unit = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 5",
            external_ref="5",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        self.file = CustomerProject.objects.create(
            customer=self.customer,
            name="1485*FILE",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        self._invoice("Unit 5", "INV-U", Decimal("500.00"), date(2025, 6, 1))
        self._invoice("1485*FILE", "INV-F", Decimal("300.00"), date(2025, 6, 2))

    def _invoice(self, label: str, no: str, amount: Decimal, when: date) -> Invoice:
        invoice = Invoice.objects.create(
            invoice_no=no,
            customer_unit_label=label,
            invoice_date=when,
            currency=self.currency,
            total=amount,
            subtotal=amount,
            status=Invoice.STATUS_OPEN,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            description="Rental",
            qty=Decimal("1"),
            rate=amount,
            amount=amount,
        )
        return invoice

    def _labels(self, rows, row_type):
        return [r["label"] for r in rows if r["row_type"] == row_type]

    def test_both_categories_when_both_enabled(self) -> None:
        result = run_transaction_list_by_customer_units_files(_params(include_units=True, include_files=True))
        sections = self._labels(result["rows"], "section_header")
        self.assertEqual(sections, ["Units", "Files"])
        self.assertEqual(result["meta"]["render_mode"], "hierarchy")
        grand = [r for r in result["rows"] if r["row_type"] == "grand_total"]
        self.assertEqual(len(grand), 1)

    def test_units_only(self) -> None:
        result = run_transaction_list_by_customer_units_files(_params(include_units=True, include_files=False))
        sections = self._labels(result["rows"], "section_header")
        self.assertEqual(sections, ["Units"])
        group_headers = self._labels(result["rows"], "group_header")
        self.assertTrue(any("Unit 5" in label for label in group_headers))
        self.assertFalse(any("FILE" in label for label in group_headers))

    def test_files_only(self) -> None:
        result = run_transaction_list_by_customer_units_files(_params(include_units=False, include_files=True))
        sections = self._labels(result["rows"], "section_header")
        self.assertEqual(sections, ["Files"])
        group_headers = self._labels(result["rows"], "group_header")
        self.assertTrue(any("1485*FILE" in label for label in group_headers))

    def test_detail_rows_carry_posting_and_account(self) -> None:
        result = run_transaction_list_by_customer_units_files(_params(include_units=True, include_files=True))
        details = [r for r in result["rows"] if r["row_type"] == "detail"]
        self.assertTrue(details)
        for detail in details:
            self.assertIn("posting", detail)
            self.assertIn("account_full_name", detail)
            self.assertIn("type", detail)
            self.assertIn("amount", detail)

    def test_grand_total_sums_categories(self) -> None:
        result = run_transaction_list_by_customer_units_files(_params(include_units=True, include_files=True))
        grand = next(r for r in result["rows"] if r["row_type"] == "grand_total")
        self.assertEqual(parse_decimal_value(grand["amount"]), Decimal("800.00"))

    def test_exports_smoke(self) -> None:
        result = run_transaction_list_by_customer_units_files(_params(include_units=True, include_files=True))
        csv_text = build_report_csv_text(result)
        self.assertIn("Units", csv_text)
        self.assertTrue(build_report_xlsx_bytes(result))
        self.assertTrue(build_report_pdf_bytes(result))
