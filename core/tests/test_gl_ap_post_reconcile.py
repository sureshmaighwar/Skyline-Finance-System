"""Tests for post-import AP reconciliation."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from core.import_services.gl_ap_post_reconcile import (
    apply_close_non_upscale_open_bills,
    apply_close_partial_paid_bills,
    plan_close_partial_paid_bills,
    plan_close_non_upscale_open_bills,
)
from core.import_services.gl_all_accounts_router import route_gl_row
from core.models import Bill, Currency, Supplier


class GlApPostReconcileTests(TestCase):
    def setUp(self) -> None:
        self.currency_egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={
                "name": "Egyptian Pound",
                "conversion_rate_to_egp": Decimal("1.0000"),
                "is_fixed": True,
                "is_active": True,
            },
        )
        self.currency_usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={
                "name": "US Dollar",
                "conversion_rate_to_egp": Decimal("50.0000"),
                "is_fixed": False,
                "is_active": True,
            },
        )
        self.supplier_partial = Supplier.objects.create(
            currency=self.currency_egp,
            display_name="Fairmont Nile",
            is_active=True,
        )
        self.supplier_upscale = Supplier.objects.create(
            currency=self.currency_egp,
            display_name="up scale",
            is_active=True,
        )

    def test_plan_close_partial_paid_bills(self) -> None:
        Bill.objects.create(
            supplier=self.supplier_partial,
            currency=self.currency_egp,
            bill_date=date(2026, 3, 8),
            due_date=date(2026, 3, 8),
            bill_no="PARTIAL-1",
            total=Decimal("107520.00"),
            balance_due=Decimal("76800.00"),
            status=Bill.STATUS_PARTIAL,
        )
        Bill.objects.create(
            supplier=self.supplier_upscale,
            currency=self.currency_egp,
            bill_date=date(2026, 4, 20),
            due_date=date(2026, 4, 20),
            bill_no="OPEN-1",
            total=Decimal("750000.00"),
            balance_due=Decimal("750000.00"),
            status=Bill.STATUS_OPEN,
        )
        plan = plan_close_partial_paid_bills()
        self.assertEqual(plan["partial_paid_to_close"], 1)
        result = apply_close_partial_paid_bills()
        self.assertEqual(result["closed_count"], 1)
        partial = Bill.objects.get(bill_no="PARTIAL-1")
        self.assertEqual(partial.status, Bill.STATUS_PAID)
        self.assertEqual(partial.balance_due, Decimal("0"))
        open_bill = Bill.objects.get(bill_no="OPEN-1")
        self.assertEqual(open_bill.status, Bill.STATUS_OPEN)

    def test_plan_close_non_upscale_open_bills(self) -> None:
        Bill.objects.create(
            supplier=self.supplier_upscale,
            currency=self.currency_egp,
            bill_date=date(2026, 4, 20),
            due_date=date(2026, 4, 20),
            bill_no="UPSCALE-1",
            total=Decimal("500000.00"),
            balance_due=Decimal("500000.00"),
            status=Bill.STATUS_OPEN,
        )
        Bill.objects.create(
            supplier=self.supplier_partial,
            currency=self.currency_usd,
            bill_date=date(2026, 6, 3),
            due_date=date(2026, 6, 3),
            bill_no="USD-OPEN",
            total=Decimal("31689.37"),
            balance_due=Decimal("31689.37"),
            status=Bill.STATUS_OPEN,
        )
        plan = plan_close_non_upscale_open_bills()
        self.assertEqual(plan["non_upscale_open_to_close"], 1)
        self.assertEqual(plan["bills"][0]["bill_no"], "USD-OPEN")

    def test_close_partial_with_open_status(self) -> None:
        """OPEN bills with balance < total are partial-paid (simulator rule)."""
        Bill.objects.create(
            supplier=self.supplier_partial,
            currency=self.currency_usd,
            bill_date=date(2026, 6, 3),
            due_date=date(2026, 6, 3),
            bill_no="OPEN-PARTIAL",
            total=Decimal("100000.00"),
            balance_due=Decimal("6060.00"),
            status=Bill.STATUS_OPEN,
        )
        plan = plan_close_partial_paid_bills()
        self.assertEqual(plan["partial_paid_to_close"], 1)
        result = apply_close_partial_paid_bills()
        self.assertEqual(result["closed_count"], 1)
        bill = Bill.objects.get(bill_no="OPEN-PARTIAL")
        self.assertEqual(bill.status, Bill.STATUS_PAID)
        self.assertEqual(bill.balance_due, Decimal("0"))

    def test_apply_close_non_upscale_open_bills(self) -> None:
        Bill.objects.create(
            supplier=self.supplier_partial,
            currency=self.currency_usd,
            bill_date=date(2026, 6, 3),
            due_date=date(2026, 6, 3),
            bill_no="CLOSE-ME",
            total=Decimal("76800.00"),
            balance_due=Decimal("76800.00"),
            status=Bill.STATUS_PARTIAL,
        )
        result = apply_close_non_upscale_open_bills()
        self.assertEqual(result["closed_count"], 1)
        bill = Bill.objects.get(bill_no="CLOSE-ME")
        self.assertEqual(bill.status, Bill.STATUS_PAID)
        self.assertEqual(bill.balance_due, Decimal("0"))


class GlUnmappedRouterTests(SimpleTestCase):
    def test_unmapped_type_skips_instead_of_error(self) -> None:
        result = route_gl_row(
            {
                "transaction_type": "Some Unknown Type",
                "bank_account_id": None,
                "entry_date": "2026-01-01",
                "amount": "100",
                "side": "debit",
            },
            user=None,
            skip_duplicates=False,
            update_existing=False,
            post_register=False,
        )
        self.assertEqual(result.status, "skipped")
        self.assertIn("UNMAPPED_TYPE", result.message or "")
