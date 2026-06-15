"""Post cleared receptionist payments to the bank register ledger (11107)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.utils import timezone

from core import accounting_services, bank_services, reception_services, services
from core.bank_constants import SIDE_DEBIT, TRANSACTION_KIND_PAYMENT
from core.models import BankAccount, BankRegisterEntry, BankTransactionType, SubTransaction, TransactionsLog

TWO = Decimal("0.01")


def _receptionist_target_account() -> BankAccount | None:
    account = BankAccount.objects.filter(receptionist_register=True, is_active=True).order_by("code").first()
    if account:
        return account
    return BankAccount.objects.filter(code__iexact="11107", is_active=True).first()


def _payment_tx_type() -> BankTransactionType:
    existing = BankTransactionType.objects.filter(name__iexact="Payment").first()
    if existing:
        return existing
    return BankTransactionType.objects.create(name="Payment", kind=TRANSACTION_KIND_PAYMENT)


def _should_skip_txn(txn: TransactionsLog) -> bool:
    hidden = reception_services.hidden_transaction_ids()
    if txn.id in hidden:
        return True
    if SubTransaction.objects.filter(parent_transaction_log_id=txn.id).exists():
        return True
    if txn.reservation_id:
        from core.models import Reservation

        res = Reservation.objects.filter(pk=txn.reservation_id).select_related("room").first()
        if res and accounting_services.reservation_requires_split(res):
            return True
    return False


def post_receptionist_payment_to_register(txn: TransactionsLog, user) -> BankRegisterEntry | None:
    """Create idempotent debit register line for a cleared receptionist payment."""
    account = _receptionist_target_account()
    if not account:
        return None
    if _should_skip_txn(txn):
        return None

    if account.balance_as_of_date and txn.processed_at:
        txn_date = txn.processed_at.date()
        if txn_date <= account.balance_as_of_date:
            return None

    existing = BankRegisterEntry.objects.filter(
        bank_account=account,
        source_type=BankRegisterEntry.SOURCE_RECEPTIONIST,
        source_id=txn.id,
    ).first()
    if existing:
        return existing

    amount_egp = accounting_services.amount_egp(txn)
    if amount_egp <= 0:
        return None

    entry_date = txn.processed_at.date() if txn.processed_at else timezone.now().date()
    room_name = ""
    if txn.reservation_id and txn.reservation and txn.reservation.room:
        room_name = txn.reservation.room.room_name or txn.reservation.room.room_number or ""
    memo = bank_services._build_receptionist_memo(
        night_date=entry_date,
        room_name=room_name,
        amount_egp=amount_egp,
    )
    tx_type = _payment_tx_type()
    return BankRegisterEntry.objects.create(
        bank_account=account,
        entry_date=entry_date,
        transaction_type=tx_type,
        entry_name=f"Cash customer EGP: {room_name or '—'}",
        memo=memo,
        side=SIDE_DEBIT,
        amount=amount_egp.quantize(TWO),
        source_type=BankRegisterEntry.SOURCE_RECEPTIONIST,
        source_id=txn.id,
        created_by=user,
    )


def backfill_receptionist_register(*, since: date, user, dry_run: bool = True) -> int:
    """Post cleared receptionist payments on/after cutover date."""
    account = _receptionist_target_account()
    if not account:
        return 0
    cutover = since or account.balance_as_of_date
    if not cutover:
        return 0

    hidden = reception_services.hidden_transaction_ids()
    qs = (
        TransactionsLog.objects.filter(
            clearance_records__isnull=False,
            processed_at__date__gte=cutover,
        )
        .exclude(transaction_status__in=["cancelled", "failed"])
        .distinct()
    )
    if hidden:
        qs = qs.exclude(id__in=hidden)

    posted = 0
    for txn in qs.select_related("reservation", "reservation__room", "transaction_type", "accounting_rate"):
        clearance_map = services.ensure_payment_clearances([txn])
        clearance = clearance_map.get(txn.id)
        if not clearance or not clearance.is_cleared:
            continue
        if dry_run:
            posted += 1
            continue
        row = post_receptionist_payment_to_register(txn, user)
        if row:
            posted += 1
    return posted
