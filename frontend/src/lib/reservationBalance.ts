type BalanceFields = {
  total_payment: string | number;
  actually_paid: string | number;
};

/** Remaining guest balance (never negative). */
export function reservationRemaining(reservation: BalanceFields): number {
  const total = Number(reservation.total_payment || 0);
  const paid = Number(reservation.actually_paid || 0);
  const remaining = total - paid;
  if (!Number.isFinite(remaining)) return 0;
  return Math.max(0, Math.round(remaining * 100) / 100);
}

export function isReservationFullyPaid(reservation: BalanceFields): boolean {
  return reservationRemaining(reservation) <= 0;
}
