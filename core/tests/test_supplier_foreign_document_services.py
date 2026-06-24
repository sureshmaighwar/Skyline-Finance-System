"""Tests for foreign-currency supplier AP document FX lookup and repair."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from django.test import TestCase

from core.accounting_docs_services import create_bill
from core.models import BankAccount, Currency, Supplier
from core.supplier_foreign_document_services import (
    IndexedSupplierWorkbookRow,
    SupplierForeignWorkbookIndex,
    is_foreign_currency_supplier,
    normalize_supplier_key,
    parse_fx_row_for_supplier,
    resolve_document_amounts_for_supplier,
    resolve_foreign_document_amount,
)
from core.import_services.gl_foreign_workbook_parser import ParsedForeignWorkbookRow


class SupplierForeignDocumentServiceTests(TestCase):
    def setUp(self) -> None:
        self.egp = Currency.objects.create(
            code="EGP",
            name="Egyptian Pound",
            conversion_rate_to_egp=Decimal("1.0000"),
            is_fixed=True,
            is_active=True,
        )
        self.usd = Currency.objects.create(
            code="USD",
            name="US Dollar",
            conversion_rate_to_egp=Decimal("48.0000"),
            is_fixed=False,
            is_active=True,
        )
        self.ap = BankAccount.objects.create(
            code="21101",
            name="Accounts Payable USD",
            account_type="accounts_payable",
            detail_type="accounts_payable",
            currency=self.usd,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )
        self.supplier = Supplier.objects.create(
            currency=self.usd,
            display_name="Nile Dolphin",
            is_active=True,
        )

    def test_normalize_supplier_key(self) -> None:
        self.assertEqual(normalize_supplier_key("Nile Dolphin"), "niledolphin")

    def test_is_foreign_currency_supplier(self) -> None:
        self.assertTrue(is_foreign_currency_supplier(self.supplier))
        egp_supplier = Supplier.objects.create(
            currency=self.egp,
            display_name="Local Vendor",
            is_active=True,
        )
        self.assertFalse(is_foreign_currency_supplier(egp_supplier))

    def test_parse_fx_row_for_supplier(self) -> None:
        row = ParsedForeignWorkbookRow(
            sheet_name="21101 Accounts Payable USD",
            source_row_number=10,
            raw_payload={
                "Date": "2024-01-15",
                "Transaction Type": "Bill",
                "Amount": "38400",
                "Name": "Nile Dolphin",
            },
            fx_payload={
                "Foreign Amount": "800",
                "Exchange Rate": "48",
                "Line Currency": "USD",
            },
        )
        parsed = parse_fx_row_for_supplier(row, "USD")
        self.assertEqual(parsed["foreign_amount"], Decimal("800.00"))
        self.assertEqual(parsed["ledger_amount"], Decimal("38400.00"))

    def test_resolve_foreign_document_amount_from_index(self) -> None:
        index = SupplierForeignWorkbookIndex()
        indexed = IndexedSupplierWorkbookRow(
            sheet_name="21101 AP",
            source_row_number=1,
            entry_date=date(2024, 1, 15),
            tx_type="Bill",
            name="Nile Dolphin",
            memo="",
            num="",
            ledger_amount=Decimal("38400.00"),
            side="credit",
            foreign_amount=Decimal("800.00"),
            exchange_rate=Decimal("48"),
            currency_code="USD",
        )
        index.add_row(indexed, normalize_supplier_key("Nile Dolphin"))
        lookup = resolve_foreign_document_amount(
            self.supplier,
            entry_date=date(2024, 1, 15),
            ledger_amount_egp=Decimal("38400"),
            tx_type="Bill",
            index=index,
        )
        self.assertIsNotNone(lookup)
        assert lookup is not None
        self.assertEqual(lookup.foreign_amount, Decimal("800.00"))
        self.assertEqual(lookup.currency_code, "USD")

    def test_resolve_document_amounts_for_supplier(self) -> None:
        index = SupplierForeignWorkbookIndex()
        indexed = IndexedSupplierWorkbookRow(
            sheet_name="21101 AP",
            source_row_number=1,
            entry_date=date(2024, 1, 15),
            tx_type="Bill",
            name="Nile Dolphin",
            memo="",
            num="",
            ledger_amount=Decimal("38400.00"),
            side="credit",
            foreign_amount=Decimal("800.00"),
            exchange_rate=Decimal("48"),
            currency_code="USD",
        )
        index.add_row(indexed, normalize_supplier_key("Nile Dolphin"))
        amount, currency_id, rate = resolve_document_amounts_for_supplier(
            self.supplier,
            ledger_amount=Decimal("38400"),
            entry_date=date(2024, 1, 15),
            tx_type="Bill",
            index=index,
        )
        self.assertEqual(amount, Decimal("800.00"))
        self.assertEqual(currency_id, self.usd.id)
        self.assertEqual(rate, Decimal("48"))

    def test_create_bill_rejects_egp_for_foreign_supplier(self) -> None:
        with self.assertRaises(ValueError):
            create_bill(
                {
                    "supplier_id": self.supplier.id,
                    "currency_id": self.egp.id,
                    "bill_date": date(2024, 1, 1),
                    "due_date": date(2024, 1, 15),
                    "bill_no": "BAD-1",
                    "memo": "Should fail",
                    "amounts_are": "exclusive",
                    "category_lines": [
                        {
                            "chart_account_id": self.ap.id,
                            "description": "Test",
                            "amount": "100.00",
                            "tax_rate_id": None,
                        }
                    ],
                    "item_lines": [],
                },
                user=None,
                import_mode=False,
            )

    def test_is_supplier_ap_workbook_sheet(self) -> None:
        from core.supplier_foreign_document_services import is_supplier_ap_workbook_sheet

        self.assertTrue(is_supplier_ap_workbook_sheet("21101 Accounts Payable (AP) - U"))
        self.assertFalse(is_supplier_ap_workbook_sheet("Exchange Gain or Loss-1"))

    def test_find_bill_for_missing_payment_prefers_open_bill(self) -> None:
        from core.supplier_foreign_document_services import find_bill_for_missing_payment

        bill = create_bill(
            {
                "supplier_id": self.supplier.id,
                "currency_id": self.usd.id,
                "bill_date": date(2025, 10, 2),
                "due_date": date(2025, 10, 16),
                "bill_no": "MISS-1",
                "memo": "open",
                "amounts_are": "exclusive",
                "category_lines": [
                    {
                        "chart_account_id": self.ap.id,
                        "description": "Test",
                        "amount": "360.00",
                        "tax_rate_id": None,
                    }
                ],
                "item_lines": [],
            },
            user=None,
            import_mode=True,
        )
        found = find_bill_for_missing_payment(
            self.supplier,
            date(2025, 10, 2),
            foreign_amount=Decimal("360.00"),
            ledger_amount=Decimal("17280.00"),
        )
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.id, bill["id"])
