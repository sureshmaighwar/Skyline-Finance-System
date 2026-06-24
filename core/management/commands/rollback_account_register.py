"""Remove non-GL register rows for a single COA account (duplicate repair)."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from core.bank_services import _bulk_manual_balance_deltas, _display_bank_balance
from core.console_safe import safe_write
from core.models import BankAccount, BankRegisterEntry


class Command(BaseCommand):
    help = (
        "Delete register rows for one account where import_run_id is null or differs "
        "from --keep-import-run-id (repairs duplicate account-history imports)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--account-code", required=True, help="BankAccount.code to repair.")
        parser.add_argument(
            "--keep-import-run-id",
            type=int,
            required=True,
            help="Preserve register rows tied to this GL ImportRun id.",
        )
        parser.add_argument("--organization-id", type=int, default=1)
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report counts only; default when --confirm is omitted.",
        )
        parser.add_argument("--confirm", action="store_true", help="Apply deletions.")
        parser.add_argument(
            "--report",
            default="DOCS/exports/rollback_account_register.json",
            help="JSON report path.",
        )

    def handle(self, *args, **options) -> None:
        code = str(options["account_code"]).strip()
        keep_run_id = int(options["keep_import_run_id"])
        dry_run = options.get("dry_run") or not options.get("confirm")

        account = BankAccount.objects.filter(code=code, is_active=True).first()
        if not account:
            raise CommandError(f"Account not found: {code}")

        base_qs = BankRegisterEntry.objects.filter(bank_account=account)
        keep_qs = base_qs.filter(import_run_id=keep_run_id)
        delete_qs = base_qs.filter(Q(import_run_id__isnull=True) | ~Q(import_run_id=keep_run_id))

        before_delta = _bulk_manual_balance_deltas([account.id]).get(account.id)
        before_balance = _display_bank_balance(account, before_delta)

        sample = list(
            delete_qs.order_by("entry_date", "id").values(
                "id", "entry_date", "side", "amount", "import_run_id", "memo"
            )[:10]
        )
        report = {
            "account_code": code,
            "account_id": account.id,
            "keep_import_run_id": keep_run_id,
            "rows_total": base_qs.count(),
            "rows_keep": keep_qs.count(),
            "rows_delete": delete_qs.count(),
            "balance_before": str(before_balance),
            "dry_run": dry_run,
            "delete_sample": sample,
        }

        if dry_run:
            safe_write(
                self.stdout,
                f"DRY RUN {code}: would delete {report['rows_delete']} rows, keep {report['rows_keep']}.",
                self.style.WARNING,
            )
        else:
            with transaction.atomic():
                deleted, _ = delete_qs.delete()
            after_delta = _bulk_manual_balance_deltas([account.id]).get(account.id)
            after_balance = _display_bank_balance(account, after_delta)
            report["rows_deleted"] = deleted
            report["balance_after"] = str(after_balance)
            safe_write(
                self.stdout,
                f"Deleted {deleted} register row(s) for {code}; balance {before_balance} -> {after_balance}.",
                self.style.SUCCESS,
            )

        safe_write(self.stdout, json.dumps(report, indent=2, default=str))

        report_path = Path(options["report"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        safe_write(self.stdout, f"Wrote report: {report_path}")
