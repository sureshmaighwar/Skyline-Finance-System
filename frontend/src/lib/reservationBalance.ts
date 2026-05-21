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

/** Convert entered payment amount to EGP using finance-configured rate. */
export function paymentAmountToEgp(amount: number, rate: number): number {
  const value = Number(amount || 0) * Number(rate || 1);
  if (!Number.isFinite(value)) return 0;
  return Math.round(value * 100) / 100;
}
