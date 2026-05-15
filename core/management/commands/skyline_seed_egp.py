from django.core.management.base import BaseCommand

from core.services import ensure_egp_row


class Command(BaseCommand):
    help = "Ensure the fixed EGP currency row exists in core_currency."

    def handle(self, *args, **options) -> None:
        ensure_egp_row()
        self.stdout.write(self.style.SUCCESS("EGP row OK."))
