"""Tests for project services (transaction list + GL project resolution)."""

from __future__ import annotations

import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.test import TestCase, override_settings

from core.models import (
    BankAccount,
    BankRegisterEntry,
    Bill,
    BillCategoryLine,
    Currency,
    Customer,
    CustomerProject,
    Expense,
    ExpenseLine,
    Invoice,
    InvoiceLine,
    JournalEntry,
    JournalEntryLine,
    Supplier,
)
from core.project_services import (
    list_projects,
    list_project_transactions,
    normalize_gl_customer_unit_label,
    resolve_project_from_gl,
    resolve_project_ref_token,
)


def _isolated_gl_cache(testcase: TestCase) -> None:
    testcase._gl_cache_dir = tempfile.TemporaryDirectory()
    empty_csv = Path(testcase._gl_cache_dir.name) / "empty_csv"
    empty_csv.mkdir(parents=True, exist_ok=True)
    testcase.settings_override = override_settings(
        PROJECT_GL_CACHE_DIR=str(Path(testcase._gl_cache_dir.name) / "cache"),
        PROJECT_GL_CSV_DIR=str(empty_csv),
    )
    testcase.settings_override.enable()

    def _cleanup() -> None:
        testcase.settings_override.disable()
        testcase._gl_cache_dir.cleanup()

    testcase.addCleanup(_cleanup)


class ResolveProjectFromGlTests(TestCase):
    def setUp(self) -> None:
        _isolated_gl_cache(self)
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.customer = Customer.objects.create(name="Skyline Guest", currency=self.currency)
        self.project = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 108",
            external_ref="108",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )

    def test_matches_unit_number_in_name_column(self) -> None:
        matched = resolve_project_from_gl(name="Unit 108 maintenance", memo="")
        self.assertEqual(matched.id, self.project.id)

    def test_matches_external_ref_from_memo(self) -> None:
        matched = resolve_project_from_gl(name="", memo="Fill #108 plumbing")
        self.assertEqual(matched.id, self.project.id)

    def test_does_not_match_bare_account_code_in_memo(self) -> None:
        matched = resolve_project_from_gl(name="", memo="Transfer to 11101 NBE EGP")
        self.assertIsNone(matched)

    def test_matches_project_column_unit_108(self) -> None:
        matched = resolve_project_from_gl(project_col="Unit 108")
        self.assertEqual(matched.id, self.project.id)

    def test_matches_external_ref_from_project_column(self) -> None:
        matched = resolve_project_from_gl(project_col="108")
        self.assertEqual(matched.id, self.project.id)

    def test_matches_unit_column(self) -> None:
        matched = resolve_project_from_gl(unit_col="Unit 108")
        self.assertEqual(matched.id, self.project.id)

    def test_matches_customer_column_unit_108(self) -> None:
        matched = resolve_project_from_gl(customer_col="Unit 108")
        self.assertEqual(matched.id, self.project.id)

    def test_normalize_customer_unit_label_from_cash_customer_name(self) -> None:
        label = normalize_gl_customer_unit_label(name="Cash customer EGP:Unit 108", customer_col="")
        self.assertEqual(label, "Unit 108")

    def test_bare_number_search_matches_exact_unit_or_ref_only(self) -> None:
        unit_2 = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 2",
            external_ref="2",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        unit_102 = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 102",
            external_ref="102",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )

        result = list_projects(search="2", is_active="true", page=1, limit=50)

        ids = {row["id"] for row in result["results"]}
        self.assertIn(unit_2.id, ids)
        self.assertNotIn(unit_102.id, ids)

    def test_explicit_unit_search_remains_exact(self) -> None:
        unit_2 = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 2",
            external_ref="2",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        unit_102 = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 102",
            external_ref="102",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )

        result = list_projects(search="unit 2", is_active="true", page=1, limit=50)

        ids = {row["id"] for row in result["results"]}
        self.assertIn(unit_2.id, ids)
        self.assertNotIn(unit_102.id, ids)

    def test_ref_token_from_name_when_external_ref_empty(self) -> None:
        self.project.external_ref = ""
        self.project.save(update_fields=["external_ref"])
        self.assertEqual(resolve_project_ref_token(self.project), "108")


class ListProjectTransactionsTests(TestCase):
    def setUp(self) -> None:
        _isolated_gl_cache(self)
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.customer = Customer.objects.create(name="Owner", currency=self.currency)
        self.project = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 108",
            external_ref="108",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        self.other_project = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 999",
            external_ref="999",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        self.bank = BankAccount.objects.create(
            code="11199",
            name="Test Cash",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.expense_acct = BankAccount.objects.create(
            code="61999",
            name="Test Expense",
            account_type="expenses",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.supplier = Supplier.objects.create(
            display_name="Vendor A",
            currency=self.currency,
        )

    def test_only_includes_lines_with_matching_project_id(self) -> None:
        expense = Expense.objects.create(
            ref_no=9001,
            payment_account=self.bank,
            payment_date=date(2025, 3, 1),
            currency=self.currency,
            total=Decimal("100"),
            subtotal=Decimal("100"),
        )
        ExpenseLine.objects.create(
            expense=expense,
            chart_account=self.expense_acct,
            amount=Decimal("100"),
            project=self.project,
            customer=self.customer,
        )
        other_expense = Expense.objects.create(
            ref_no=9002,
            payment_account=self.bank,
            payment_date=date(2025, 3, 2),
            currency=self.currency,
            total=Decimal("50"),
            subtotal=Decimal("50"),
        )
        ExpenseLine.objects.create(
            expense=other_expense,
            chart_account=self.expense_acct,
            amount=Decimal("50"),
            project=self.other_project,
            customer=self.customer,
        )

        result = list_project_transactions(self.project.id)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["source_id"], expense.id)

    def test_excludes_voided_journal_lines(self) -> None:
        from django.utils import timezone

        posted = JournalEntry.objects.create(
            journal_no=101,
            journal_date=date(2025, 4, 1),
            currency=self.currency,
            is_posted=True,
        )
        JournalEntryLine.objects.create(
            journal_entry=posted,
            bank_account=self.expense_acct,
            debit=Decimal("25"),
            project=self.project,
            customer=self.customer,
        )
        voided = JournalEntry.objects.create(
            journal_no=102,
            journal_date=date(2025, 4, 2),
            currency=self.currency,
            is_posted=True,
            voided_at=timezone.now(),
        )
        JournalEntryLine.objects.create(
            journal_entry=voided,
            bank_account=self.expense_acct,
            debit=Decimal("75"),
            project=self.project,
            customer=self.customer,
        )

        result = list_project_transactions(self.project.id)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["source_id"], posted.id)

    def test_filters_by_transaction_type(self) -> None:
        bill = Bill.objects.create(
            supplier=self.supplier,
            bill_no="B-1",
            bill_date=date(2025, 5, 1),
            currency=self.currency,
            total=Decimal("40"),
            balance_due=Decimal("40"),
            status=Bill.STATUS_OPEN,
        )
        BillCategoryLine.objects.create(
            bill=bill,
            chart_account=self.expense_acct,
            amount=Decimal("40"),
            project=self.project,
        )

        result = list_project_transactions(self.project.id, tx_type="bill")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["type"], "Bill")

    def test_includes_invoices_matching_customer_unit_label(self) -> None:
        invoice = Invoice.objects.create(
            customer_unit_label="Unit 108",
            invoice_date=date(2025, 6, 1),
            currency=self.currency,
            total=Decimal("500.00"),
            subtotal=Decimal("500.00"),
            status=Invoice.STATUS_OPEN,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            description="Rental revenue",
            qty=Decimal("1"),
            rate=Decimal("500.00"),
            amount=Decimal("500.00"),
        )
        Invoice.objects.create(
            customer_unit_label="Unit 999",
            invoice_date=date(2025, 6, 2),
            currency=self.currency,
            total=Decimal("100.00"),
            subtotal=Decimal("100.00"),
            status=Invoice.STATUS_OPEN,
        )

        result = list_project_transactions(self.project.id)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["source"], "invoice")
        self.assertEqual(result["results"][0]["source_id"], invoice.id)


class ProjectRegisterParityTests(TestCase):
    def setUp(self) -> None:
        _isolated_gl_cache(self)
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.customer = Customer.objects.create(name="Owner", currency=self.currency)
        self.project = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 108",
            external_ref="108",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        self.bank = BankAccount.objects.create(
            code="991107",
            name="Units Rental Revenues Test",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        from core.models import BankTransactionType

        self.payment_type, _ = BankTransactionType.objects.get_or_create(
            name="Payment",
            defaults={"kind": "payment", "is_active": True},
        )

    def test_list_excludes_tagged_register_without_gl_cache(self) -> None:
        from core.models import BankRegisterEntry

        BankRegisterEntry.objects.create(
            bank_account=self.bank,
            transaction_type=self.payment_type,
            entry_date=date(2025, 12, 1),
            side="debit",
            amount=Decimal("1800.00"),
            memo="Booking Unit 108",
            entry_name="Cash customer EGP:Unit 108",
            qb_extra={"project_id": self.project.id, "project_ref": "108", "project_raw": "Unit 108"},
        )
        result = list_project_transactions(self.project.id)
        self.assertEqual(result["count"], 0)

    def test_list_uses_gl_cache_instead_of_register(self) -> None:
        from core.models import BankRegisterEntry
        from core.project_gl_index_services import save_project_gl_cache

        BankRegisterEntry.objects.create(
            bank_account=self.bank,
            transaction_type=self.payment_type,
            entry_date=date(2025, 12, 1),
            side="debit",
            amount=Decimal("1800.00"),
            memo="Booking Unit 108",
            entry_name="Cash customer EGP:Unit 108",
            qb_extra={"project_id": self.project.id, "project_ref": "108", "project_raw": "Unit 108"},
        )
        save_project_gl_cache(
            self.project,
            [
                {
                    "id": "gl-payment-1",
                    "date": "2025-12-01",
                    "type": "Payment",
                    "number": "",
                    "name": "Cash customer EGP:Unit 108",
                    "memo": "Booking Unit 108",
                    "amount": "1800.00",
                    "currency_code": "EGP",
                    "status": "Posted",
                    "source": "gl",
                    "source_id": None,
                }
            ],
        )
        result = list_project_transactions(self.project.id)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["source"], "gl")
        self.assertEqual(result["results"][0]["type"], "Payment")

    def test_list_excludes_register_tag_without_gl_cache(self) -> None:
        from core.models import BankRegisterEntry

        BankRegisterEntry.objects.create(
            bank_account=self.bank,
            transaction_type=self.payment_type,
            entry_date=date(2025, 12, 5),
            side="debit",
            amount=Decimal("900.00"),
            memo="Legacy tag",
            qb_extra={"project_ref": "", "project_raw": "Unit 108"},
        )
        result = list_project_transactions(self.project.id)
        self.assertEqual(result["count"], 0)

    def test_register_enrichment_shows_customer_project_name(self) -> None:
        from core.models import BankRegisterEntry, BankTransactionType, Expense

        expense_acct = BankAccount.objects.create(
            code="61998",
            name="Rent",
            account_type="expenses",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        expense_type, _ = BankTransactionType.objects.get_or_create(
            name="Expense",
            defaults={"kind": "expense", "is_active": True},
        )
        expense = Expense.objects.create(
            ref_no=95001,
            payment_account=self.bank,
            payment_date=date(2025, 12, 2),
            currency=self.currency,
            total=Decimal("22000"),
            subtotal=Decimal("22000"),
        )
        ExpenseLine.objects.create(
            expense=expense,
            chart_account=expense_acct,
            amount=Decimal("22000"),
            project=self.project,
            customer=self.customer,
        )
        register = BankRegisterEntry.objects.create(
            bank_account=self.bank,
            transaction_type=expense_type,
            entry_date=date(2025, 12, 2),
            side="credit",
            amount=Decimal("22000.00"),
            memo="Rent Unit 108",
            source_type=BankRegisterEntry.SOURCE_EXPENSE,
            source_id=expense.id,
        )
        from core.register_metadata import build_register_enrichment_map

        enrichment = build_register_enrichment_map([register])
        self.assertEqual(enrichment[register.id]["project_label"], "Unit 108")

    def test_backfill_tags_register_from_gl_row(self) -> None:
        from core.models import BankRegisterEntry
        from core.project_backfill_services import _find_register_for_gl_row, _tag_register_project

        register = BankRegisterEntry.objects.create(
            bank_account=self.bank,
            transaction_type=self.payment_type,
            entry_date=date(2025, 12, 3),
            side="debit",
            amount=Decimal("1350.00"),
            memo="حجز Unit 108",
            entry_name="Cash customer EGP:Unit 108",
        )
        route_row = {
            "bank_account_id": self.bank.id,
            "entry_date": "2025-12-03",
            "amount": "1350.00",
            "side": "debit",
            "memo": "حجز Unit 108",
        }
        matched = _find_register_for_gl_row(route_row)
        self.assertEqual(matched.id, register.id)
        self.assertTrue(_tag_register_project(register, self.project, dry_run=False))
        register.refresh_from_db()
        self.assertEqual(register.qb_extra.get("project_id"), self.project.id)
        self.assertEqual(register.qb_extra.get("project_ref"), "108")
        self.assertEqual(register.qb_extra.get("project_raw"), "Unit 108")

    def test_register_match_with_flipped_side(self) -> None:
        from core.models import BankRegisterEntry
        from core.project_backfill_services import _find_register_for_gl_row

        register = BankRegisterEntry.objects.create(
            bank_account=self.bank,
            transaction_type=self.payment_type,
            entry_date=date(2025, 12, 4),
            side="credit",
            amount=Decimal("500.00"),
            memo="Unit 108 payment",
        )
        route_row = {
            "bank_account_id": self.bank.id,
            "entry_date": "2025-12-04",
            "amount": "500.00",
            "side": "debit",
            "memo": "Unit 108 payment",
        }
        matched = _find_register_for_gl_row(route_row)
        self.assertEqual(matched.id, register.id)


class ProjectGlIndexMergeTests(TestCase):
    def setUp(self) -> None:
        _isolated_gl_cache(self)
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.customer = Customer.objects.create(name="Owner", currency=self.currency)
        self.project = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 108",
            external_ref="108",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )

    def test_list_merges_gl_index_without_duplicating_register(self) -> None:
        from core.models import BankRegisterEntry, BankTransactionType

        bank = BankAccount.objects.create(
            code="991108",
            name="Unit Bank",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        payment_type, _ = BankTransactionType.objects.get_or_create(
            name="Payment",
            defaults={"kind": "payment", "is_active": True},
        )
        BankRegisterEntry.objects.create(
            bank_account=bank,
            transaction_type=payment_type,
            entry_date=date(2025, 6, 1),
            side="debit",
            amount=Decimal("1000.00"),
            ref_number="1001",
            memo="Unit 108 booking",
            qb_extra={"project_id": self.project.id, "project_ref": "108", "project_raw": "Unit 108"},
        )
        from core.project_gl_index_services import save_project_gl_cache

        save_project_gl_cache(
            self.project,
            [
                {
                    "id": "gl-108-dup",
                    "date": "2025-06-01",
                    "type": "Payment",
                    "number": "1001",
                    "name": "Cash customer",
                    "memo": "Unit 108 booking",
                    "amount": "1000.00",
                    "currency_code": "EGP",
                    "status": "Posted",
                    "source": "gl",
                    "source_id": None,
                },
                {
                    "id": "gl-108-invoice",
                    "date": "2025-06-02",
                    "type": "Invoice",
                    "number": "2001",
                    "name": "Unit 108 guest",
                    "memo": "June stay",
                    "amount": "1700.00",
                    "currency_code": "EGP",
                    "status": "Posted",
                    "source": "gl",
                    "source_id": None,
                },
            ],
        )
        result = list_project_transactions(self.project.id)
        self.assertEqual(result["count"], 2)
        sources = {row["source"] for row in result["results"]}
        self.assertIn("gl", sources)

    def test_list_includes_live_invoice_when_gl_cache_exists(self) -> None:
        """New app invoices must appear even when a GL JSON cache is present."""
        from core.project_gl_index_services import save_project_gl_cache

        save_project_gl_cache(
            self.project,
            [
                {
                    "id": "gl-108-hist",
                    "date": "2025-01-01",
                    "type": "Invoice",
                    "number": "OLD-1",
                    "name": "Unit 108",
                    "memo": "Historical GL",
                    "amount": "500.00",
                    "currency_code": "EGP",
                    "status": "Posted",
                    "source": "gl",
                    "source_id": None,
                },
            ],
        )
        invoice = Invoice.objects.create(
            invoice_no="INV-8953",
            customer_unit_label="Unit 108",
            invoice_date=date(2026, 6, 1),
            currency=self.currency,
            total=Decimal("1200.00"),
            subtotal=Decimal("1200.00"),
            balance_due=Decimal("1200.00"),
            status=Invoice.STATUS_OPEN,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            description="Rental",
            qty=Decimal("1"),
            rate=Decimal("1200.00"),
            amount=Decimal("1200.00"),
        )
        result = list_project_transactions(self.project.id)
        invoice_rows = [row for row in result["results"] if row.get("source") == "invoice"]
        self.assertEqual(len(invoice_rows), 1)
        self.assertEqual(invoice_rows[0]["number"], "INV-8953")
        self.assertEqual(result["count"], 2)

    def test_unit108_scale_gl_index_dedupes_ledger_legs(self) -> None:
        """Simulate double GL legs (bank + AR) collapsing to one economic event."""
        from core.project_gl_index_services import gl_economic_event_key, save_project_gl_cache

        gl_rows = []
        for day in range(1, 226):
            event_date = date(2025, 1, 1) + timedelta(days=day)
            iso = event_date.isoformat()
            for leg in ("bank", "ar"):
                gl_rows.append(
                    {
                        "id": f"gl-{day}-{leg}",
                        "date": iso,
                        "type": "Invoice",
                        "number": str(5000 + day),
                        "name": "Unit 108",
                        "memo": f"Stay {day}",
                        "amount": "1700.00",
                        "currency_code": "EGP",
                        "status": "Posted",
                        "source": "gl",
                        "source_id": None,
                    }
                )
        seen: set[tuple[str, str, str]] = set()
        deduped = []
        for row in gl_rows:
            key = gl_economic_event_key(row)
            if key in seen:
                continue
            seen.add(key)
            deduped.append(row)
        self.assertEqual(len(deduped), 225)
        save_project_gl_cache(self.project, deduped)
        result = list_project_transactions(self.project.id, limit=500)
        self.assertEqual(result["count"], 225)
