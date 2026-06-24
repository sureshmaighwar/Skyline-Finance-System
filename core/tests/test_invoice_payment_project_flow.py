"""Tests for the invoice / receive-payment project dropdown + find-invoice flow."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import TestCase

from core.models import Currency, Customer, CustomerProject, Invoice, InvoiceLine
from core.invoice_services import find_invoice_by_no
from core.project_services import classify_project_kind, list_projects_dropdown


class ClassifyProjectKindTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.customer = Customer.objects.create(name="Owner", currency=self.currency)

    def _project(self, name: str, external_ref: str = "") -> CustomerProject:
        return CustomerProject.objects.create(
            customer=self.customer,
            name=name,
            external_ref=external_ref,
            status=CustomerProject.STATUS_IN_PROGRESS,
        )

    def test_unit_named_project_is_unit(self) -> None:
        self.assertEqual(classify_project_kind(self._project("Unit 108", "108")), "unit")

    def test_file_named_project_is_file(self) -> None:
        self.assertEqual(classify_project_kind(self._project("1485*FILE")), "file")

    def test_arabic_file_keyword_is_file(self) -> None:
        self.assertEqual(classify_project_kind(self._project("فايل 22")), "file")

    def test_unknown_defaults_to_file(self) -> None:
        self.assertEqual(classify_project_kind(self._project("Aswan Villa")), "file")


class ListProjectsDropdownTests(TestCase):
    def setUp(self) -> None:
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

    def test_returns_lightweight_rows_with_is_unit(self) -> None:
        rows = list_projects_dropdown()
        by_name = {r["name"]: r for r in rows}
        self.assertTrue(by_name["Unit 5"]["is_unit"])
        self.assertFalse(by_name["1485*FILE"]["is_unit"])
        self.assertIn("ref_token", by_name["Unit 5"])
        self.assertIn("customer_name", by_name["Unit 5"])

    def test_search_filters_by_name(self) -> None:
        rows = list_projects_dropdown(q="1485")
        self.assertEqual([r["name"] for r in rows], ["1485*FILE"])

    def test_excludes_inactive_projects(self) -> None:
        self.unit.is_active = False
        self.unit.save(update_fields=["is_active"])
        names = [r["name"] for r in list_projects_dropdown()]
        self.assertNotIn("Unit 5", names)


class FindInvoiceByNoCustomerFieldsTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )

    def test_returns_customer_unit_label_and_currency(self) -> None:
        invoice = Invoice.objects.create(
            invoice_no="INV-77",
            customer_unit_label="Unit 5",
            invoice_date=date(2025, 6, 1),
            currency=self.currency,
            total=Decimal("500.00"),
            subtotal=Decimal("500.00"),
            balance_due=Decimal("500.00"),
            status=Invoice.STATUS_OPEN,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            description="Rental",
            qty=Decimal("1"),
            rate=Decimal("500.00"),
            amount=Decimal("500.00"),
        )
        result = find_invoice_by_no(invoice_no="INV-77")
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["id"], invoice.id)
        self.assertEqual(result["customer_unit_label"], "Unit 5")
        self.assertIsNone(result["customer_room_id"])
        self.assertEqual(result["currency_id"], self.currency.id)
