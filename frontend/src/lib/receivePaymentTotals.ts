export type ReceivePaymentTotals = {
  amountReceived: number;
  amountApplied: number;
  amountCredit: number;
};

function quantizeMoney(value: number): number {
  return Math.round(value * 100) / 100;
}

function parseAmount(raw: string | number): number {
  const n = Number.parseFloat(String(raw ?? 0).replace(/,/g, ""));
  return Number.isFinite(n) ? n : 0;
}

export function computeReceivePaymentTotals(
  amountReceived: string | number,
  linePayments: Record<number, string>,
  selectedIds: Set<number>,
): ReceivePaymentTotals {
  const received = quantizeMoney(parseAmount(amountReceived));
  let applied = 0;
  for (const id of selectedIds) {
    applied += parseAmount(linePayments[id] ?? "0");
  }
  applied = quantizeMoney(applied);
  const amountCredit = quantizeMoney(Math.max(received - applied, 0));
  return { amountReceived: received, amountApplied: applied, amountCredit };
}

export function autoApplyPayments(
  amountReceived: string | number,
  rows: { id: number; open_balance: string }[],
  selectedIds: Set<number>,
): Record<number, string> {
  let remaining = parseAmount(amountReceived);
  const next: Record<number, string> = {};
  const ordered = rows.filter((r) => selectedIds.has(r.id));
  for (const row of ordered) {
    if (remaining <= 0) {
      next[row.id] = "0.00";
      continue;
    }
    const open = parseAmount(row.open_balance);
    const pay = quantizeMoney(Math.min(open, remaining));
    next[row.id] = pay.toFixed(2);
    remaining = quantizeMoney(remaining - pay);
  }
  return next;
}
