"""Audit foreign-currency supplier documents vs FX workbook parity."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.supplier_foreign_document_services import (
    audit_supplier_foreign_parity,
    build_supplier_foreign_index,
    default_fx_workbook_path,
    default_gl_workbook_path,
    export_parity_audit_csv,
)


class Command(BaseCommand):
    help = "Audit workbook vs DB parity for foreign-currency suppliers; export CSV."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--fx-workbook", default="")
        parser.add_argument("--gl-workbook", default="")
        parser.add_argument("--supplier-code", type=int, default=None)
        parser.add_argument(
            "--report",
            default="DOCS/exports/supplier_foreign_parity_audit.csv",
        )
        parser.add_argument("--fail-on-mismatch", action="store_true", default=False)

    def handle(self, *args, **options) -> None:
        fx_raw = (options.get("fx_workbook") or "").strip()
        gl_raw = (options.get("gl_workbook") or "").strip()
        fx_path = Path(fx_raw).expanduser().resolve() if fx_raw else default_fx_workbook_path()
        gl_path = Path(gl_raw).expanduser().resolve() if gl_raw else default_gl_workbook_path()
        if not fx_path.exists():
            raise CommandError(f"FX workbook not found: {fx_path}")

        index = build_supplier_foreign_index(fx_path, gl_path if gl_path.exists() else None)
        result = audit_supplier_foreign_parity(index, supplier_id=options.get("supplier_code"))
        safe_write(self.stdout, json.dumps(result, indent=2, default=str))

        report_path = Path(options["report"])
        export_parity_audit_csv(result.get("rows") or [], report_path)
        safe_write(self.stdout, f"Wrote report: {report_path}")

        if options.get("fail_on_mismatch") and (
            result.get("total_currency_mismatches") or result.get("total_missing_rows")
        ):
            raise CommandError(
                f"Parity audit found {result.get('total_currency_mismatches')} currency mismatch(es) "
                f"and {result.get('total_missing_rows')} missing workbook row(s)."
            )

        safe_write(self.stdout, self.style.SUCCESS("Supplier foreign parity audit complete."))
