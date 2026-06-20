"""Performance and correctness tests for GL project backfill / index rebuild."""

from __future__ import annotations

import shutil
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from core.import_services.account_resolve import (
    clear_bank_account_cache,
    prefetch_bank_accounts,
    resolve_bank_account,
)
from core.models import BankAccount, BankRegisterEntry, BankTransactionType, Currency, Customer, CustomerProject
from core.project_backfill_services import (
    clear_register_lookup,
    prefetch_gl_scan_state,
    prefetch_register_lookup,
)
from core.project_gl_index_services import (
    build_project_gl_index,
    rebuild_project_gl_caches_single_pass,
)
from core.tests.test_project_services import _isolated_gl_cache

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "imports"
_UNIT108_GL = """SkyLine Tours,,,,,,,,,,,
General Ledger,,,,,,,,,,,
"January 2025",,,,,,,,,,,

,Transaction date,Transaction type,Number,Name,Description,Split,Amount,Balance,Customer,Unit
11101 Cash on hand EGP,,,,,,,,,,,
,01/15/2025,Deposit,1001,Cash customer EGP,Unit 108 booking,Opening balance equity,1000.00,1000.00,Cash customer EGP,Unit 108
,01/16/2025,Deposit,1002,Cash customer EGP,Unit 108 second,Opening balance equity,500.00,1500.00,Cash customer EGP,Unit 108
,01/17/2025,Deposit,1003,Other customer,Other unit,Opening balance equity,200.00,1700.00,Other customer,Unit 99
"""


class AccountResolvePrefetchTests(TestCase):
    def setUp(self) -> None:
        clear_bank_account_cache()
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.bank = BankAccount.objects.create(
            code="991201",
            name="Prefetch Bank",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )

    def tearDown(self) -> None:
        clear_bank_account_cache()

    def test_prefetch_bounds_resolve_queries(self) -> None:
        prefetch_bank_accounts()
        labels = [
            "991201 Prefetch Bank",
            "991201",
            "Prefetch Bank",
            "totally unknown account label",
        ]
        with CaptureQueriesContext(connection) as ctx:
            for label in labels:
                resolve_bank_account(label)
        self.assertEqual(len(ctx), 0)


class RegisterPrefetchTests(TestCase):
    def setUp(self) -> None:
        clear_register_lookup()
        _isolated_gl_cache(self)
        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.bank = BankAccount.objects.create(
            code="991202",
            name="Register Bank",
            account_type="cash_and_equivalents",
            currency=self.currency,
            starting_balance=Decimal("0"),
        )
        payment_type, _ = BankTransactionType.objects.get_or_create(
            name="Payment",
            defaults={"kind": "payment", "is_active": True},
        )
        self.register = BankRegisterEntry.objects.create(
            bank_account=self.bank,
            transaction_type=payment_type,
            entry_date=date(2025, 1, 15),
            side="debit",
            amount=Decimal("1000.00"),
            memo="Unit 108 booking",
        )

    def tearDown(self) -> None:
        clear_register_lookup()
        clear_bank_account_cache()

    def test_prefetch_gl_scan_state_loads_caches(self) -> None:
        account_count, register_count = prefetch_gl_scan_state()
        self.assertGreaterEqual(account_count, 1)
        self.assertGreaterEqual(register_count, 1)

        from core.project_backfill_services import _find_register_for_gl_row

        route_row = {
            "bank_account_id": self.bank.id,
            "entry_date": "2025-01-15",
            "amount": "1000.00",
            "side": "debit",
            "memo": "Unit 108 booking",
        }
        with CaptureQueriesContext(connection) as ctx:
            matched = _find_register_for_gl_row(route_row)
        self.assertEqual(matched.id, self.register.id)
        self.assertEqual(len(ctx), 0)


class SinglePassGlIndexTests(TestCase):
    def setUp(self) -> None:
        _isolated_gl_cache(self)
        self._tmpdir = tempfile.TemporaryDirectory()
        self.gl_dir = Path(self._tmpdir.name) / "gl"
        self.gl_dir.mkdir()

        self.currency, _ = Currency.objects.get_or_create(
            code="EGP",
            defaults={"name": "Egyptian Pound", "conversion_rate_to_egp": "1", "is_fixed": True},
        )
        self.customer = Customer.objects.create(name="Owner", currency=self.currency)
        self.project_108 = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 108",
            external_ref="108",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        self.project_99 = CustomerProject.objects.create(
            customer=self.customer,
            name="Unit 99",
            external_ref="99",
            status=CustomerProject.STATUS_IN_PROGRESS,
        )
        BankAccount.objects.get_or_create(
            code="99111101",
            defaults={
                "name": "Cash on hand EGP",
                "account_type": "cash_and_equivalents",
                "currency": self.currency,
                "starting_balance": Decimal("0"),
            },
        )
        BankAccount.objects.get_or_create(
            code="99161011",
            defaults={
                "name": "General & Admin Exp",
                "account_type": "expense",
                "currency": self.currency,
                "starting_balance": Decimal("0"),
            },
        )
        # GL section labels in fixture must resolve to seeded accounts.
        gl_path = self.gl_dir / "SkyLine Tours_General LedgerTEST.csv"
        gl_text = _UNIT108_GL.replace(
            "11101 Cash on hand EGP",
            "99111101 Cash on hand EGP",
        ).replace(
            "Opening balance equity",
            "99161011 General & Admin Exp",
        )
        gl_path.write_text(gl_text, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmpdir.cleanup()
        clear_register_lookup()
        clear_bank_account_cache()

    def test_single_pass_matches_per_project_builder(self) -> None:
        prefetch_gl_scan_state()
        legacy_rows = build_project_gl_index(self.project_108, self.gl_dir, project_filter="108")
        single_stats = rebuild_project_gl_caches_single_pass(
            self.gl_dir,
            project_ref="108",
            project_ids=[self.project_108.id],
            dry_run=True,
        )
        self.assertEqual(single_stats["projects_indexed"], 1)
        detail = single_stats["details"][0]
        self.assertEqual(detail["project_id"], self.project_108.id)
        self.assertEqual(detail["count"], len(legacy_rows))

    def test_project_ref_108_scopes_index(self) -> None:
        stats = rebuild_project_gl_caches_single_pass(
            self.gl_dir,
            project_ref="108",
            dry_run=True,
        )
        indexed_ids = {detail["project_id"] for detail in stats["details"]}
        self.assertIn(self.project_108.id, indexed_ids)
        self.assertNotIn(self.project_99.id, indexed_ids)

    def test_single_pass_writes_cache_on_confirm(self) -> None:
        from core.project_gl_index_services import load_project_gl_cache

        stats = rebuild_project_gl_caches_single_pass(
            self.gl_dir,
            project_ref="108",
            dry_run=False,
        )
        self.assertGreater(stats["total_rows"], 0)
        cached = load_project_gl_cache(self.project_108.id)
        self.assertEqual(len(cached), stats["details"][0]["count"])
