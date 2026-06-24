"""Tests for strict workbook fingerprint matching and orphan register purge helpers."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from core.coa_register_drift_services import (
    _register_fingerprint,
    _workbook_rows_by_fingerprint,
    list_extra_register_rows,
    list_orphan_sheet_register_rows,
)


class RegisterFingerprintTests(SimpleTestCase):
    def test_fingerprint_includes_date_side_amount_memo(self) -> None:
        entry = SimpleNamespace(
            entry_date=SimpleNamespace(isoformat=lambda: "2024-01-15"),
            side="debit",
            amount=Decimal("3900.00"),
            memo="Payroll orphan row",
        )
        fp = _register_fingerprint(entry)  # type: ignore[arg-type]
        self.assertEqual(fp, "2024-01-15|debit|3900.00|Payroll orphan row")


class WorkbookStrictSheetCodeTests(SimpleTestCase):
    @patch("core.coa_register_drift_services.iter_workbook_rows")
    def test_strict_excludes_orphan_sheet_without_code(self, mock_iter) -> None:
        orphan = SimpleNamespace(
            sheet_name="Payroll Expenses",
            raw_payload={
                "Distribution Account": "Payroll Expenses",
                "Amount": "3900.00",
                "Memo/Description": "orphan",
                "Date": "2024-01-01",
            },
        )
        coded = SimpleNamespace(
            sheet_name="61001 Payroll Expenses",
            raw_payload={
                "Distribution Account": "61001 Payroll Expenses",
                "Amount": "100.00",
                "Memo/Description": "valid",
                "Date": "2024-01-02",
            },
        )
        mock_iter.return_value = [orphan, coded]
        index = _workbook_rows_by_fingerprint(Path("dummy.xlsx"), "61001", strict_sheet_code=True)
        self.assertEqual(len(index), 1)
        self.assertIn("2024-01-02|debit|100.00|valid", index)

    @patch("core.coa_register_drift_services.iter_workbook_rows")
    def test_non_strict_includes_distribution_account_match(self, mock_iter) -> None:
        row = SimpleNamespace(
            sheet_name="Some Sheet",
            raw_payload={
                "Distribution Account": "61001 Payroll Expenses",
                "Amount": "50.00",
                "Memo/Description": "via dist",
                "Date": "2024-02-01",
            },
        )
        mock_iter.return_value = [row]
        index = _workbook_rows_by_fingerprint(Path("dummy.xlsx"), "61001", strict_sheet_code=False)
        self.assertEqual(len(index), 1)


class ListExtraRegisterRowsTests(SimpleTestCase):
    def test_flags_register_row_missing_from_workbook_index(self) -> None:
        account = MagicMock()
        orphan_entry = SimpleNamespace(
            id=99,
            side="debit",
            amount=Decimal("3900.00"),
            memo="orphan",
            entry_date=SimpleNamespace(isoformat=lambda: "2024-01-01"),
        )
        valid_entry = SimpleNamespace(
            id=100,
            side="debit",
            amount=Decimal("100.00"),
            memo="valid",
            entry_date=SimpleNamespace(isoformat=lambda: "2024-01-02"),
        )
        wb_index = {"2024-01-02|debit|100.00|valid": {}}

        with patch("core.coa_register_drift_services.BankRegisterEntry") as mock_model:
            mock_model.objects.filter.return_value.order_by.return_value = [orphan_entry, valid_entry]
            extras = list_extra_register_rows(
                account=account,
                import_run_id=1,
                workbook_index=wb_index,
            )
        self.assertEqual(len(extras), 1)
        self.assertEqual(extras[0].id, 99)


class ListOrphanSheetRegisterRowsTests(SimpleTestCase):
    def test_flags_rows_on_uncoded_sheet_name(self) -> None:
        account = MagicMock()
        account.code = "61001"
        orphan = SimpleNamespace(id=426, source_sheet_name="Payroll Expenses")
        valid = SimpleNamespace(id=191, source_sheet_name="61001 Payroll Expenses")

        with patch("core.coa_register_drift_services.BankRegisterEntry") as mock_model, patch(
            "core.coa_register_drift_services.extract_account_code"
        ) as mock_extract:
            mock_model.objects.filter.return_value.order_by.return_value = [orphan, valid]

            def _extract(label: str) -> str | None:
                if label.startswith("61001"):
                    return "61001"
                return None

            mock_extract.side_effect = _extract
            extras = list_orphan_sheet_register_rows(account=account, import_run_id=1)
        self.assertEqual(len(extras), 1)
        self.assertEqual(extras[0].id, 426)
