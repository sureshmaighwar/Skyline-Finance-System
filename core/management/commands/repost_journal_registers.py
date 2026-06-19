"""Re-post journal register rows after FX conversion fix (dry-run by default)."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.accounting_docs_services import post_journal_entry
from core.models import JournalEntry, User


class Command(BaseCommand):
    help = "Re-post posted journal entries to refresh register amounts after FX fix."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--apply", action="store_true", help="Apply re-post (default is dry-run).")
        parser.add_argument("--journal-id", type=int, help="Re-post a single journal entry id.")

    def handle(self, *args, **options) -> None:
        apply = options["apply"]
        journal_id = options.get("journal_id")
        qs = JournalEntry.objects.filter(is_posted=True).select_related("currency").prefetch_related(
            "lines__bank_account__currency"
        )
        if journal_id:
            qs = qs.filter(pk=journal_id)

        user = User.objects.filter(is_active=True).order_by("id").first()
        if not user:
            raise CommandError("No active user for audit created_by.")

        candidates = []
        for je in qs:
            je_code = je.currency.code if je.currency_id else "EGP"
            for line in je.lines.all():
                acct_code = line.bank_account.currency.code if line.bank_account.currency_id else "EGP"
                if je_code.upper() != acct_code.upper():
                    candidates.append(je)
                    break

        if not candidates:
            self.stdout.write(self.style.SUCCESS("No cross-currency posted journals found."))
            return

        self.stdout.write(f"Found {len(candidates)} cross-currency posted journal(s).")
        for je in candidates[:20]:
            self.stdout.write(f"  JE #{je.journal_no} id={je.id} currency={je.currency.code}")

        if not apply:
            self.stdout.write(self.style.WARNING("Dry run only. Pass --apply to re-post register rows."))
            return

        reposted = 0
        with transaction.atomic():
            for je in candidates:
                je.is_posted = False
                je.save(update_fields=["is_posted", "updated_at"])
                post_journal_entry(je, user)
                reposted += 1

        self.stdout.write(self.style.SUCCESS(f"Re-posted {reposted} journal entr{'y' if reposted == 1 else 'ies'}."))
