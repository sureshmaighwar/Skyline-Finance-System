"""Integration-style tests for GL all-accounts pipeline core behaviors."""

from __future__ import annotations

from tempfile import NamedTemporaryFile

from django.test import TestCase, override_settings
from openpyxl import Workbook

from core.import_services.gl_all_accounts_pipeline import GlAllAccountsPipeline, GlImportStopGoPolicy
from core.models import BankAccount, BankRegisterEntry, Currency, ImportRun, RawLedgerRow


def _write_fixture_workbook() -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = "11100 Cash"
    ws.append(
        [
            "Date",
            "Transaction Type",
            "Num",
            "Name",
            "Memo/Description",
            "Split",
            "Amount",
            "Balance",
            "Supplier",
            "Customer",
            "Product/Service",
            "Quantity",
            "Rate",
            "Distribution Account",
        ]
    )
    ws.append(["2026-01-01", "Exchange Gain or Loss", "R1", "N", "M", "21100 AP", "100.00", "100.00", "", "", "", "", "", "11100"])
    ws.append(["TOTAL", "", "", "", "", "", "", "", "", "", "", "", "", ""])
    ws2 = wb.create_sheet("21100 AP")
    ws2.append([cell.value for cell in ws[1]])
    ws2.append(["2026-01-01", "Exchange Gain or Loss", "R1", "N", "M", "11100 Cash", "-100.00", "-100.00", "", "", "", "", "", "21100"])
    temp = NamedTemporaryFile(suffix=".xlsx", delete=False)
    wb.save(temp.name)
    temp.close()
    return temp.name


@override_settings(GL_IMPORT_LOCK_DATE="2025-12-31")
class GlAllAccountsPipelineIntegrationTests(TestCase):
    def setUp(self) -> None:
        currency = Currency.objects.create(
            code="EGP",
            name="Egyptian Pound",
            conversion_rate_to_egp="1.0000",
            is_fixed=True,
            is_active=True,
        )
        BankAccount.objects.create(
            code="11100",
            name="Cash",
            account_type="cash_and_equivalents",
            detail_type="cash",
            currency=currency,
            receptionist_register=False,
            is_active=True,
        )
        BankAccount.objects.create(
            code="21100",
            name="AP",
            account_type="accounts_payable",
            detail_type="accounts_payable",
            currency=currency,
            receptionist_register=False,
            is_active=True,
        )

    def _run_pipeline(self, *, file_path: str, mode: str) -> ImportRun:
        run = ImportRun.objects.create(
            organization_id=1,
            mode=mode,
            source_file_hash=f"test-{mode}",
        )
        pipeline = GlAllAccountsPipeline(
            import_run=run,
            workbook_path=file_path,
            user=None,
            organization_id=1,
            mode=mode,
        )
        pipeline.run()
        run.refresh_from_db()
        return run

    def test_pipeline_creates_one_register_per_gl_row(self) -> None:
        file_path = _write_fixture_workbook()
        run = self._run_pipeline(file_path=file_path, mode=ImportRun.MODE_INITIAL_MIGRATION)
        self.assertEqual(run.status, ImportRun.STATUS_COMPLETED)
        self.assertEqual(RawLedgerRow.objects.filter(import_run=run).count(), 2)
        self.assertEqual(BankRegisterEntry.objects.filter(import_run=run).count(), 2)

    def test_incremental_mode_freezes_locked_rows(self) -> None:
        file_path = _write_fixture_workbook()
        run = self._run_pipeline(file_path=file_path, mode=ImportRun.MODE_INCREMENTAL)
        self.assertEqual(BankRegisterEntry.objects.filter(import_run=run, affects_balance=False).count(), 0)
