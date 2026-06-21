"""Rollback a GL all-accounts import run."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import BankRegisterEntry, ImportRun, ImportRunAuditEvent, RawLedgerRow


class Command(BaseCommand):
    help = "Rollback register/raw artifacts for one GL import run id."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--run-id", type=int, required=True)
        parser.add_argument("--confirm", action="store_true")

    def handle(self, *args, **options) -> None:
        run = ImportRun.objects.filter(pk=options["run_id"]).first()
        if not run:
            raise CommandError(f"ImportRun not found: {options['run_id']}")
        if not options.get("confirm"):
            self.stdout.write("Dry run:")
            self.stdout.write(f"  register_rows={BankRegisterEntry.objects.filter(import_run=run).count()}")
            self.stdout.write(f"  raw_rows={RawLedgerRow.objects.filter(import_run=run).count()}")
            self.stdout.write("Pass --confirm to execute rollback.")
            return
        with transaction.atomic():
            reg_deleted, _ = BankRegisterEntry.objects.filter(import_run=run).delete()
            raw_deleted, _ = RawLedgerRow.objects.filter(import_run=run).delete()
            audit_deleted, _ = ImportRunAuditEvent.objects.filter(import_run=run).delete()
            ImportRunAuditEvent.objects.create(
                import_run=run,
                organization_id=run.organization_id,
                event_type="ROLLBACK",
                message=f"Rollback: register={reg_deleted} raw={raw_deleted}",
                payload={"register_deleted": reg_deleted, "raw_deleted": raw_deleted, "audit_deleted": audit_deleted},
            )
            run.status = ImportRun.STATUS_FAILED
            run.save(update_fields=["status", "updated_at"])
        self.stdout.write(self.style.SUCCESS(f"Rollback complete for run #{run.id}"))
        self.stdout.write(f"register_deleted={reg_deleted} raw_deleted={raw_deleted} audit_deleted={audit_deleted}")
