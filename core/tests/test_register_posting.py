"""Integration tests for double-entry register posting."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.test import TestCase

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT
from core.bank_services import compute_register_balance_delta
from core.expense_services import (
    _category_summary,
    create_expense,
    post_expense_to_register,
)
from core.models import (
    BankAccount,
    BankRegisterEntry,
    Bill,
    BillCategoryLine,
    BillPayment,
    BillPaymentLine,
    Currency,
    Expense,
    ExpenseLine,
    Supplier,
)
from core.register_posting_services import build_expense_register_specs


class RegisterPostingExpenseTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.payment_account = BankAccount.objects.create(
            code="11107",
            name="Cash",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.expense_account = BankAccount.objects.create(
            code="51106",
            name="visa",
            account_type="expenses",
            currency=self.currency,
            starting_balance=Decimal("2500"),
        )
        self.user = None

    def test_post_expense_creates_debit_and_credit_register_rows(self) -> None:
        expense = Expense.objects.create(
            ref_no=5856,
            payment_account=self.payment_account,
            payment_date=date(2026, 6, 21),
            currency=self.currency,
            subtotal=Decimal("100"),
            tax_total=Decimal("0"),
            total=Decimal("100"),
            total_egp=Decimal("100"),
        )
        ExpenseLine.objects.create(
            expense=expense,
            chart_account=self.expense_account,
            amount=Decimal("100"),
            tax_amount=Decimal("0"),
        )
        post_expense_to_register(expense, self.user)

        rows = BankRegisterEntry.objects.filter(source_type=BankRegisterEntry.SOURCE_EXPENSE, source_id=expense.id)
        self.assertEqual(rows.count(), 2)

        cat_row = rows.get(bank_account=self.expense_account)
        self.assertEqual(cat_row.side, SIDE_DEBIT)
        self.assertEqual(cat_row.amount, Decimal("100.00"))

        pay_row = rows.get(bank_account=self.payment_account)
        self.assertEqual(pay_row.side, SIDE_CREDIT)
        self.assertEqual(pay_row.amount, Decimal("100.00"))
        self.assertEqual(pay_row.chart_account_id, self.expense_account.id)

    def test_expense_category_register_updates_balance_delta(self) -> None:
        expense = Expense.objects.create(
            ref_no=5857,
            payment_account=self.payment_account,
            payment_date=date(2026, 6, 21),
            currency=self.currency,
            subtotal=Decimal("100"),
            tax_total=Decimal("0"),
            total=Decimal("100"),
            total_egp=Decimal("100"),
        )
        ExpenseLine.objects.create(
            expense=expense,
            chart_account=self.expense_account,
            amount=Decimal("100"),
            tax_amount=Decimal("0"),
        )
        post_expense_to_register(expense, self.user)
        delta = compute_register_balance_delta(self.expense_account)
        self.assertEqual(delta, Decimal("100.00"))

    def test_create_expense_service_posts_both_accounts(self) -> None:
        payload = {
            "payment_account_id": self.payment_account.id,
            "payment_date": "2026-06-21",
            "currency_id": self.currency.id,
            "lines": [{"chart_account_id": self.expense_account.id, "amount": "100.00"}],
        }
        result = create_expense(payload, self.user)
        expense_id = result["id"]
        self.assertEqual(
            BankRegisterEntry.objects.filter(
                source_type=BankRegisterEntry.SOURCE_EXPENSE,
                source_id=expense_id,
            ).count(),
            2,
        )

    def test_category_summary_uses_chart_account_label(self) -> None:
        expense = Expense.objects.create(
            ref_no=5858,
            payment_account=self.payment_account,
            payment_date=date(2026, 6, 21),
            currency=self.currency,
            total=Decimal("100"),
            subtotal=Decimal("100"),
            tax_total=Decimal("0"),
            total_egp=Decimal("100"),
        )
        line = ExpenseLine.objects.create(
            expense=expense,
            chart_account=self.expense_account,
            amount=Decimal("100"),
        )
        summary = _category_summary([line])
        self.assertEqual(summary, "51106 visa")

    def test_post_expense_requires_chart_account(self) -> None:
        expense = Expense.objects.create(
            ref_no=5859,
            payment_account=self.payment_account,
            payment_date=date(2026, 6, 21),
            currency=self.currency,
            total=Decimal("100"),
            subtotal=Decimal("100"),
            tax_total=Decimal("0"),
            total_egp=Decimal("100"),
        )
        with self.assertRaises(ValueError):
            build_expense_register_specs(expense)


class RegisterPostingBillPaymentTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.ap_account = BankAccount.objects.create(
            code="21100",
            name="Accounts Payable",
            account_type="accounts_payable",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.payment_account = BankAccount.objects.create(
            code="11101",
            name="Bank EGP",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.expense_account = BankAccount.objects.create(
            code="61001",
            name="Misc Expense",
            account_type="expenses",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.supplier = Supplier.objects.create(
            display_name="Test Vendor",
            currency=self.currency,
        )
        self.user = None

    def test_bill_payment_posts_ap_and_payment_account(self) -> None:
        from core.accounting_docs_services import post_bill_payment_to_register

        bill = Bill.objects.create(
            supplier=self.supplier,
            bill_date=date(2026, 6, 1),
            currency=self.currency,
            total=Decimal("500"),
            subtotal=Decimal("500"),
            tax_total=Decimal("0"),
            balance_due=Decimal("500"),
        )
        BillCategoryLine.objects.create(
            bill=bill,
            chart_account=self.expense_account,
            amount=Decimal("500"),
            tax_amount=Decimal("0"),
        )
        payment = BillPayment.objects.create(
            payment_account=self.payment_account,
            payment_date=date(2026, 6, 15),
            currency=self.currency,
            total_amount=Decimal("500"),
        )
        BillPaymentLine.objects.create(
            bill_payment=payment,
            bill=bill,
            payment_amount=Decimal("500"),
            credit_applied=Decimal("0"),
        )
        post_bill_payment_to_register(payment, self.user)

        rows = BankRegisterEntry.objects.filter(
            source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT,
            source_id=payment.id,
        )
        self.assertEqual(rows.count(), 2)
        self.assertTrue(rows.filter(bank_account=self.ap_account, side=SIDE_DEBIT).exists())
        self.assertTrue(rows.filter(bank_account=self.payment_account, side=SIDE_CREDIT).exists())

    def test_create_bill_payment_service_posts_both_sides(self) -> None:
        from core.accounting_docs_services import create_bill_payment

        bill = Bill.objects.create(
            supplier=self.supplier,
            bill_date=date(2026, 6, 1),
            currency=self.currency,
            total=Decimal("200"),
            subtotal=Decimal("200"),
            tax_total=Decimal("0"),
            balance_due=Decimal("200"),
        )
        BillCategoryLine.objects.create(
            bill=bill,
            chart_account=self.expense_account,
            amount=Decimal("200"),
            tax_amount=Decimal("0"),
        )
        create_bill_payment(
            {
                "payment_account_id": self.payment_account.id,
                "payment_date": "2026-06-15",
                "currency_id": self.currency.id,
                "lines": [{"bill_id": bill.id, "payment_amount": "200", "credit_applied": "0"}],
            },
            self.user,
        )
        payment = BillPayment.objects.latest("id")
        rows = BankRegisterEntry.objects.filter(
            source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT,
            source_id=payment.id,
        )
        self.assertEqual(rows.count(), 2)


class RepairRegisterPostingsCommandTests(TestCase):
    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.payment_account = BankAccount.objects.create(
            code="11199",
            name="Repair Cash",
            account_type="cash_and_equivalents",
            currency=self.currency,
        )
        self.expense_account = BankAccount.objects.create(
            code="51999",
            name="Repair Expense",
            account_type="expenses",
            currency=self.currency,
        )

    def test_repost_expense_is_idempotent(self) -> None:
        expense = Expense.objects.create(
            ref_no=99001,
            payment_account=self.payment_account,
            payment_date=date(2026, 6, 21),
            currency=self.currency,
            subtotal=Decimal("50"),
            tax_total=Decimal("0"),
            total=Decimal("50"),
            total_egp=Decimal("50"),
        )
        ExpenseLine.objects.create(
            expense=expense,
            chart_account=self.expense_account,
            amount=Decimal("50"),
        )
        post_expense_to_register(expense, None)
        post_expense_to_register(expense, None)
        count = BankRegisterEntry.objects.filter(
            source_type=BankRegisterEntry.SOURCE_EXPENSE,
            source_id=expense.id,
        ).count()
        self.assertEqual(count, 2)
