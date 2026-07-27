"""Tests for register manual form routing to linked documents."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT, TRANSACTION_KIND_EXPENSE
from core.bank_services import create_register_entry
from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransactionType,
    Bill,
    BillPayment,
    Currency,
    Expense,
    InvoicePayment,
    JournalEntry,
    Supplier,
)
from core.register_manual_services import (
    REGISTER_MISC_SUPPLIER_NAME,
    get_or_create_register_misc_supplier,
    normalize_register_amount,
)


class NormalizeRegisterAmountTests(SimpleTestCase):
    def test_negative_becomes_positive(self) -> None:
        self.assertEqual(normalize_register_amount("-50"), Decimal("50.00"))

    def test_zero_raises(self) -> None:
        with self.assertRaisesMessage(ValueError, "Amount cannot be zero"):
            normalize_register_amount("0")


class RegisterManualRouterIntegrationTests(TestCase):
    databases = {"default"}

    def setUp(self) -> None:
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": Decimal("1"), "is_fixed": True},
        )
        self.expense_account = BankAccount.objects.create(
            code="RM51101",
            name="RM Expense Cat",
            account_type="expenses",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.ap_account = BankAccount.objects.create(
            code="RM21100",
            name="RM Accounts Payable",
            account_type="accounts_payable",
            detail_type="accounts_payable",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.cash_account = BankAccount.objects.create(
            code="RM11101",
            name="RM Cash",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.other_cash = BankAccount.objects.create(
            code="RM11102",
            name="RM Cash 2",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.expense_type, _ = BankTransactionType.objects.get_or_create(
            name="Expense",
            defaults={"kind": TRANSACTION_KIND_EXPENSE, "is_active": True},
        )
        self.journal_type, _ = BankTransactionType.objects.get_or_create(
            name="Journal Entry",
            defaults={"kind": "other", "is_active": True},
        )
        self.transfer_type, _ = BankTransactionType.objects.get_or_create(
            name="Transfer",
            defaults={"kind": "other", "is_active": True},
        )
        self.bill_payment_type, _ = BankTransactionType.objects.get_or_create(
            name="Bill Payment",
            defaults={"kind": "payment", "is_active": True},
        )
        self.deposit_type, _ = BankTransactionType.objects.get_or_create(
            name="Deposit",
            defaults={"kind": "payment", "is_active": True},
        )
        self.other_type, _ = BankTransactionType.objects.get_or_create(
            name="RM Other Payment",
            defaults={"kind": "other", "is_active": True},
        )
        self.user = None

    def _payload(self, **overrides):
        base = {
            "entry_date": date(2026, 6, 21),
            "side": SIDE_CREDIT,
            "amount": Decimal("100.00"),
            "memo": "register manual test",
            "chart_account_id": self.expense_account.id,
        }
        base.update(overrides)
        return base

    def test_minimal_expense_creates_linked_expense_and_register_row(self) -> None:
        result = create_register_entry(
            self.cash_account,
            self._payload(transaction_type_id=self.expense_type.id),
            self.user,
        )
        self.assertEqual(result["source"], "expense")
        self.assertTrue(Expense.objects.exists())
        row = BankRegisterEntry.objects.get(bank_account=self.cash_account, source_type=BankRegisterEntry.SOURCE_EXPENSE)
        self.assertEqual(row.side, SIDE_CREDIT)
        self.assertEqual(row.amount, Decimal("100.00"))

    def test_journal_entry_unblocked(self) -> None:
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.journal_type.id,
                side=SIDE_DEBIT,
                amount=Decimal("25.00"),
            ),
            self.user,
        )
        self.assertEqual(result["source"], "journal")
        self.assertTrue(JournalEntry.objects.exists())
        row = BankRegisterEntry.objects.get(bank_account=self.cash_account, source_type=BankRegisterEntry.SOURCE_JOURNAL)
        self.assertEqual(row.side, SIDE_DEBIT)

    def test_transfer_with_counterparty_bank_account(self) -> None:
        create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.transfer_type.id,
                side=SIDE_CREDIT,
                chart_account_id=self.other_cash.id,
                amount=Decimal("40.00"),
            ),
            self.user,
        )
        rows = BankRegisterEntry.objects.filter(source_type=BankRegisterEntry.SOURCE_TRANSFER)
        self.assertEqual(rows.count(), 2)
        self.assertTrue(rows.filter(bank_account=self.cash_account, side=SIDE_CREDIT).exists())
        self.assertTrue(rows.filter(bank_account=self.other_cash, side=SIDE_DEBIT).exists())

    def test_transfer_with_non_bank_account_raises_instead_of_journal(self) -> None:
        with self.assertRaisesMessage(ValueError, "Transfer requires another bank/cash account"):
            create_register_entry(
                self.cash_account,
                self._payload(
                    transaction_type_id=self.transfer_type.id,
                    side=SIDE_CREDIT,
                    chart_account_id=self.expense_account.id,
                    amount=Decimal("40.00"),
                ),
                self.user,
            )
        self.assertFalse(JournalEntry.objects.exists())
        self.assertFalse(BankRegisterEntry.objects.filter(source_type=BankRegisterEntry.SOURCE_TRANSFER).exists())

    def test_transfer_with_same_register_account_raises(self) -> None:
        with self.assertRaisesMessage(ValueError, "must be different"):
            create_register_entry(
                self.cash_account,
                self._payload(
                    transaction_type_id=self.transfer_type.id,
                    side=SIDE_CREDIT,
                    chart_account_id=self.cash_account.id,
                    amount=Decimal("40.00"),
                ),
                self.user,
            )
        self.assertFalse(JournalEntry.objects.exists())
        self.assertFalse(BankRegisterEntry.objects.filter(source_type=BankRegisterEntry.SOURCE_TRANSFER).exists())

    def test_bill_payment_creates_payment_and_cash_row(self) -> None:
        create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.bill_payment_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("75.00"),
            ),
            self.user,
        )
        self.assertTrue(BillPayment.objects.exists())
        row = BankRegisterEntry.objects.get(
            bank_account=self.cash_account,
            source_type=BankRegisterEntry.SOURCE_BILL_PAYMENT,
        )
        self.assertEqual(row.side, SIDE_CREDIT)

    def test_deposit_creates_journal_without_invoices(self) -> None:
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.deposit_type.id,
                side=SIDE_DEBIT,
                amount=Decimal("60.00"),
            ),
            self.user,
        )
        self.assertFalse(InvoicePayment.objects.exists())
        self.assertTrue(JournalEntry.objects.exists())
        self.assertEqual(result["source"], "journal")
        row = BankRegisterEntry.objects.get(
            bank_account=self.cash_account,
            source_type=BankRegisterEntry.SOURCE_JOURNAL,
        )
        self.assertEqual(row.side, SIDE_DEBIT)

    def test_negative_amount_normalized(self) -> None:
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.expense_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("-50.00"),
            ),
            self.user,
        )
        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.amount, Decimal("50.00"))

    def test_register_only_type_creates_manual_row(self) -> None:
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.other_type.id,
                side=SIDE_DEBIT,
                amount=Decimal("10.00"),
            ),
            self.user,
        )
        self.assertEqual(result["source"], "manual")
        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.source_type, BankRegisterEntry.SOURCE_MANUAL)

    def test_misc_supplier_created_for_bill_payment(self) -> None:
        create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.bill_payment_type.id,
                amount=Decimal("30.00"),
            ),
            self.user,
        )
        self.assertTrue(Supplier.objects.filter(display_name="Register Manual").exists())

    def test_expense_eur_entry_currency_stamps_register_fx(self) -> None:
        eur, _ = Currency.objects.get_or_create(
            code="EUR",
            defaults={"name": "Euro", "conversion_rate_to_egp": Decimal("61.85"), "is_fixed": False},
        )
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.expense_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("10"),
                entry_currency_id=eur.id,
                exchange_rate=Decimal("61.85"),
            ),
            self.user,
        )
        expense = Expense.objects.get()
        self.assertEqual(expense.currency_id, self.currency.id)
        self.assertEqual(result["foreign_amount"], "10.00")
        self.assertEqual(result["entry_currency_code"], "EUR")
        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.foreign_amount, Decimal("10.00"))
        self.assertEqual(row.entry_currency_id, eur.id)
        self.assertEqual(row.amount, Decimal("618.50"))

    def test_journal_eur_entry_currency_stamps_register_fx(self) -> None:
        eur, _ = Currency.objects.get_or_create(
            code="EUR",
            defaults={"name": "Euro", "conversion_rate_to_egp": Decimal("61.85"), "is_fixed": False},
        )
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.journal_type.id,
                side=SIDE_DEBIT,
                amount=Decimal("10"),
                entry_currency_id=eur.id,
                exchange_rate=Decimal("61.85"),
            ),
            self.user,
        )
        journal = JournalEntry.objects.get()
        self.assertEqual(journal.currency_id, self.currency.id)
        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.foreign_amount, Decimal("10.00"))
        self.assertEqual(row.entry_currency_id, eur.id)

    def test_negative_eur_amount_normalized_with_fx(self) -> None:
        eur, _ = Currency.objects.get_or_create(
            code="EUR",
            defaults={"name": "Euro", "conversion_rate_to_egp": Decimal("61.85"), "is_fixed": False},
        )
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.expense_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("-10"),
                entry_currency_id=eur.id,
                exchange_rate=Decimal("61.85"),
            ),
            self.user,
        )
        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.foreign_amount, Decimal("10.00"))
        self.assertEqual(row.side, SIDE_CREDIT)

    def test_zero_amount_raises(self) -> None:
        with self.assertRaisesMessage(ValueError, "Amount cannot be zero"):
            create_register_entry(
                self.cash_account,
                self._payload(
                    transaction_type_id=self.expense_type.id,
                    amount=Decimal("0"),
                ),
                self.user,
            )

    def test_egp_cash_usd_bill_payment_posts_in_account_currency(self) -> None:
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": Decimal("52"), "is_fixed": False},
        )
        result = create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.bill_payment_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("100"),
                entry_currency_id=usd.id,
                exchange_rate=Decimal("52"),
            ),
            self.user,
        )
        payment = BillPayment.objects.get()
        self.assertEqual(payment.currency_id, self.currency.id)
        self.assertEqual(payment.total_amount, Decimal("5200.00"))
        self.assertEqual(result["amount"], "5200.00")
        self.assertEqual(result["foreign_amount"], "100.00")
        self.assertEqual(result["entry_currency_code"], "USD")

    def test_sar_cash_deposit_posts_journal_in_sar(self) -> None:
        sar, _ = Currency.objects.get_or_create(
            code="SAR",
            defaults={"name": "Saudi Riyal", "conversion_rate_to_egp": Decimal("12.5"), "is_fixed": False},
        )
        sar_cash = BankAccount.objects.create(
            code="RM11105",
            name="RM SAR Cash",
            account_type="cash_and_equivalents",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        sar_expense = BankAccount.objects.create(
            code="RM51105",
            name="RM SAR Expense",
            account_type="expenses",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        result = create_register_entry(
            sar_cash,
            {
                "entry_date": date(2026, 6, 21),
                "side": SIDE_DEBIT,
                "amount": Decimal("100.00"),
                "memo": "SAR deposit",
                "chart_account_id": sar_expense.id,
                "transaction_type_id": self.deposit_type.id,
            },
            self.user,
        )
        self.assertEqual(result["source"], "journal")
        journal = JournalEntry.objects.get()
        self.assertEqual(journal.currency_id, sar.id)
        row = BankRegisterEntry.objects.get(bank_account=sar_cash, source_type=BankRegisterEntry.SOURCE_JOURNAL)
        self.assertEqual(row.amount, Decimal("100.00"))
        self.assertEqual(row.side, SIDE_DEBIT)

    def test_sar_cash_egp_amount_converts_to_sar_ledger(self) -> None:
        sar, _ = Currency.objects.get_or_create(
            code="SAR",
            defaults={"name": "Saudi Riyal", "conversion_rate_to_egp": Decimal("12.5"), "is_fixed": False},
        )
        sar_cash = BankAccount.objects.create(
            code="RM11105B",
            name="RM SAR Cash B",
            account_type="cash_and_equivalents",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        sar_expense = BankAccount.objects.create(
            code="RM51105B",
            name="RM SAR Expense B",
            account_type="expenses",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        result = create_register_entry(
            sar_cash,
            {
                "entry_date": date(2026, 6, 21),
                "side": SIDE_DEBIT,
                "amount": Decimal("125"),
                "memo": "EGP on SAR",
                "chart_account_id": sar_expense.id,
                "transaction_type_id": self.deposit_type.id,
                "entry_currency_id": self.currency.id,
                "exchange_rate": Decimal("1"),
            },
            self.user,
        )
        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.amount, Decimal("10.00"))
        self.assertEqual(row.foreign_amount, Decimal("125.00"))
        self.assertEqual(row.entry_currency_id, self.currency.id)


    def test_bill_payment_marks_register_bill_paid(self) -> None:
        from core.models import Bill

        create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.bill_payment_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("100.00"),
            ),
            self.user,
        )
        bill = Bill.objects.get()
        self.assertEqual(bill.status, Bill.STATUS_PAID)
        self.assertEqual(bill.balance_due, Decimal("0"))

    def test_usd_on_sar_register_rate_display_2dp(self) -> None:
        from core.bank_services import serialize_register_entry

        sar, _ = Currency.objects.get_or_create(
            code="SAR",
            defaults={"name": "Saudi Riyal", "conversion_rate_to_egp": Decimal("12.5"), "is_fixed": False},
        )
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": Decimal("52"), "is_fixed": False},
        )
        sar_cash = BankAccount.objects.create(
            code="RM11199",
            name="RM SAR FX",
            account_type="cash_and_equivalents",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        sar_expense = BankAccount.objects.create(
            code="RM51199",
            name="RM SAR Expense FX",
            account_type="expenses",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        result = create_register_entry(
            sar_cash,
            {
                "entry_date": date(2026, 6, 21),
                "side": SIDE_DEBIT,
                "amount": Decimal("100"),
                "memo": "USD on SAR",
                "chart_account_id": sar_expense.id,
                "transaction_type_id": self.deposit_type.id,
                "entry_currency_id": usd.id,
                "exchange_rate": Decimal("52"),
            },
            self.user,
        )
        row = BankRegisterEntry.objects.select_related("bank_account__currency", "entry_currency").get(pk=result["id"])
        payload = serialize_register_entry(row)
        self.assertEqual(payload["rate"], "1 USD = 4.16 SAR")
        self.assertEqual(payload["exchange_rate"], "52.00")

    def test_void_register_bill_payments_no_distinct_for_update(self) -> None:
        from core.accounting_docs_services import void_register_bill_payments

        create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.bill_payment_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("100.00"),
            ),
            self.user,
        )
        bill = Bill.objects.get()
        self.assertEqual(bill.status, Bill.STATUS_PAID)
        void_register_bill_payments(bill.id, self.user)
        bill.refresh_from_db()
        self.assertEqual(bill.status, Bill.STATUS_OPEN)
        self.assertEqual(bill.balance_due, Decimal("100.00"))
        self.assertFalse(BillPayment.objects.exists())

    def test_bill_payment_exact_rm_no_fifo(self) -> None:
        from core.accounting_docs_services import create_bill

        supplier = get_or_create_register_misc_supplier(self.currency.id, self.user)
        older = create_bill(
            {
                "supplier_id": supplier.id,
                "currency_id": self.currency.id,
                "bill_date": date(2026, 6, 20),
                "due_date": date(2026, 7, 20),
                "bill_no": f"RM-{self.cash_account.code}-2026-06-20-500.00",
                "memo": "older open bill",
                "amounts_are": Bill.AMOUNTS_EXCLUSIVE,
                "category_lines": [
                    {
                        "chart_account_id": self.expense_account.id,
                        "description": "older",
                        "amount": "500.00",
                        "tax_rate_id": None,
                    }
                ],
                "item_lines": [],
            },
            self.user,
            import_mode=True,
            post_to_register=False,
        )
        create_register_entry(
            self.cash_account,
            self._payload(
                transaction_type_id=self.bill_payment_type.id,
                side=SIDE_CREDIT,
                amount=Decimal("100.00"),
                entry_date=date(2026, 6, 21),
            ),
            self.user,
        )
        paid_bill = Bill.objects.exclude(pk=int(older["id"])).get()
        older_bill = Bill.objects.get(pk=int(older["id"]))
        self.assertEqual(paid_bill.status, Bill.STATUS_PAID)
        self.assertEqual(paid_bill.balance_due, Decimal("0"))
        self.assertEqual(older_bill.status, Bill.STATUS_OPEN)
        self.assertEqual(older_bill.balance_due, Decimal("500.00"))

    def test_bill_payment_fx_full_pay(self) -> None:
        sar, _ = Currency.objects.get_or_create(
            code="SAR",
            defaults={"name": "Saudi Riyal", "conversion_rate_to_egp": Decimal("12.5"), "is_fixed": False},
        )
        usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": Decimal("52"), "is_fixed": False},
        )
        sar_cash = BankAccount.objects.create(
            code="RM14300",
            name="RM SAR Pay",
            account_type="cash_and_equivalents",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        sar_expense = BankAccount.objects.create(
            code="RM54300",
            name="RM SAR Expense Pay",
            account_type="expenses",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        BankAccount.objects.create(
            code="RM24300",
            name="RM SAR Accounts Payable",
            account_type="accounts_payable",
            detail_type="accounts_payable",
            currency=sar,
            starting_balance=Decimal("0"),
        )
        create_register_entry(
            sar_cash,
            {
                "entry_date": date(2026, 6, 23),
                "side": SIDE_CREDIT,
                "amount": Decimal("100"),
                "memo": "USD bill payment on SAR",
                "chart_account_id": sar_expense.id,
                "transaction_type_id": self.bill_payment_type.id,
                "entry_currency_id": usd.id,
                "exchange_rate": Decimal("52"),
            },
            self.user,
        )
        bill = Bill.objects.get()
        self.assertEqual(bill.supplier.display_name, REGISTER_MISC_SUPPLIER_NAME)
        self.assertEqual(bill.total, Decimal("416.00"))
        self.assertEqual(bill.status, Bill.STATUS_PAID)
        self.assertEqual(bill.balance_due, Decimal("0"))


class CreateRegisterEntryRouterDelegationTests(SimpleTestCase):
    @patch("core.register_manual_services.route_register_manual_entry")
    def test_delegates_to_router(self, mock_route) -> None:
        mock_route.return_value = {"id": 1}
        account = BankAccount(id=5)
        create_register_entry(
            account,
            {"transaction_type_id": 1, "entry_date": date.today(), "side": "debit", "amount": "10"},
            None,
        )
        mock_route.assert_called_once()
