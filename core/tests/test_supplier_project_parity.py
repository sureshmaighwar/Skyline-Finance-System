"""Tests for supplier balance + GL routing parity fixes."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import TestCase

from core.accounting_docs_services import calc_supplier_open_balance, create_vendor_credit_bill
from core.gl_backfill_repair_services import apply_duplicate_vendor_credit_repair, plan_duplicate_vendor_credit_repair
from core.import_services.gl_transaction_router import preview_route
from core.import_services.import_dedup import is_gl_duplicate_vendor_credit
from core.models import BankAccount, Bill, Currency, Supplier


class SupplierBalanceParityTests(TestCase):
    def setUp(self) -> None:
        self.currency = Currency.objects.create(
            code="EGP",
            name="Egyptian Pound",
            conversion_rate_to_egp=Decimal("1.0000"),
            is_fixed=True,
            is_active=True,
        )
        self.expense_account = BankAccount.objects.create(
            code="60000",
            name="Repairs",
            account_type="expense",
            detail_type="other_expense",
            currency=self.currency,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )
        self.supplier = Supplier.objects.create(
            currency=self.currency,
            display_name="Benben Aswan Hotel-1",
            is_active=True,
        )

    def test_calc_supplier_open_balance_includes_vendor_credit(self) -> None:
        create_vendor_credit_bill(
            supplier=self.supplier,
            bill_date=date(2026, 1, 10),
            amount=Decimal("-5130.00"),
            currency_id=self.currency.id,
            bill_no="VC-1",
            memo="Supplier credit",
            chart_account_id=self.expense_account.id,
            user=None,
        )
        self.assertEqual(calc_supplier_open_balance(self.supplier.id), Decimal("-5130.00"))

    def test_duplicate_vendor_credit_repair_keeps_one(self) -> None:
        create_vendor_credit_bill(
            supplier=self.supplier,
            bill_date=date(2026, 1, 10),
            amount=Decimal("-5130.00"),
            currency_id=self.currency.id,
            bill_no="VC-1",
            memo="Supplier credit",
            chart_account_id=self.expense_account.id,
            user=None,
        )
        create_vendor_credit_bill(
            supplier=self.supplier,
            bill_date=date(2026, 1, 10),
            amount=Decimal("-5130.00"),
            currency_id=self.currency.id,
            bill_no="VC-2",
            memo="Duplicate supplier credit",
            chart_account_id=self.expense_account.id,
            user=None,
        )
        self.assertEqual(calc_supplier_open_balance(self.supplier.id), Decimal("-10260.00"))
        plan = plan_duplicate_vendor_credit_repair()
        self.assertEqual(plan["credits_to_remove"], 1)
        result = apply_duplicate_vendor_credit_repair()
        self.assertEqual(result["credits_removed"], 1)
        self.assertEqual(calc_supplier_open_balance(self.supplier.id), Decimal("-5130.00"))
        self.assertEqual(
            Bill.objects.filter(supplier=self.supplier, balance_due__lt=0, status=Bill.STATUS_OPEN).count(),
            1,
        )

    def test_is_gl_duplicate_vendor_credit_guard(self) -> None:
        create_vendor_credit_bill(
            supplier=self.supplier,
            bill_date=date(2026, 1, 10),
            amount=Decimal("-5130.00"),
            currency_id=self.currency.id,
            bill_no="VC-1",
            memo="Supplier credit",
            chart_account_id=self.expense_account.id,
            user=None,
        )
        self.assertTrue(
            is_gl_duplicate_vendor_credit(
                supplier_id=self.supplier.id,
                bill_date=date(2026, 1, 10),
                amount=Decimal("-5130.00"),
            )
        )


class GlRoutingParityTests(TestCase):
    def test_preview_route_skips_zero_amount(self) -> None:
        meta = preview_route(
            {
                "transaction_type": "Expense",
                "amount": "0",
                "entry_date": "2026-01-01",
                "section_account": "11100 Cash",
            }
        )
        self.assertEqual(meta["target_document"], "skip")
        self.assertIn("Zero amount", meta["linked_summary"])

    def test_preview_route_maps_supplier_credit(self) -> None:
        meta = preview_route(
            {
                "transaction_type": "Supplier Credit",
                "amount": "100.00",
                "entry_date": "2026-01-01",
                "section_account": "21100 AP",
            }
        )
        self.assertEqual(meta["target_document"], "vendor_credit")
