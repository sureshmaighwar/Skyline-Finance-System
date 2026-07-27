"""Tests for bank register services."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, TestCase

from core.bank_constants import SIDE_CREDIT, SIDE_DEBIT, TRANSACTION_KIND_EXPENSE, TRANSACTION_KIND_PAYMENT
from core.models import BankAccount

from core.bank_services import (
    REGISTER_DEFAULT_ORDERING,
    _apply_running_balance,
    _build_receptionist_memo,
    _compute_balance_map_chronological,
    _register_entry_actions,
    _register_entry_search_q,
    _register_category_fields,
    _resolve_register_ordering,
    _sort_light_items,
    create_register_entry,
    default_side_for_kind,
    delete_register_entry,
    serialize_bank_account_list,
    serialize_register_entry,
)


class RegisterSearchFilterTests(TestCase):
    databases = {"default"}

    def test_register_entry_search_q_includes_entry_name(self) -> None:
        q = _register_entry_search_q("Cash customer EGP Unit")
        self.assertIn("entry_name__icontains", str(q))

    def test_register_entry_search_q_includes_unit_label(self) -> None:
        q = _register_entry_search_q("unit")
        self.assertIn("unit_label__icontains", str(q))

    def test_register_row_matches_search_checks_all_fields(self) -> None:
        from core.bank_services import _register_row_matches_search

        row = {"memo": "payment", "unit_label": "Unit8", "name": ""}
        self.assertTrue(_register_row_matches_search(row, "unit"))
        self.assertFalse(_register_row_matches_search(row, "missing"))

    def test_build_register_search_respects_date_filter(self) -> None:
        from datetime import date
        from decimal import Decimal

        from core.bank_constants import SIDE_DEBIT
        from core.bank_services import build_account_register
        from core.models import BankAccount, BankRegisterEntry, BankTransactionType, Currency

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        account = BankAccount.objects.create(
            code=f"SRCH{date.today().strftime('%Y%m%d%H%M%S')}",
            name="Search Test Bank",
            account_type="bank",
            currency=currency,
            starting_balance=Decimal("0"),
        )
        tx_type, _ = BankTransactionType.objects.get_or_create(name="Payment")
        old_date = date(2019, 1, 15)
        BankRegisterEntry.objects.create(
            bank_account=account,
            entry_date=old_date,
            transaction_type=tx_type,
            entry_name="Old Unit 108 payment",
            memo="Unit 108 legacy",
            side=SIDE_DEBIT,
            amount=Decimal("50.00"),
            source_type=BankRegisterEntry.SOURCE_MANUAL,
        )
        out_of_range = build_account_register(
            account,
            filters={"search": "Unit 108", "date_from": "2025-01-01", "date_to": "2025-12-31"},
            page=1,
            limit=50,
        )
        self.assertEqual(out_of_range["count"], 0)

        in_range = build_account_register(
            account,
            filters={"search": "Unit 108", "date_from": "2019-01-01", "date_to": "2019-12-31"},
            page=1,
            limit=50,
        )
        self.assertEqual(in_range["count"], 1)

    def test_build_register_search_finds_invoice_payment_by_invoice_no(self) -> None:
        from core.bank_constants import SIDE_DEBIT
        from core.bank_services import build_account_register
        from core.models import (
            BankRegisterEntry,
            BankTransactionType,
            Currency,
            Invoice,
            InvoiceLine,
            InvoicePayment,
            InvoicePaymentLine,
        )

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        account = BankAccount.objects.create(
            code=f"INV{date.today().strftime('%H%M%S%f')}",
            name="Invoice Payment Search Test",
            account_type="cash_and_equivalents",
            currency=currency,
            starting_balance=Decimal("0"),
            receptionist_register=False,
        )
        tx_type, _ = BankTransactionType.objects.get_or_create(name="Payment")
        invoice = Invoice.objects.create(
            invoice_no="INV-SEARCH-99",
            customer_unit_label="Unit 9",
            invoice_date=date(2018, 3, 1),
            currency=currency,
            total=Decimal("100.00"),
            subtotal=Decimal("100.00"),
            balance_due=Decimal("0.00"),
            status=Invoice.STATUS_PAID,
        )
        InvoiceLine.objects.create(
            invoice=invoice,
            description="Rental",
            qty=Decimal("1"),
            rate=Decimal("100.00"),
            amount=Decimal("100.00"),
        )
        payment = InvoicePayment.objects.create(
            customer_unit_label="Unit 9",
            payment_date=date(2018, 3, 2),
            deposit_account=account,
            currency=currency,
            reference_no="RCPT-SEARCH",
            amount_received=Decimal("100.00"),
            amount_applied=Decimal("100.00"),
        )
        InvoicePaymentLine.objects.create(
            invoice_payment=payment,
            invoice=invoice,
            payment_amount=Decimal("100.00"),
        )
        BankRegisterEntry.objects.create(
            bank_account=account,
            entry_date=date(2018, 3, 2),
            transaction_type=tx_type,
            side=SIDE_DEBIT,
            amount=Decimal("100.00"),
            source_type=BankRegisterEntry.SOURCE_INVOICE_PAYMENT,
            source_id=payment.id,
            entry_name="Receive Payment",
        )

        filtered = build_account_register(
            account,
            filters={"search": "INV-SEARCH-99", "date_from": "2018-01-01", "date_to": "2018-12-31"},
            page=1,
            limit=50,
        )
        self.assertGreaterEqual(filtered["count"], 1)
        self.assertEqual(filtered["results"][0].get("invoice_no"), "INV-SEARCH-99")


class DefaultSideForKindTests(SimpleTestCase):
    def test_expense_is_credit(self):
        self.assertEqual(default_side_for_kind(TRANSACTION_KIND_EXPENSE), SIDE_CREDIT)

    def test_payment_is_debit(self):
        self.assertEqual(default_side_for_kind(TRANSACTION_KIND_PAYMENT), SIDE_DEBIT)


class RunningBalanceTests(SimpleTestCase):
    def test_debit_increases_balance(self):
        rows = [{"debit": "100.00", "credit": ""}, {"debit": "", "credit": "25.00"}]
        ending = _apply_running_balance(rows, Decimal("1000"))
        self.assertEqual(rows[0]["balance"], "1100.00")
        self.assertEqual(rows[1]["balance"], "1075.00")
        self.assertEqual(ending, Decimal("1075.00"))

    def test_arabic_memo_preserved_in_row(self):
        memo = "دفع نقدي للوحدة 8"
        rows = [{"debit": "50.00", "credit": "", "memo": memo}]
        _apply_running_balance(rows, Decimal("0"))
        self.assertEqual(rows[0]["memo"], memo)


class ComputeAccountBalanceAuditTests(SimpleTestCase):
    @patch("core.bank_services._receptionist_debit_total")
    @patch("core.bank_services._bulk_manual_balance_deltas")
    def test_compute_account_balance_uses_all_register_entries(self, mock_manual, mock_receptionist) -> None:
        from core.bank_services import compute_account_balance

        account = SimpleNamespace(id=7, starting_balance=Decimal("100.00"), receptionist_register=False)
        mock_manual.return_value = {7: Decimal("25.00")}
        mock_receptionist.return_value = Decimal("0")
        self.assertEqual(compute_account_balance(account), Decimal("125.00"))

        account.receptionist_register = True
        mock_receptionist.return_value = Decimal("10.00")
        self.assertEqual(compute_account_balance(account), Decimal("135.00"))


class RegisterBalanceMapTests(SimpleTestCase):
    def _items(self) -> list[dict]:
        return [
            {
                "kind": "manual",
                "entry_id": 1,
                "entry_date": "2026-06-01",
                "recorded_at": "2026-06-01T10:00:00",
                "debit": "100.00",
                "credit": "",
            },
            {
                "kind": "manual",
                "entry_id": 2,
                "entry_date": "2026-06-02",
                "recorded_at": "2026-06-02T10:00:00",
                "debit": "50.00",
                "credit": "",
            },
            {
                "kind": "manual",
                "entry_id": 3,
                "entry_date": "2026-06-03",
                "recorded_at": "2026-06-03T10:00:00",
                "debit": "",
                "credit": "25.00",
            },
        ]

    def test_balance_map_newest_row_gets_ending_balance(self) -> None:
        items = self._items()
        balance_map, ending = _compute_balance_map_chronological(items, Decimal("1000"))
        self.assertEqual(ending, Decimal("1125.00"))
        self.assertEqual(balance_map[("manual", 3)], "1125.00")
        newest_first = _sort_light_items(items, "-entry_date")
        self.assertEqual(newest_first[0]["entry_id"], 3)
        self.assertEqual(balance_map[("manual", newest_first[0]["entry_id"])], str(ending))

    def test_balance_map_page_two_not_reset_to_opening(self) -> None:
        items = self._items()
        balance_map, _ = _compute_balance_map_chronological(items, Decimal("1000"))
        display = _sort_light_items(items, "-entry_date")
        page_two = display[2:3]
        self.assertEqual(len(page_two), 1)
        self.assertEqual(page_two[0]["entry_id"], 1)
        self.assertEqual(balance_map[("manual", 1)], "1100.00")

    def test_merged_register_respects_desc_entry_date(self) -> None:
        items = self._items()
        sorted_items = _sort_light_items(items, "-entry_date")
        self.assertEqual([i["entry_id"] for i in sorted_items], [3, 2, 1])

    def test_resolve_register_ordering_defaults_newest_first(self) -> None:
        self.assertEqual(_resolve_register_ordering({}), REGISTER_DEFAULT_ORDERING)
        self.assertEqual(_resolve_register_ordering({"ordering": "code"}), REGISTER_DEFAULT_ORDERING)


class ReceptionistMemoTests(SimpleTestCase):
    def test_build_receptionist_memo_arabic(self):
        memo = _build_receptionist_memo(
            night_date=date(2026, 5, 20),
            room_name="Unit 8",
            amount_egp=Decimal("500.00"),
            remaining_nights=2,
            remaining_amount=Decimal("1000.00"),
        )
        self.assertIn("محجوز من", memo)
        self.assertIn("20/05/2026", memo)
        self.assertIn("21/05/2026", memo)
        self.assertIn("Unit 8", memo)


class RegisterCategoryFieldsTests(SimpleTestCase):
    def test_chart_account_id_clears_expense_category_fk(self) -> None:
        fields = _register_category_fields({"chart_account_id": 5, "category_id": 5})
        self.assertEqual(fields["chart_account_id"], 5)
        self.assertIsNone(fields["category_id"])


class CreateRegisterEntryExpenseTests(SimpleTestCase):
    @patch("core.register_manual_services.route_register_manual_entry")
    def test_delegates_to_register_manual_router(self, mock_route) -> None:
        mock_route.return_value = {"id": 10, "side": "credit", "source": "expense"}
        account = SimpleNamespace(id=5, currency_id=1)

        result = create_register_entry(
            account,
            {
                "transaction_type_id": 1,
                "entry_date": date(2026, 6, 15),
                "amount": "14",
                "side": SIDE_CREDIT,
                "chart_account_id": 12,
                "entry_currency_id": 3,
                "exchange_rate": "14.1175",
                "memo": "test",
            },
            SimpleNamespace(id=1),
        )

        mock_route.assert_called_once()
        self.assertEqual(result["source"], "expense")


class RegisterEntryActionsTests(SimpleTestCase):
    def test_expense_sourced_row_exposes_edit_delete_and_path(self) -> None:
        row = SimpleNamespace(
            source_type="expense",
            source_id=107,
        )
        actions = _register_entry_actions(row)
        self.assertTrue(actions["can_edit"])
        self.assertTrue(actions["can_delete"])
        self.assertEqual(actions["source_id"], 107)
        self.assertEqual(actions["source_edit_path"], "/dashboard/accounting-team/expenses/107")

    def test_manual_row_inline_edit_only(self) -> None:
        row = SimpleNamespace(source_type="manual", source_id=None)
        actions = _register_entry_actions(row)
        self.assertTrue(actions["can_edit"])
        self.assertTrue(actions["can_delete"])
        self.assertIsNone(actions["source_edit_path"])

    @patch("core.bank_services._register_entry_actions")
    def test_serialize_includes_action_fields(self, mock_actions) -> None:
        mock_actions.return_value = {
            "source_id": 5,
            "can_edit": True,
            "can_delete": True,
            "source_edit_path": "/dashboard/accounting-team/expenses/5",
        }
        row = SimpleNamespace(
            id=1,
            amount=Decimal("50.00"),
            side=SIDE_CREDIT,
            unit_label="",
            unit_room_id=None,
            unit_room=None,
            entry_name="Expense #5",
            chart_account_id=3,
            chart_account=SimpleNamespace(code="11105", name="Cash SAR"),
            category_id=None,
            category=None,
            source_type="expense",
            entry_date=date(2026, 6, 15),
            created_at=None,
            transaction_type=SimpleNamespace(name="Expense"),
            transaction_type_id=2,
            memo="test",
            product_service_id=None,
            product_service=None,
            affects_balance=True,
        )
        data = serialize_register_entry(row)
        self.assertEqual(data["source"], "expense")
        self.assertTrue(data["can_edit"])
        self.assertEqual(data["source_edit_path"], "/dashboard/accounting-team/expenses/5")

    @patch("core.expense_services.delete_expense")
    @patch("core.bank_services.BankRegisterEntry.objects")
    def test_delete_expense_sourced_register_entry(self, mock_register, mock_delete_expense) -> None:
        account = SimpleNamespace(id=5)
        user = SimpleNamespace(id=1)
        entry = SimpleNamespace(source_type="expense", source_id=99)
        mock_register.get.return_value = entry

        delete_register_entry(account, 10, user)

        mock_delete_expense.assert_called_once_with(99, user)

    @patch("core.bank_services.BankRegisterEntry.objects")
    def test_delete_manual_register_entry(self, mock_register) -> None:
        account = SimpleNamespace(id=5)
        entry = MagicMock(source_type="manual", source_id=None)
        mock_register.get.return_value = entry

        delete_register_entry(account, 10, SimpleNamespace(id=1))

        entry.delete.assert_called_once()


class SerializeBankAccountListBalanceTests(SimpleTestCase):
    def test_quickbooks_balance_matches_transaction_cumulative(self) -> None:
        row = SimpleNamespace(
            id=1,
            code="11101",
            name="NBE EGP",
            description="",
            account_type="cash_and_equivalents",
            detail_type="checking",
            parent_id=None,
            parent=None,
            is_subaccount=False,
            currency_id=1,
            currency=SimpleNamespace(code="EGP"),
            starting_balance=Decimal("0"),
            reference_balance=Decimal("102497.44"),
            balance_as_of_date=None,
            receptionist_register=False,
            is_active=True,
            updated_at=None,
            updated_by=None,
        )
        payload = serialize_bank_account_list(row, manual_delta=Decimal("-840409.00"))
        self.assertEqual(payload["quickbooks_balance"], "102497.44")
        self.assertEqual(payload["bank_balance"], "-840409.00")
        self.assertEqual(payload["starting_balance"], "0.00")
        self.assertEqual(payload["reference_balance"], "102497.44")


class ReconcileCoaBankBalanceTests(TestCase):
    def setUp(self) -> None:
        from core.models import BankRegisterEntry, BankTransactionType, Currency

        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.account = BankAccount.objects.create(
            code="11999",
            name="Reconcile Test Cash",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("1000.00"),
        )
        self.tx_type, _ = BankTransactionType.objects.get_or_create(
            name="Expense",
            defaults={"kind": "expense", "is_active": True},
        )
        BankRegisterEntry.objects.create(
            bank_account=self.account,
            transaction_type=self.tx_type,
            entry_date=date(2025, 6, 1),
            side=SIDE_DEBIT,
            amount=Decimal("250.00"),
            memo="Historical",
            affects_balance=True,
        )

    def test_freeze_makes_bank_balance_match_quickbooks(self) -> None:
        from core.coa_reconcile_services import reconcile_coa_bank_balances

        before = serialize_bank_account_list(self.account, manual_delta=Decimal("250.00"))
        self.assertEqual(before["quickbooks_balance"], "1000.00")
        self.assertEqual(before["bank_balance"], "1250.00")

        reconcile_coa_bank_balances(dry_run=False)

        after = serialize_bank_account_list(self.account, manual_delta=Decimal("0"))
        self.assertEqual(after["quickbooks_balance"], "1000.00")
        self.assertEqual(after["bank_balance"], "1000.00")

    def test_new_live_entry_moves_bank_balance_only(self) -> None:
        from core.coa_reconcile_services import reconcile_coa_bank_balances
        from core.models import BankRegisterEntry

        reconcile_coa_bank_balances(dry_run=False)
        BankRegisterEntry.objects.create(
            bank_account=self.account,
            transaction_type=self.tx_type,
            entry_date=date(2026, 6, 19),
            side=SIDE_DEBIT,
            amount=Decimal("50.00"),
            memo="New live entry",
            affects_balance=True,
        )
        payload = serialize_bank_account_list(self.account, manual_delta=Decimal("50.00"))
        self.assertEqual(payload["quickbooks_balance"], "1000.00")
        self.assertEqual(payload["bank_balance"], "1050.00")


class RegisterExportTests(TestCase):
    def setUp(self) -> None:
        from core.models import BankRegisterEntry, BankTransactionType, Currency

        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.account = BankAccount.objects.create(
            code="99901",
            name="Export Test Cash",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        self.tx_type, _ = BankTransactionType.objects.get_or_create(
            name="Expense",
            defaults={"kind": "expense", "is_active": True},
        )
        self.arabic_memo = "تمويل من الوحدات"
        BankRegisterEntry.objects.create(
            bank_account=self.account,
            transaction_type=self.tx_type,
            entry_date=date(2026, 6, 1),
            side=SIDE_CREDIT,
            amount=Decimal("100.00"),
            memo=self.arabic_memo,
            affects_balance=True,
        )

    def test_export_register_csv_has_utf8_bom_and_arabic(self) -> None:
        from core.bank_services import export_register_csv

        csv_text = export_register_csv(self.account, {})
        self.assertTrue(csv_text.startswith("\ufeff"))
        self.assertIn(self.arabic_memo, csv_text)

    def test_export_all_returns_full_register_without_pagination(self) -> None:
        from datetime import date
        from decimal import Decimal

        from core.bank_constants import SIDE_DEBIT
        from core.bank_services import build_account_register
        from core.models import BankAccount, BankRegisterEntry, BankTransactionType, Currency

        currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        account = BankAccount.objects.create(
            code="EXPALL01",
            name="Export All Test",
            account_type="bank",
            currency=currency,
            starting_balance=Decimal("0"),
        )
        tx_type, _ = BankTransactionType.objects.get_or_create(name="Payment")
        for day in (1, 2, 3):
            BankRegisterEntry.objects.create(
                bank_account=account,
                entry_date=date(2026, 6, day),
                transaction_type=tx_type,
                side=SIDE_DEBIT,
                amount=Decimal("10.00"),
                source_type=BankRegisterEntry.SOURCE_MANUAL,
            )
        paged = build_account_register(account, filters={}, page=1, limit=1, paginate=True)
        full = build_account_register(account, filters={}, page=1, limit=500_000, paginate=False)
        self.assertEqual(paged["count"], 3)
        self.assertEqual(len(paged["results"]), 1)
        self.assertEqual(full["count"], 3)
        self.assertEqual(len(full["results"]), 3)

    def test_export_register_xlsx_and_pdf(self) -> None:
        from core.bank_services import export_register_pdf, export_register_xlsx

        xlsx_bytes = export_register_xlsx(self.account, {})
        pdf_bytes = export_register_pdf(self.account, {})
        self.assertTrue(xlsx_bytes[:2] == b"PK")
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertGreater(len(pdf_bytes), 500)

    def test_register_export_extension_urls(self) -> None:
        from unittest.mock import Mock

        from rest_framework.test import APIRequestFactory, force_authenticate

        from core.bank_views import (
            BankAccountRegisterExportCsvView,
            BankAccountRegisterExportPdfView,
            BankAccountRegisterExportXlsxView,
        )

        factory = APIRequestFactory()
        user = Mock(is_authenticated=True, effective_role="accounting_team")

        for view_cls, content_type in (
            (BankAccountRegisterExportCsvView, "text/csv"),
            (BankAccountRegisterExportXlsxView, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            (BankAccountRegisterExportPdfView, "application/pdf"),
        ):
            request = factory.get(f"/api/bank-accounts/{self.account.id}/register/export")
            force_authenticate(request, user=user)
            response = view_cls.as_view()(request, account_id=self.account.id)
            self.assertEqual(response.status_code, 200, view_cls.__name__)
            self.assertIn(content_type, response["Content-Type"])


class ReceptionistRegisterSerializationTests(TestCase):
    def setUp(self) -> None:
        from core.models import Currency

        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )

    def test_11107_forces_receptionist_register_when_db_flag_off(self) -> None:
        from core.bank_services import serialize_bank_account_list

        account = BankAccount.objects.create(
            code="11107",
            name="Units Rental Revenue",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
            receptionist_register=False,
        )
        payload = serialize_bank_account_list(account)
        self.assertTrue(payload["receptionist_register"])


class BankRegisterEntrySerializerTests(SimpleTestCase):
    def test_unit_label_null_coerced_to_empty(self) -> None:
        from core.bank_serializers import BankRegisterEntryWriteSerializer

        ser = BankRegisterEntryWriteSerializer(
            data={
                "entry_date": "2026-06-01",
                "transaction_type_id": 1,
                "unit_label": None,
                "side": "debit",
                "amount": "10.00",
            }
        )
        self.assertTrue(ser.is_valid(), ser.errors)
        self.assertEqual(ser.validated_data["unit_label"], "")


class RegisterFxTests(TestCase):
    databases = {"default"}

    def setUp(self) -> None:
        from core.models import BankTransactionType, Currency

        self.egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": Decimal("1"), "is_fixed": True},
        )
        self.usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": Decimal("48"), "is_fixed": False},
        )
        self.account = BankAccount.objects.create(
            code=f"FXREG{date.today().strftime('%H%M%S%f')}",
            name="FX Register Test",
            account_type="income",
            currency=self.egp,
            starting_balance=Decimal("0"),
        )
        self.tx_type, _ = BankTransactionType.objects.get_or_create(
            name="Other FX Test",
            defaults={"kind": "other", "is_active": True},
        )

    def test_usd_manual_entry_converts_to_egp_account_amount(self) -> None:
        from core.models import BankRegisterEntry

        result = create_register_entry(
            self.account,
            {
                "entry_date": date(2026, 6, 20),
                "transaction_type_id": self.tx_type.id,
                "side": SIDE_DEBIT,
                "amount": "100",
                "entry_currency_id": self.usd.id,
                "exchange_rate": "50",
                "chart_account_id": self.account.id,
            },
            user=None,
        )
        self.assertEqual(result["amount"], "5000.00")
        self.assertEqual(result["foreign_amount"], "100.00")
        self.assertEqual(result["entry_currency_code"], "USD")
        self.assertEqual(result["exchange_rate"], "50.00")
        self.assertEqual(result["rate"], "1 USD = 50.00 EGP")

        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.amount, Decimal("5000.00"))
        self.assertEqual(row.foreign_amount, Decimal("100.00"))
        self.assertEqual(row.entry_currency_id, self.usd.id)

    def test_per_entry_rate_does_not_update_global_currency(self) -> None:
        self.usd.conversion_rate_to_egp = Decimal("48.000000")
        self.usd.save(update_fields=["conversion_rate_to_egp"])

        create_register_entry(
            self.account,
            {
                "entry_date": date(2026, 6, 21),
                "transaction_type_id": self.tx_type.id,
                "side": SIDE_DEBIT,
                "amount": "10",
                "entry_currency_id": self.usd.id,
                "exchange_rate": "55",
                "chart_account_id": self.account.id,
            },
            user=None,
        )

        self.usd.refresh_from_db()
        self.assertEqual(self.usd.conversion_rate_to_egp, Decimal("48.000000"))

    def test_aed_manual_credit_converts_to_egp_account_amount(self) -> None:
        from core.models import BankRegisterEntry, BankTransactionType, Currency

        aed, _ = Currency.objects.get_or_create(
            code="AED",
            defaults={"name": "UAE Dirham", "conversion_rate_to_egp": Decimal("14"), "is_fixed": False},
        )
        expense_type, _ = BankTransactionType.objects.get_or_create(
            name="Expense",
            defaults={"kind": TRANSACTION_KIND_EXPENSE, "is_active": True},
        )
        expense_type.kind = TRANSACTION_KIND_EXPENSE
        expense_type.is_active = True
        expense_type.save(update_fields=["kind", "is_active"])
        expense_cat = BankAccount.objects.create(
            code=f"FXCAT{date.today().strftime('%H%M%S%f')}",
            name="FX Expense Cat",
            account_type="expense",
            currency=self.egp,
            starting_balance=Decimal("0"),
        )
        cash_account = BankAccount.objects.create(
            code=f"FXCASH{date.today().strftime('%H%M%S%f')}",
            name="FX Cash",
            account_type="cash_and_equivalents",
            currency=self.egp,
            starting_balance=Decimal("0"),
        )
        result = create_register_entry(
            cash_account,
            {
                "entry_date": date(2026, 6, 22),
                "transaction_type_id": expense_type.id,
                "side": SIDE_CREDIT,
                "amount": "14",
                "entry_currency_id": aed.id,
                "exchange_rate": "14.1175",
                "chart_account_id": expense_cat.id,
            },
            user=None,
        )
        self.assertEqual(result["side"], "credit")
        self.assertEqual(result["amount"], "197.68")
        self.assertEqual(result["foreign_amount"], "14.00")
        self.assertEqual(result["entry_currency_code"], "AED")
        self.assertEqual(result["rate"], "1 AED = 14.12 EGP")

        row = BankRegisterEntry.objects.get(pk=result["id"])
        self.assertEqual(row.side, SIDE_CREDIT)
        self.assertEqual(row.source_type, BankRegisterEntry.SOURCE_EXPENSE)
        self.assertEqual(row.amount, Decimal("197.68"))


class ForeignAccountCumulativeBalanceTests(TestCase):
    databases = {"default"}

    def setUp(self) -> None:
        from core.models import BankTransactionType, Currency

        self.egp, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": Decimal("1"), "is_fixed": True},
        )
        self.usd, _ = Currency.objects.get_or_create(
            code="USD",
            defaults={"name": "US Dollar", "conversion_rate_to_egp": Decimal("52"), "is_fixed": False},
        )
        stamp = date.today().strftime("%H%M%S%f")
        self.egp_account = BankAccount.objects.create(
            code=f"EGP{stamp}",
            name="EGP Cash",
            account_type="cash_and_equivalents",
            currency=self.egp,
            starting_balance=Decimal("100000"),
        )
        self.usd_account = BankAccount.objects.create(
            code=f"USD{stamp}",
            name="USD Cash",
            account_type="cash_and_equivalents",
            currency=self.usd,
            starting_balance=Decimal("0"),
            reference_balance=Decimal("0.11"),
        )
        self.tx_type, _ = BankTransactionType.objects.get_or_create(
            name="Transfer Cum Test",
            defaults={"kind": "transfer", "is_active": True},
        )

    def _register_balance(self, account: BankAccount) -> Decimal:
        from core.bank_services import build_account_register

        payload = build_account_register(account, filters={}, page=1, limit=500_000, paginate=False)
        ending = payload.get("ending_balance")
        if ending is not None:
            return Decimal(str(ending))
        rows = payload.get("results") or []
        if not rows:
            return Decimal(str(account.starting_balance or "0"))
        return Decimal(str(rows[0].get("balance") or "0"))

    def test_egp_equivalent_amount_uses_native_foreign_balance(self) -> None:
        from core.bank_services import compute_account_balance
        from core.models import BankRegisterEntry, BankTransactionType, ImportRun

        tx_type, _ = BankTransactionType.objects.get_or_create(name="GL EGP Amount Test", defaults={"kind": "other"})
        run = ImportRun.objects.create(
            source_file_hash=f"fxtest{self.usd_account.code}",
            source_file_name="test.xlsx",
        )
        BankRegisterEntry.objects.create(
            bank_account=self.usd_account,
            entry_date=date(2025, 1, 1),
            transaction_type=tx_type,
            side=SIDE_CREDIT,
            amount=Decimal("32240.00"),
            foreign_amount=Decimal("620.00"),
            import_run_id=run.id,
            affects_balance=True,
            source_type=BankRegisterEntry.SOURCE_MANUAL,
        )
        self.assertEqual(compute_account_balance(self.usd_account), Decimal("-620.00"))

    def test_native_amount_cumulative_balance(self) -> None:
        from core.bank_services import compute_account_balance
        from core.models import BankRegisterEntry, BankTransactionType, ImportRun

        tx_type, _ = BankTransactionType.objects.get_or_create(name="GL Native Amount Test", defaults={"kind": "other"})
        run = ImportRun.objects.create(
            source_file_hash=f"fxnative{self.usd_account.code}",
            source_file_name="test.xlsx",
        )
        BankRegisterEntry.objects.create(
            bank_account=self.usd_account,
            entry_date=date(2025, 1, 1),
            transaction_type=tx_type,
            side=SIDE_DEBIT,
            amount=Decimal("0.11"),
            foreign_amount=Decimal("0.11"),
            import_run_id=run.id,
            affects_balance=True,
            source_type=BankRegisterEntry.SOURCE_MANUAL,
        )
        self.assertEqual(compute_account_balance(self.usd_account), Decimal("0.11"))

    def test_duplicate_expense_flagged_no_double_count(self) -> None:
        from core.bank_services import compute_account_balance
        from core.models import BankRegisterEntry, BankTransactionType, Expense, ImportRun

        tx_type, _ = BankTransactionType.objects.get_or_create(name="GL Dup Expense Test", defaults={"kind": "other"})
        run = ImportRun.objects.create(
            source_file_hash=f"gldup{self.usd_account.code}",
            source_file_name="test.xlsx",
        )
        BankRegisterEntry.objects.create(
            bank_account=self.usd_account,
            entry_date=date(2025, 9, 10),
            transaction_type=tx_type,
            side=SIDE_CREDIT,
            amount=Decimal("520.00"),
            foreign_amount=Decimal("520.00"),
            import_run_id=run.id,
            affects_balance=True,
            source_type=BankRegisterEntry.SOURCE_MANUAL,
        )
        expense = Expense.objects.create(
            ref_no=990001,
            payment_account=self.usd_account,
            payment_date=date(2025, 9, 10),
            currency=self.usd,
            total=Decimal("520.00"),
            total_egp=Decimal("26000.00"),
        )
        BankRegisterEntry.objects.create(
            bank_account=self.usd_account,
            entry_date=date(2025, 9, 10),
            transaction_type=tx_type,
            side=SIDE_CREDIT,
            amount=Decimal("520.00"),
            affects_balance=False,
            source_type=BankRegisterEntry.SOURCE_EXPENSE,
            source_id=expense.id,
        )
        self.assertEqual(compute_account_balance(self.usd_account), Decimal("-520.00"))

    def test_history_plus_live_transfers_matches_excel_scenario(self) -> None:
        from core.accounting_docs_services import create_transfer
        from core.bank_services import compute_account_balance
        from core.models import BankRegisterEntry, BankTransactionType, ImportRun

        tx_type, _ = BankTransactionType.objects.get_or_create(name="GL History Net Test", defaults={"kind": "other"})
        run = ImportRun.objects.create(
            source_file_hash=f"hist{self.usd_account.code}",
            source_file_name="test.xlsx",
        )
        BankRegisterEntry.objects.create(
            bank_account=self.usd_account,
            entry_date=date(2025, 1, 1),
            transaction_type=tx_type,
            side=SIDE_DEBIT,
            amount=Decimal("0.11"),
            foreign_amount=Decimal("0.11"),
            import_run_id=run.id,
            affects_balance=True,
            source_type=BankRegisterEntry.SOURCE_MANUAL,
        )
        create_transfer(
            {
                "from_account_id": self.egp_account.id,
                "to_account_id": self.usd_account.id,
                "amount": "585",
                "currency_id": self.usd.id,
                "exchange_rate": "52",
                "transfer_date": date(2026, 6, 20),
            },
            user=None,
        )
        create_transfer(
            {
                "from_account_id": self.usd_account.id,
                "to_account_id": self.egp_account.id,
                "amount": "100",
                "currency_id": self.usd.id,
                "exchange_rate": "52",
                "transfer_date": date(2026, 6, 21),
            },
            user=None,
        )
        self.assertEqual(compute_account_balance(self.usd_account), Decimal("485.11"))

    def test_transfer_register_row_shows_exchange_rate(self) -> None:
        from core.accounting_docs_services import create_transfer
        from core.models import BankRegisterEntry

        create_transfer(
            {
                "from_account_id": self.egp_account.id,
                "to_account_id": self.usd_account.id,
                "amount": "585",
                "currency_id": self.usd.id,
                "exchange_rate": "52",
                "transfer_date": date(2026, 6, 20),
            },
            user=None,
        )
        entry = BankRegisterEntry.objects.filter(
            bank_account=self.usd_account,
            source_type=BankRegisterEntry.SOURCE_TRANSFER,
        ).latest("id")
        payload = serialize_register_entry(entry)
        self.assertEqual(payload["rate"], "1 USD = 52.00 EGP")
        self.assertEqual(payload["exchange_rate"], "52.00")

    def test_egp_to_usd_transfer_accumulates_usd_balance(self) -> None:
        from core.accounting_docs_services import create_transfer

        create_transfer(
            {
                "from_account_id": self.egp_account.id,
                "to_account_id": self.usd_account.id,
                "amount": "585",
                "currency_id": self.usd.id,
                "exchange_rate": "52",
                "transfer_date": date(2026, 6, 20),
                "memo": "EGP to USD transfer",
            },
            user=None,
        )
        balance = self._register_balance(self.usd_account)
        self.assertEqual(balance, Decimal("585.00"))

    def test_second_usd_entry_increases_cumulative_balance(self) -> None:
        from core.accounting_docs_services import create_transfer

        create_transfer(
            {
                "from_account_id": self.egp_account.id,
                "to_account_id": self.usd_account.id,
                "amount": "585",
                "currency_id": self.usd.id,
                "exchange_rate": "52",
                "transfer_date": date(2026, 6, 20),
            },
            user=None,
        )
        create_register_entry(
            self.usd_account,
            {
                "entry_date": date(2026, 6, 21),
                "transaction_type_id": self.tx_type.id,
                "side": SIDE_DEBIT,
                "amount": "100",
                "entry_currency_id": self.usd.id,
                "chart_account_id": self.usd_account.id,
            },
            user=None,
        )
        balance = self._register_balance(self.usd_account)
        self.assertEqual(balance, Decimal("685.00"))
