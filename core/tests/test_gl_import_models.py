"""Model-level tests for GL importer run artifacts."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import IntegrityError
from django.db import transaction
from django.test import TestCase

from core.import_services.gl_register_metadata_repair import repair_gl_register_import_metadata
from core.models import (
    BankAccount,
    BankRegisterEntry,
    BankTransactionType,
    Currency,
    ImportRun,
    RawLedgerRow,
)


class GlImportModelsTests(TestCase):
    def setUp(self) -> None:
        self.currency = Currency.objects.create(
            code="EGP",
            name="Egyptian Pound",
            conversion_rate_to_egp=Decimal("1.0000"),
            is_fixed=True,
            is_active=True,
        )
        self.account = BankAccount.objects.create(
            code="11100",
            name="Main Cash",
            account_type="cash_and_equivalents",
            detail_type="cash_on_hand",
            currency=self.currency,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )
        self.expense_account = BankAccount.objects.create(
            code="61000",
            name="Repairs Expense",
            account_type="expense",
            detail_type="repairs_maintenance",
            currency=self.currency,
            starting_balance=Decimal("0.00"),
            receptionist_register=False,
            is_active=True,
        )
        self.tx_type, _ = BankTransactionType.objects.get_or_create(
            name="Journal Entry",
            defaults={"kind": "journal", "is_active": True},
        )
        self.run_1 = ImportRun.objects.create(
            organization_id=7,
            mode=ImportRun.MODE_INITIAL_MIGRATION,
            source_file_hash="a" * 64,
        )
        self.run_2 = ImportRun.objects.create(
            organization_id=8,
            mode=ImportRun.MODE_INITIAL_MIGRATION,
            source_file_hash="b" * 64,
        )

    def test_import_run_queryset_filters_by_organization(self) -> None:
        org_7_ids = list(ImportRun.objects.for_organization(7).values_list("id", flat=True))
        self.assertEqual(org_7_ids, [self.run_1.id])

    def test_raw_ledger_row_enforces_org_fingerprint_uniqueness(self) -> None:
        RawLedgerRow.objects.create(
            import_run=self.run_1,
            organization_id=7,
            source_sheet_name="11100 Cash",
            source_row_number=2,
            raw_payload={"Transaction Type": "Journal Entry"},
            raw_row_fingerprint="fp-raw-1",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RawLedgerRow.objects.create(
                    import_run=self.run_1,
                    organization_id=7,
                    source_sheet_name="11100 Cash",
                    source_row_number=3,
                    raw_payload={"Transaction Type": "Journal Entry"},
                    raw_row_fingerprint="fp-raw-1",
                )

        # Same fingerprint can exist in another organization.
        RawLedgerRow.objects.create(
            import_run=self.run_2,
            organization_id=8,
            source_sheet_name="11100 Cash",
            source_row_number=2,
            raw_payload={"Transaction Type": "Journal Entry"},
            raw_row_fingerprint="fp-raw-1",
        )

    def test_register_entry_enforces_run_raw_fingerprint_uniqueness(self) -> None:
        BankRegisterEntry.objects.create(
            bank_account=self.account,
            entry_date=date(2026, 1, 1),
            transaction_type=self.tx_type,
            side="debit",
            amount=Decimal("100.00"),
            source_type=BankRegisterEntry.SOURCE_MANUAL,
            import_run=self.run_1,
            source_sheet_name="11100 Cash",
            source_row_number=15,
            raw_row_fingerprint="fp-reg-1",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BankRegisterEntry.objects.create(
                    bank_account=self.account,
                    entry_date=date(2026, 1, 1),
                    transaction_type=self.tx_type,
                    side="debit",
                    amount=Decimal("100.00"),
                    source_type=BankRegisterEntry.SOURCE_MANUAL,
                    import_run=self.run_1,
                    source_sheet_name="11100 Cash",
                    source_row_number=16,
                    raw_row_fingerprint="fp-reg-1",
                )

    def test_repair_backfills_imported_register_source_chart_and_unit_metadata(self) -> None:
        row = RawLedgerRow.objects.create(
            import_run=self.run_1,
            organization_id=7,
            source_sheet_name="11100 Main Cash",
            source_row_number=22,
            raw_payload={
                "Date": "2026-01-03",
                "Transaction Type": "Expense",
                "Num": "EXP-22",
                "Name": "Maintenance Vendor",
                "Memo/Description": "Fix AC",
                "Split": "61000 Repairs Expense",
                "Amount": "-150.00",
                "Customer": "Cash customer EGP: Unit8",
                "Distribution Account": "11100 Main Cash",
            },
            raw_row_fingerprint="fp-repair-expense",
            entry_date=date(2026, 1, 3),
            transaction_type="Expense",
            amount=Decimal("-150.00"),
        )
        register = BankRegisterEntry.objects.create(
            bank_account=self.account,
            entry_date=date(2026, 1, 3),
            transaction_type=BankTransactionType.objects.get_or_create(
                name="Expense",
                defaults={"kind": "expense", "is_active": True},
            )[0],
            side="credit",
            amount=Decimal("150.00"),
            source_type=BankRegisterEntry.SOURCE_MANUAL,
            import_run=self.run_1,
            source_sheet_name=row.source_sheet_name,
            source_row_number=row.source_row_number,
            raw_row_fingerprint=row.raw_row_fingerprint,
        )

        result = repair_gl_register_import_metadata(import_run_id=self.run_1.id, confirm=True)

        self.assertEqual(result["updated"], 1)
        register.refresh_from_db()
        self.assertEqual(register.source_type, BankRegisterEntry.SOURCE_EXPENSE)
        self.assertEqual(register.chart_account_id, self.expense_account.id)
        self.assertEqual(register.ref_number, "EXP-22")
        self.assertEqual(register.unit_label, "Unit8")
        self.assertEqual(register.qb_extra["customer_raw"], "Cash customer EGP: Unit8")
