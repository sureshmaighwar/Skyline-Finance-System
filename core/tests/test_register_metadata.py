"""Tests for QuickBooks register metadata capture and enrichment."""

from __future__ import annotations

from django.test import SimpleTestCase

from core.register_metadata import (
    build_qb_extra_from_import_row,
    parse_unit_label_from_import_row,
    register_create_kwargs_from_import_row,
)


class RegisterMetadataTests(SimpleTestCase):
    def test_parse_unit_from_name(self) -> None:
        label = parse_unit_label_from_import_row({"entry_name": "Cash customer EGP: Unit8"})
        self.assertEqual(label, "Unit8")

    def test_parse_unit_from_column(self) -> None:
        label = parse_unit_label_from_import_row({"unit": "Unit13"})
        self.assertEqual(label, "Unit13")

    def test_build_qb_extra_from_gl_row(self) -> None:
        extra = build_qb_extra_from_import_row(
            {
                "customer": "Walk-in",
                "supplier": "ZNADO",
                "product_service": "Accommodation",
                "quantity": "2",
                "rate": "400",
                "tax_code": "VAT",
                "tax_amount": "56",
                "project": "Corporate client",
                "split_account_raw": "21201 AP",
            }
        )
        self.assertEqual(extra["customer_raw"], "Walk-in")
        self.assertEqual(extra["supplier_raw"], "ZNADO")
        self.assertEqual(extra["product_raw"], "Accommodation")
        self.assertEqual(extra["quantity"], "2")
        self.assertEqual(extra["rate"], "400")
        self.assertEqual(extra["tax_code"], "VAT")
        self.assertEqual(extra["project_raw"], "Corporate client")
        self.assertEqual(extra["transfer_account_label"], "21201 AP")

    def test_register_create_kwargs_includes_ref_and_unit(self) -> None:
        kwargs = register_create_kwargs_from_import_row(
            {
                "num": "4540",
                "entry_name": "Cash customer EGP: Unit8",
                "supplier": "Vendor A",
            }
        )
        self.assertEqual(kwargs["ref_number"], "4540")
        self.assertEqual(kwargs["unit_label"], "Unit8")
        self.assertIn("supplier_raw", kwargs["qb_extra"])
