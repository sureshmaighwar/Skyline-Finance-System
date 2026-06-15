"""Backfill receptionist register lines after COA cutover date."""

from __future__ import annotations

from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from core import receptionist_register_services
from core.models import BankAccount, User


class Command(BaseCommand):
    help = "Post cleared receptionist payments to bank register on/after cutover date."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--since", help="Cutover date YYYY-MM-DD (default: account balance_as_of_date).")
        parser.add_argument("--confirm", action="store_true", help="Execute posts (default is dry-run count).")

    def handle(self, *args, **options) -> None:
        account = BankAccount.objects.filter(receptionist_register=True).order_by("code").first()
        if not account:
            account = BankAccount.objects.filter(code__iexact="11107").first()
        if not account:
            raise CommandError("No receptionist register account (11107) found.")

        since_raw = options.get("since") or (account.balance_as_of_date.isoformat() if account.balance_as_of_date else "")
        if not since_raw:
            raise CommandError("Set balance_as_of_date on COA import or pass --since=YYYY-MM-DD.")
        since = datetime.strptime(since_raw[:10], "%Y-%m-%d").date()

        user = User.objects.filter(is_active=True).order_by("id").first()
        if not user:
            raise CommandError("No active user for audit created_by.")

        dry_run = not options["confirm"]
        count = receptionist_register_services.backfill_receptionist_register(since=since, user=user, dry_run=dry_run)
        if dry_run:
            self.stdout.write(self.style.WARNING(f"Dry run: would post {count} receptionist register line(s). Pass --confirm."))
        else:
            self.stdout.write(self.style.SUCCESS(f"Posted {count} receptionist register line(s) since {since}."))
