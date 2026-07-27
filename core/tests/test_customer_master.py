"""Tests for customer master services, serializers, and API permissions."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import Mock

from django.test import SimpleTestCase, TestCase
from rest_framework import status
from rest_framework.test import APIRequestFactory, force_authenticate

from core.accounting_docs_serializers import CustomerWriteSerializer
from core.accounting_docs_services import (
    create_customer,
    delete_customer,
    list_customers,
    list_customers_dropdown,
)
from core.accounting_docs_views import CustomerDropdownView, CustomerListCreateView
from core.models import Currency, Customer, CustomerProject
from core.project_services import create_project


class CustomerWriteSerializerTests(SimpleTestCase):
    def test_display_name_required_on_create(self) -> None:
        ser = CustomerWriteSerializer(data={"email": "a@b.com"})
        self.assertFalse(ser.is_valid())
        self.assertIn("display_name", ser.errors)

    def test_opening_balance_must_be_non_negative(self) -> None:
        ser = CustomerWriteSerializer(
            data={"display_name": "Test", "opening_balance": Decimal("-1.00")}
        )
        self.assertFalse(ser.is_valid())
        self.assertIn("opening_balance", ser.errors)


class CustomerMasterServiceTests(TestCase):
    databases = {"default"}

    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={
                "name": "Egyptian Pound",
                "conversion_rate_to_egp": Decimal("1"),
                "is_fixed": True,
                "is_active": True,
            },
        )

    def test_create_and_list_customer_paginated(self) -> None:
        created = create_customer(
            {
                "display_name": "Cash customer EGP",
                "company_name": "SkyLine Cash",
                "email": "cash@example.com",
                "currency_id": self.currency.id,
            }
        )
        self.assertEqual(created["display_name"], "Cash customer EGP")
        self.assertEqual(created["name"], "Cash customer EGP")

        payload = list_customers(filters={"search": "Cash"}, page=1, limit=10)
        self.assertGreaterEqual(payload["count"], 1)
        self.assertTrue(any(r["display_name"] == "Cash customer EGP" for r in payload["results"]))

    def test_dropdown_search(self) -> None:
        Customer.objects.create(
            name="Huayuan Company",
            display_name="Huayuan Company",
            currency=self.currency,
            is_active=True,
        )
        results = list_customers_dropdown(search="Huayuan", limit=25)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["display_name"], "Huayuan Company")

    def test_project_rejects_inactive_customer(self) -> None:
        customer = Customer.objects.create(
            name="Inactive Co",
            display_name="Inactive Co",
            currency=self.currency,
            is_active=False,
        )
        with self.assertRaises(ValueError):
            create_project({"name": "Test Project", "customer_id": customer.id, "status": "in_progress"})

    def test_delete_customer_in_use_deactivates(self) -> None:
        customer = Customer.objects.create(
            name="Linked Customer",
            display_name="Linked Customer",
            currency=self.currency,
            is_active=True,
        )
        CustomerProject.objects.create(customer=customer, name="Proj A", is_active=True)
        with self.assertRaises(ValueError) as ctx:
            delete_customer(customer.id)
        self.assertIn("deactivated", str(ctx.exception).lower())
        customer.refresh_from_db()
        self.assertFalse(customer.is_active)


class CustomerMasterPermissionTests(SimpleTestCase):
    databases = {"default"}

    def setUp(self) -> None:
        self.factory = APIRequestFactory()

    def test_unauthenticated_customer_list_rejected(self) -> None:
        request = self.factory.get("/api/customers/")
        response = CustomerListCreateView.as_view()(request)
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))

    def test_receptionist_cannot_list_customers(self) -> None:
        request = self.factory.get("/api/customers/")
        force_authenticate(
            request,
            user=Mock(is_authenticated=True, pk=1, effective_role="receptionist"),
        )
        response = CustomerListCreateView.as_view()(request)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_accounting_team_can_use_dropdown(self) -> None:
        from unittest.mock import patch

        request = self.factory.get("/api/customers/dropdown/", {"q": "test"})
        force_authenticate(
            request,
            user=Mock(is_authenticated=True, pk=1, effective_role="accounting_team"),
        )
        with patch(
            "core.accounting_docs_views.docs.list_customers_dropdown",
            return_value=[{"id": 1, "display_name": "Test", "company_name": "", "currency_code": "EGP"}],
        ):
            response = CustomerDropdownView.as_view()(request)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
