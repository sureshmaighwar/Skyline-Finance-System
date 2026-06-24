"""Tests for COA balance validation CSV loading and GL register truth helpers."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from core.coa_balance_validation_services import (
    _load_coa_csv_expectations,
    _load_fx_summary_expectations,
    classify_coa_mismatch,
    is_pl_account_type,
)


class LoadCoaCsvExpectationsTests(SimpleTestCase):
    @patch("core.coa_balance_validation_services.coa_preview_rows")
    @patch("core.coa_balance_validation_services.coa_mapping")
    @patch("core.coa_balance_validation_services.load_tabular_rows")
    @patch.object(Path, "is_file", return_value=True)
    @patch.object(Path, "read_bytes", return_value=b"Number,Full name,Total balance\n")
    def test_prefers_reference_balance_over_zero_starting(
        self, _mock_bytes, _mock_is_file, mock_load, mock_mapping, mock_preview
    ) -> None:
        mock_load.return_value = (["Number", "Full name", "Total balance"], [])
        mock_mapping.return_value = {}
        mock_preview.return_value = {
            "parsed_rows": [
                {
                    "code": "11107",
                    "action": "update",
                    "reference_balance": "7500000.00",
                    "starting_balance": "0.00",
                }
            ]
        }
        out = _load_coa_csv_expectations(Path("dummy.csv"))
        self.assertEqual(out["11107"], Decimal("7500000.00"))


class LoadFxSummaryExpectationsTests(SimpleTestCase):
    @patch("core.coa_balance_validation_services.iter_summary_validation_rows")
    @patch("core.coa_balance_validation_services.extract_account_code")
    def test_extracts_code_from_full_summary_label(self, mock_extract, mock_iter) -> None:
        row = MagicMock(account_code="11102 Cash on hand USD", ending_foreign_balance="0.11")
        mock_iter.return_value = [row]
        mock_extract.return_value = "11102"
        out = _load_fx_summary_expectations(Path("dummy.xlsx"))
        self.assertEqual(out["11102"], Decimal("0.11"))

class ClassifyCoaMismatchTests(SimpleTestCase):
    def test_corrupt_non_gl_takes_priority(self) -> None:
        result = classify_coa_mismatch(
            non_gl_row_count=610,
            register_gl_delta=Decimal("7502765.56"),
            summary_expected=Decimal("7502765.56"),
            live_balance=Decimal("-41018934.04"),
        )
        self.assertEqual(result, "corrupt_non_gl")

    def test_missing_gl_when_summary_has_activity(self) -> None:
        result = classify_coa_mismatch(
            non_gl_row_count=0,
            register_gl_delta=Decimal("0"),
            summary_expected=Decimal("3030865.00"),
            live_balance=Decimal("0"),
        )
        self.assertEqual(result, "missing_gl")

    def test_display_only_when_register_matches_but_live_differs(self) -> None:
        result = classify_coa_mismatch(
            non_gl_row_count=0,
            register_gl_delta=Decimal("7502765.56"),
            summary_expected=Decimal("7502765.56"),
            live_balance=Decimal("7506365.56"),
        )
        self.assertEqual(result, "display_only")

    def test_gl_register_drift_when_register_differs_from_summary(self) -> None:
        result = classify_coa_mismatch(
            non_gl_row_count=0,
            register_gl_delta=Decimal("7506665.56"),
            summary_expected=Decimal("7502765.56"),
            live_balance=Decimal("7506665.56"),
        )
        self.assertEqual(result, "gl_register_drift")

    def test_ok_when_all_aligned(self) -> None:
        result = classify_coa_mismatch(
            non_gl_row_count=0,
            register_gl_delta=Decimal("7502765.56"),
            summary_expected=Decimal("7502765.56"),
            live_balance=Decimal("7502765.56"),
        )
        self.assertEqual(result, "ok")


class IsPlAccountTypeTests(SimpleTestCase):
    def test_expense_is_pl(self) -> None:
        account = MagicMock()
        account.account_type = "expense"
        self.assertTrue(is_pl_account_type(account))

    def test_cash_is_not_pl(self) -> None:
        account = MagicMock()
        account.account_type = "cash_and_equivalents"
        self.assertFalse(is_pl_account_type(account))


class RawRowsStrictCodeOnlyTests(SimpleTestCase):
    @patch("core.models.RawLedgerRow")
    @patch("core.coa_account_diagnose_services.extract_account_code")
    def test_strict_skips_name_only_resolve(self, mock_extract, mock_row_model) -> None:
        from core.coa_account_diagnose_services import raw_rows_for_account_code

        orphan = MagicMock(
            source_sheet_name="Payroll Expenses",
            raw_payload={"Distribution Account": "Payroll Expenses", "Account": ""},
        )
        coded = MagicMock(
            source_sheet_name="61001 Payroll Expenses",
            raw_payload={"Distribution Account": "61001 Payroll Expenses", "Account": ""},
        )
        mock_row_model.STATUS_QUARANTINED = "quarantined"
        mock_row_model.objects.filter.return_value.exclude.return_value.filter.return_value.iterator.return_value = [
            orphan,
            coded,
        ]

        def _extract(label: str) -> str | None:
            if label.startswith("61001"):
                return "61001"
            return None

        mock_extract.side_effect = _extract
        rows = raw_rows_for_account_code(import_run_id=1, account_code="61001", strict_code_only=True)
        self.assertEqual(len(rows), 1)
        self.assertIs(rows[0], coded)

