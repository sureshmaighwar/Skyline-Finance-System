"""Classify COA accounts and apply deterministic currency corrections from FX workbook."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.console_safe import safe_write
from core.import_services.gl_foreign_account_classifier import (
    apply_foreign_account_classification,
    plan_foreign_account_classification,
)


class Command(BaseCommand):
    help = "Plan or apply deterministic BankAccount.currency fixes from FX workbook evidence."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--file", required=True, help="Path to FX enrichment workbook (.xlsx).")
        parser.add_argument("--organization-id", type=int, default=1)
        parser.add_argument("--confirm", action="store_true", help="Apply deterministic currency fixes.")
        parser.add_argument(
            "--output",
            default="",
            help="Optional JSON report path (default: stdout only).",
        )

    def handle(self, *args, **options) -> None:
        workbook = Path(options["file"]).expanduser().resolve()
        if not workbook.is_file():
            raise CommandError(f"Workbook not found: {workbook}")

        if options.get("confirm"):
            result = apply_foreign_account_classification(workbook)
            safe_write(self.stdout, self.style.SUCCESS("Applied deterministic currency corrections."))
        else:
            result = plan_foreign_account_classification(workbook)
            safe_write(self.stdout, "Dry run — pass --confirm to apply deterministic fixes.")

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))
        if options.get("output"):
            out = Path(options["output"])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
            safe_write(self.stdout, f"Wrote report: {out}")
