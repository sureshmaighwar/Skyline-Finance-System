"""Tests for GL importer fingerprint layers."""

from __future__ import annotations

from decimal import Decimal

from django.test import SimpleTestCase

from core.import_services.gl_fingerprints import (
    build_business_event_fingerprint,
    build_business_event_memo_tag,
    build_raw_row_fingerprint,
    build_stable_payload_signature,
)


class GlFingerprintTests(SimpleTestCase):
    def test_raw_fingerprint_same_sheet_and_row_is_duplicate(self) -> None:
        payload_sig = build_stable_payload_signature(
            {
                "entry_date": "2026-01-10",
                "transaction_type": "Journal Entry",
                "number": "JE-100",
                "amount": "100.00",
                "description": "Main memo",
                "split": "21100 AP",
                "distribution_account": "11100 Cash",
            }
        )
        fp_one = build_raw_row_fingerprint(1, "f" * 64, "11100 Cash", 21, payload_sig)
        fp_two = build_raw_row_fingerprint(1, "f" * 64, "11100 Cash", 21, payload_sig)
        self.assertEqual(fp_one, fp_two)

    def test_raw_fingerprint_changes_for_same_event_on_other_sheet(self) -> None:
        payload_sig = build_stable_payload_signature(
            {
                "entry_date": "2026-01-10",
                "transaction_type": "Journal Entry",
                "number": "JE-100",
                "amount": "100.00",
                "description": "Main memo",
                "split": "21100 AP",
                "distribution_account": "11100 Cash",
            }
        )
        fp_cash = build_raw_row_fingerprint(1, "f" * 64, "11100 Cash", 21, payload_sig)
        fp_ap = build_raw_row_fingerprint(1, "f" * 64, "21100 AP", 21, payload_sig)
        self.assertNotEqual(fp_cash, fp_ap)

    def test_business_fingerprint_dedupes_same_event_across_two_sheets(self) -> None:
        kwargs = {
            "organization_id": 1,
            "entry_date": "2026-01-10",
            "tx_type": "Journal Entry",
            "number": "JE-100",
            "amount": Decimal("100.00"),
            "supplier_id": None,
            "project_id": 8,
            "primary_account_code": "11100",
            "split_account_code": "21100",
        }
        key_one = build_business_event_fingerprint(**kwargs)
        key_two = build_business_event_fingerprint(**kwargs)
        self.assertEqual(key_one, key_two)
        self.assertIn("[QB:GL:", build_business_event_memo_tag(**kwargs))
