"""Cancel legacy completed rows that reception already soft-hidden (align DB trigger with desk balance)."""

from django.db import migrations


def forwards_cancel_hidden_completed(apps, schema_editor):
    ReceptionistTransactionMeta = apps.get_model("core", "ReceptionistTransactionMeta")
    TransactionsLog = apps.get_model("core", "TransactionsLog")
    Reservation = apps.get_model("core", "Reservation")

    from django.utils import timezone

    reservation_ids: set[int] = set()
    now = timezone.now()

    for meta in ReceptionistTransactionMeta.objects.filter(is_hidden=True).iterator():
        txn = TransactionsLog.objects.filter(pk=meta.transaction_log_id).first()
        if txn is None:
            continue
        status = (txn.transaction_status or "").strip().lower()
        if status != "completed":
            continue

        gateway = txn.gateway_response if isinstance(txn.gateway_response, dict) else {}
        hide_meta = gateway.get("receptionist_hide") if isinstance(gateway.get("receptionist_hide"), dict) else {}
        if not hide_meta.get("original_status"):
            hide_meta["original_status"] = txn.transaction_status
        hide_meta["hidden_at"] = now.isoformat()
        hide_meta["hidden_reason"] = (meta.hidden_reason or "Backfill: reception hide")[:2000]
        hide_meta["backfilled"] = True
        gateway["receptionist_hide"] = hide_meta

        TransactionsLog.objects.filter(pk=txn.pk).update(
            transaction_status="cancelled",
            gateway_response=gateway,
            updated_at=now,
        )
        if txn.reservation_id:
            reservation_ids.add(int(txn.reservation_id))

    if not reservation_ids:
        return

    from core import reception_services

    for reservation_id in reservation_ids:
        reception_services.sync_reservation_actually_paid(reservation_id)


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0011_resync_currency_and_drop_orphan_table"),
    ]

    operations = [
        migrations.RunPython(forwards_cancel_hidden_completed, migrations.RunPython.noop),
    ]
