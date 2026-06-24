"""Rebuild one account's GL register rows from RawLedgerRow."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.coa_register_rebuild_services import (
    preview_rebuild_account_register_from_gl,
    rebuild_account_register_from_gl,
)
from core.console_safe import safe_write
from core.import_services.gl_reimport import resolve_reimport_user


class Command(BaseCommand):
    help = "Delete and recreate GL register rows for one account from RawLedgerRow."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--account-code", required=True)
        parser.add_argument("--run-id", type=int, required=True)
        parser.add_argument("--gl-workbook", default="", help="Optional workbook for signed-sum comparison")
        parser.add_argument("--user-email", default="")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--confirm", action="store_true")

    def handle(self, *args, **options) -> None:
        code = str(options["account_code"]).strip()
        run_id = int(options["run_id"])
        gl_path = Path(options["gl_workbook"]).expanduser() if options.get("gl_workbook") else None
        dry_run = options.get("dry_run") or not options.get("confirm")

        if dry_run:
            result = preview_rebuild_account_register_from_gl(
                account_code=code,
                import_run_id=run_id,
                gl_workbook=gl_path,
            )
        else:
            user = resolve_reimport_user(options.get("user_email") or "")
            if not user:
                raise CommandError("No user for audit. Pass --user-email.")
            result = rebuild_account_register_from_gl(
                account_code=code,
                import_run_id=run_id,
                user=user,
                gl_workbook=gl_path,
            )

        if result.get("error"):
            raise CommandError(result["error"])

        safe_write(self.stdout, json.dumps(result, indent=2, default=str))
        if dry_run:
            safe_write(self.stdout, self.style.WARNING("Dry run — pass --confirm to apply."))
        else:
            safe_write(self.stdout, self.style.SUCCESS("Register rebuild completed."))
