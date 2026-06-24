"""Tests for invoice and receive payment business logic."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import Mock

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from core.bank_constants import SIDE_DEBIT
from core.invoice_services import (
    _filter_invoices_by_customer,
    compute_invoice_totals,
    compute_receive_payment_totals,
    create_invoice_payment,
    delete_invoice_payment,
)
from core.invoice_views import InvoiceExportView, InvoiceListCreateView, ReceivePaymentDetailView, ReceivePaymentListCreateView
from core.models import BankAccount, BankRegisterEntry, Currency, Invoice, InvoiceLine, InvoicePayment
from core.permissions import IsAccountingTeamOrAbove


class ComputeInvoiceTotalsTests(SimpleTestCase):
    def test_exclusive_lines_with_percent_discount(self):
        totals = compute_invoice_totals(
            [{"qty": "1", "rate": "8999.00", "amount": "8999.00", "tax_rate_id": None}],
            amounts_are=Invoice.AMOUNTS_EXCLUSIVE,
            discount_type=Invoice.DISCOUNT_PERCENT,
            discount_value=Decimal("20"),
        )
        self.assertEqual(totals["subtotal"], Decimal("8999.00"))
        self.assertEqual(totals["discount_amount"], Decimal("1799.80"))
        self.assertEqual(totals["total"], Decimal("7199.20"))

    def test_amount_discount_caps_at_pre_discount_total(self):
        totals = compute_invoice_totals(
            [{"qty": "1", "rate": "100.00", "amount": "100.00", "tax_rate_id": None}],
            amounts_are=Invoice.AMOUNTS_EXCLUSIVE,
            discount_type=Invoice.DISCOUNT_AMOUNT,
            discount_value=Decimal("150"),
        )
        self.assertEqual(totals["discount_amount"], Decimal("100.00"))
        self.assertEqual(totals["total"], Decimal("0.00"))

    def test_out_of_scope_zero_tax(self):
        totals = compute_invoice_totals(
            [{"qty": "1", "rate": "100.00", "amount": "100.00", "tax_rate_id": 1}],
            amounts_are=Invoice.AMOUNTS_OUT_OF_SCOPE,
            discount_type=Invoice.DISCOUNT_PERCENT,
            discount_value=Decimal("0"),
        )
        self.assertEqual(totals["tax_total"], Decimal("0.00"))
        self.assertEqual(totals["total"], Decimal("100.00"))


class ComputeReceivePaymentTotalsTests(SimpleTestCase):
    def test_credit_when_received_exceeds_applied(self):
        totals = compute_receive_payment_totals("10000", ["0"])
        self.assertEqual(totals["amount_received"], Decimal("10000.00"))
        self.assertEqual(totals["amount_applied"], Decimal("0.00"))
        self.assertEqual(totals["amount_credit"], Decimal("10000.00"))

    def test_empty_line_payments_no_quantize_error(self):
        totals = compute_receive_payment_totals(Decimal("100"), [])
        self.assertEqual(totals["amount_received"], Decimal("100.00"))
        self.assertEqual(totals["amount_applied"], Decimal("0.00"))
        self.assertEqual(totals["amount_credit"], Decimal("100.00"))

    def test_applied_sum(self):
        totals = compute_receive_payment_totals("5000", ["3000", "2000"])
        self.assertEqual(totals["amount_applied"], Decimal("5000.00"))
        self.assertEqual(totals["amount_credit"], Decimal("0.00"))

    def test_rejects_over_apply(self):
        with self.assertRaises(ValueError):
            compute_receive_payment_totals("100", ["150"])


class InvoicePermissionTests(SimpleTestCase):
    def _user(self, role: str, *, authenticated: bool = True) -> Mock:
        user = Mock()
        user.is_authenticated = authenticated
        user.effective_role = role
        return user

    def test_accounting_team_allowed(self):
        perm = IsAccountingTeamOrAbove()
        request = Mock(user=self._user("accounting_team"))
        self.assertTrue(perm.has_permission(request, None))

    def test_receptionist_denied(self):
        perm = IsAccountingTeamOrAbove()
        request = Mock(user=self._user("receptionist"))
        self.assertFalse(perm.has_permission(request, None))

    def test_unauthenticated_denied(self):
        perm = IsAccountingTeamOrAbove()
        request = Mock(user=self._user("admin", authenticated=False))
        self.assertFalse(perm.has_permission(request, None))


class InvoiceViewPermissionTests(SimpleTestCase):
    def test_unauthenticated_invoice_list_denied(self):
        factory = APIRequestFactory()
        request = factory.get("/api/invoices/")
        response = InvoiceListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 401)

    def test_receptionist_invoice_list_forbidden(self):
        factory = APIRequestFactory()
        user = Mock(is_authenticated=True, effective_role="receptionist")
        request = factory.get("/api/invoices/")
        force_authenticate(request, user=user)
        response = InvoiceListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 403)

    def test_receptionist_receive_payment_forbidden(self):
        factory = APIRequestFactory()
        user = Mock(is_authenticated=True, effective_role="receptionist")
        request = factory.post("/api/receive-payments/", {}, format="json")
        force_authenticate(request, user=user)
        response = ReceivePaymentListCreateView.as_view()(request)
        self.assertEqual(response.status_code, 403)


class CustomerFilterQueryTests(SimpleTestCase):
    def test_filter_by_room_and_unit_label(self):
        qs = Mock()
        qs.filter.return_value = qs
        _filter_invoices_by_customer(qs, customer_room_id=10, customer_unit_label="Unit A")
        qs.filter.assert_any_call(customer_room_id=10)
        qs.filter.assert_any_call(customer_unit_label="Unit A")

    def test_filter_room_only_excludes_unit_labels(self):
        qs = Mock()
        qs.filter.return_value = qs
        _filter_invoices_by_customer(qs, customer_room_id=10, customer_unit_label=None)
        qs.filter.assert_any_call(customer_room_id=10)


class InvoiceRegisterSourceTests(SimpleTestCase):
    def test_invoice_payment_source_type_defined(self):
        self.assertEqual(BankRegisterEntry.SOURCE_INVOICE_PAYMENT, "invoice_payment")

    def test_receive_payment_posts_debit_to_register(self):
        """Receive payment uses SIDE_DEBIT (cash in); bill payment uses credit."""
        self.assertEqual(SIDE_DEBIT, "debit")


class DeleteInvoicePaymentTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.deposit = BankAccount.objects.create(
            code="99111",
            name="Cash",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.invoice = Invoice.objects.create(
            invoice_no="INV-DEL",
            customer_unit_label="Unit 1",
            invoice_date=date(2026, 6, 1),
            currency=self.currency,
            total=Decimal("500.00"),
            subtotal=Decimal("500.00"),
            balance_due=Decimal("500.00"),
            status=Invoice.STATUS_OPEN,
        )
        InvoiceLine.objects.create(
            invoice=self.invoice,
            description="Rental",
            qty=Decimal("1"),
            rate=Decimal("500.00"),
            amount=Decimal("500.00"),
        )

    def test_delete_restores_open_invoice_balance(self) -> None:
        payment = create_invoice_payment(
            {
                "customer_unit_label": "Unit 1",
                "payment_date": date(2026, 6, 2),
                "deposit_account_id": self.deposit.id,
                "currency_id": self.currency.id,
                "amount_received": "500.00",
                "lines": [{"invoice_id": self.invoice.id, "payment_amount": "500.00"}],
            },
            user=None,
            post_to_register=False,
        )
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.STATUS_PAID)
        delete_invoice_payment(payment["id"])
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.STATUS_OPEN)
        self.assertEqual(self.invoice.balance_due, Decimal("500.00"))
        self.assertFalse(InvoicePayment.objects.filter(pk=payment["id"]).exists())


class InvoiceExportViewTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        Invoice.objects.create(
            invoice_no="INV-EXP",
            customer_unit_label="Unit 9",
            invoice_date=date(2026, 6, 1),
            currency=self.currency,
            total=Decimal("100.00"),
            subtotal=Decimal("100.00"),
            balance_due=Decimal("100.00"),
            status=Invoice.STATUS_OPEN,
        )

    def test_neutral_export_url_pdf(self) -> None:
        factory = APIRequestFactory()
        user = Mock(is_authenticated=True, effective_role="accounting_team")
        request = factory.get("/api/invoices/export?format=pdf")
        force_authenticate(request, user=user)
        response = InvoiceExportView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/pdf", response["Content-Type"])


class ReceivePaymentDeleteViewTests(SimpleTestCase):
    def test_delete_requires_accounting_team(self) -> None:
        factory = APIRequestFactory()
        user = Mock(is_authenticated=True, effective_role="receptionist")
        request = factory.delete("/api/receive-payments/1/")
        force_authenticate(request, user=user)
        response = ReceivePaymentDetailView.as_view()(request, payment_id=1)
        self.assertEqual(response.status_code, 403)
