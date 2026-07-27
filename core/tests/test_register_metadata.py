"""Tests for QuickBooks register metadata capture and enrichment."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransactionType,
    Currency,
    Invoice,
    InvoiceLine,
    InvoicePayment,
    InvoicePaymentLine,
)
from core.register_metadata import (
    build_qb_extra_from_import_row,
    build_register_enrichment_map,
    parse_unit_label_from_import_row,
    register_create_kwargs_from_import_row,
)


class RegisterMetadataTests(SimpleTestCase):
    def test_parse_unit_from_name(self) -> None:
        label = parse_unit_label_from_import_row({"entry_name": "Cash customer EGP: Unit8"})
        self.assertEqual(label, "Unit8")

    def test_parse_unit_from_column(self) -> None:
        label = parse_unit_label_from_import_row({"unit": "Unit13"})
        self.assertEqual(label, "Unit13")

    def test_parse_unit_from_customer_column(self) -> None:
        label = parse_unit_label_from_import_row({"customer": "Cash customer EGP: Unit8"})
        self.assertEqual(label, "Unit8")

    def test_build_qb_extra_from_gl_row(self) -> None:
        extra = build_qb_extra_from_import_row(
            {
                "customer": "Walk-in",
                "supplier": "ZNADO",
                "product_service": "Accommodation",
                "quantity": "2",
                "rate": "400",
                "tax_code": "VAT",
                "tax_amount": "56",
                "project": "Corporate client",
                "split_account_raw": "21201 AP",
            }
        )
        self.assertEqual(extra["customer_raw"], "Walk-in")
        self.assertEqual(extra["supplier_raw"], "ZNADO")
        self.assertEqual(extra["product_raw"], "Accommodation")
        self.assertEqual(extra["quantity"], "2")
        self.assertEqual(extra["rate"], "400")
        self.assertEqual(extra["tax_code"], "VAT")
        self.assertEqual(extra["project_raw"], "Corporate client")
        self.assertEqual(extra["transfer_account_label"], "21201 AP")

    def test_register_create_kwargs_includes_ref_and_unit(self) -> None:
        kwargs = register_create_kwargs_from_import_row(
            {
                "num": "4540",
                "entry_name": "Cash customer EGP: Unit8",
                "supplier": "Vendor A",
            }
        )
        self.assertEqual(kwargs["ref_number"], "4540")
        self.assertEqual(kwargs["unit_label"], "Unit8")
        self.assertIn("supplier_raw", kwargs["qb_extra"])


class InvoicePaymentEnrichmentTests(TestCase):
    """Guard against invalid prefetch paths on invoice-payment register rows.

    Regression for the AttributeError raised when build_register_enrichment_map
    prefetched a non-existent ``project`` field on InvoiceLine.
    """

    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.account = BankAccount.objects.create(
            code="11107T",
            name="Units Rental Revenues (Test)",
            account_type="cash_and_equivalents",
            detail_type="cash_on_hand",
            currency=self.currency,
            starting_balance=Decimal("0"),
            receptionist_register=True,
            is_active=True,
        )
        self.tx_type, _ = BankTransactionType.objects.get_or_create(
            name="Payment",
            defaults={"kind": "payment", "is_active": True},
        )

    def test_enrichment_map_handles_invoice_payment_source(self) -> None:
        invoice = Invoice.objects.create(
            invoice_no="INV-RM-1",
            customer_unit_label="Unit 5",
            invoice_date=date(2025, 6, 1),
            currency=self.currency,
            total=Decimal("500.00"),
            subtotal=Decimal("500.00"),
            balance_due=Decimal("0.00"),
            status=Invoice.STATUS_PAID,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            description="Rental",
            qty=Decimal("1"),
            rate=Decimal("500.00"),
            amount=Decimal("500.00"),
        )
        payment = InvoicePayment.objects.create(
            customer_unit_label="Unit 5",
            payment_date=date(2025, 6, 2),
            deposit_account=self.account,
            currency=self.currency,
            reference_no="RCPT-1",
            amount_received=Decimal("500.00"),
            amount_applied=Decimal("500.00"),
        )
        InvoicePaymentLine.objects.create(
            invoice_payment=payment,
            invoice=invoice,
            payment_amount=Decimal("500.00"),
        )
        entry = BankRegisterEntry.objects.create(
            bank_account=self.account,
            entry_date=date(2025, 6, 2),
            transaction_type=self.tx_type,
            side="debit",
            amount=Decimal("500.00"),
            source_type=BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
            source_id=payment.id,
        )

        enrichment = build_register_enrichment_map([entry])

        self.assertIn(entry.id, enrichment)
        self.assertEqual(enrichment[entry.id].get("invoice_no"), "INV-RM-1")
        self.assertEqual(enrichment[entry.id].get("customer_label"), "Unit 5")
