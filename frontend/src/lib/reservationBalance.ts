type BalanceFields = {
  total_payment: string | number;
  actually_paid: string | number;
};

export type InvoiceBalanceFields = BalanceFields & {
  currency_code?: string | null;
  invoice_amount?: string | number | null;
  invoice_rate_to_egp?: string | number | null;
  remaining_egp?: string | number | null;
  remaining_invoice?: string | number | null;
};

/** Remaining guest balance in EGP ledger (never negative). */
export function reservationRemaining(reservation: BalanceFields): number {
  const total = Number(reservation.total_payment || 0);
  const paid = Number(reservation.actually_paid || 0);
  const remaining = total - paid;
  if (!Number.isFinite(remaining)) return 0;
  return Math.max(0, Math.round(remaining * 100) / 100);
}

export function reservationInvoiceCurrency(reservation: InvoiceBalanceFields): string {
  return (reservation.currency_code || "EGP").toUpperCase();
}

/** Remaining in guest invoice currency (from API or derived from EGP). */
export function reservationRemainingInvoice(reservation: InvoiceBalanceFields): number {
  if (reservation.remaining_invoice != null && reservation.remaining_invoice !== "") {
    const fromApi = Number(reservation.remaining_invoice);
    if (Number.isFinite(fromApi)) return Math.max(0, Math.round(fromApi * 100) / 100);
  }
  const remainingEgp =
    reservation.remaining_egp != null && reservation.remaining_egp !== ""
      ? Number(reservation.remaining_egp)
      : reservationRemaining(reservation);
  const rate = Number(reservation.invoice_rate_to_egp || 1);
  if (!Number.isFinite(remainingEgp) || !Number.isFinite(rate) || rate <= 0) return 0;
  return Math.max(0, Math.round((remainingEgp / rate) * 100) / 100);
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

/** Suggested payment amount in selected currency from EGP outstanding balance. */
export function outstandingInPaymentCurrency(outstandingEgp: number, paymentRateToEgp: number): number {
  const rate = Number(paymentRateToEgp || 1);
  if (!Number.isFinite(outstandingEgp) || outstandingEgp <= 0) return 0;
  if (!Number.isFinite(rate) || rate <= 0) return 0;
  if (rate === 1) return Math.round(outstandingEgp * 100) / 100;
  return Math.round((outstandingEgp / rate) * 100) / 100;
}
