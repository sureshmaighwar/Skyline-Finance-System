"""Supplier/project balance model guards for GL importer flows."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import TestCase

from core.accounting_docs_services import calc_supplier_open_balance, create_bill, create_bill_payment
from core.models import BankAccount, Currency, Customer, CustomerProject, JournalEntry, JournalEntryLine, Supplier
from core.project_services import serialize_project


class GlSupplierProjectModelTests(TestCase):
    def setUp(self) -> None:
        self.currency = Currency.objects.create(
            code="EGP",
            name="Egyptian Pound",
            conversion_rate_to_egp=Decimal("1.0000"),
            is_fixed=True,
            is_active=True,
        )
        self.ap_account = BankAccount.objects.create(
            code="21100",
            name="Accounts Payable EGP",
            account_type="accounts_payable",
            detail_type="accounts_payable",
            currency=self.currency,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )
        self.bank_account = BankAccount.objects.create(
            code="11100",
            name="Cash EGP",
            account_type="cash_and_equivalents",
            detail_type="cash_on_hand",
            currency=self.currency,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )

    def test_bill_and_payment_change_live_ap_without_touching_reported_balance(self) -> None:
        supplier = Supplier.objects.create(
            currency=self.currency,
            display_name="QB Supplier",
            reported_open_balance=Decimal("999.00"),
            is_active=True,
        )
        bill = create_bill(
            {
                "supplier_id": supplier.id,
                "currency_id": self.currency.id,
                "bill_date": date(2026, 1, 1),
                "due_date": date(2026, 1, 15),
                "payment_term_id": None,
                "bill_no": "QB-BILL-1",
                "memo": "GL import bill",
                "amounts_are": "exclusive",
                "category_lines": [
                    {
                        "chart_account_id": self.ap_account.id,
                        "description": "GL import bill",
                        "amount": "100.00",
                        "tax_rate_id": None,
                    }
                ],
                "item_lines": [],
            },
            user=None,
            import_mode=True,
            post_to_register=False,
        )
        create_bill_payment(
            {
                "payment_account_id": self.bank_account.id,
                "payment_date": date(2026, 1, 2),
                "currency_id": self.currency.id,
                "memo": "GL payment",
                "lines": [{"bill_id": bill["id"], "payment_amount": "100.00", "credit_applied": "0"}],
            },
            user=None,
            post_to_register=False,
        )
        supplier.refresh_from_db()
        self.assertEqual(supplier.reported_open_balance, Decimal("999.00"))
        self.assertEqual(calc_supplier_open_balance(supplier.id), Decimal("0.00"))

    def test_project_serializer_exposes_reference_and_computed_rollups(self) -> None:
        customer = Customer.objects.create(
            currency=self.currency,
            name="Demo Customer",
            display_name="Demo Customer",
            is_active=True,
        )
        project = CustomerProject.objects.create(
            customer=customer,
            name="Project 108",
            reported_income=Decimal("500.00"),
            reported_costs=Decimal("120.00"),
            reported_profit=Decimal("380.00"),
            is_active=True,
        )
        journal = JournalEntry.objects.create(
            journal_no=1001,
            journal_date=date(2026, 1, 1),
            currency=self.currency,
            memo="Project income",
            is_posted=True,
        )
        JournalEntryLine.objects.create(
            journal_entry=journal,
            line_no=1,
            bank_account=self.bank_account,
            debit=Decimal("0.00"),
            credit=Decimal("200.00"),
            description="Income line",
            project=project,
        )
        payload = serialize_project(project, include_summary=True)
        self.assertEqual(payload["reference_income"], "500.00")
        self.assertEqual(payload["computed_income"], "200.00")
        self.assertEqual(payload["income"], "200.00")
        self.assertEqual(payload["costs"], payload["live_costs"])
