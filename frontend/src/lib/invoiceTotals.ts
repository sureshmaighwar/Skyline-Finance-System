import type { ExpenseTaxMode } from "./expenses";
import { computeLineTotals } from "./expenses";

export type InvoiceLineInput = {
  qty: string;
  rate: string;
  amount: string;
  tax_rate_id: number | null;
};

export type InvoiceLiveTotals = {
  subtotal: number;
  taxTotal: number;
  discountAmount: number;
  total: number;
  totalEgp: number;
  balanceDue: number;
};

function quantizeMoney(value: number): number {
  return Math.round(value * 100) / 100;
}

function parseAmount(raw: string | number): number {
  const n = Number.parseFloat(String(raw ?? 0).replace(/,/g, ""));
  return Number.isFinite(n) ? n : 0;
}

function lineAmount(line: InvoiceLineInput): number {
  const amount = parseAmount(line.amount);
  if (amount > 0) return quantizeMoney(amount);
  return quantizeMoney(parseAmount(line.qty || "1") * parseAmount(line.rate));
}

export function computeInvoiceLiveTotals(
  lines: InvoiceLineInput[],
  amountsAre: ExpenseTaxMode,
  taxRatesById: Record<number, string>,
  discountType: "percent" | "amount",
  discountValue: string | number,
  conversionRateToEgp = 1,
  currencyCode = "EGP",
): InvoiceLiveTotals {
  let subtotal = 0;
  let taxTotal = 0;
  const taxMode: ExpenseTaxMode = amountsAre === "out_of_scope" ? "out_of_scope" : amountsAre;

  for (const line of lines) {
    const amount = lineAmount(line);
    if (amount <= 0) continue;
    const rate = line.tax_rate_id ? taxRatesById[line.tax_rate_id] ?? "0" : "0";
    const lineTotals = computeLineTotals(amount, rate, taxMode);
    subtotal += lineTotals.subtotal;
    taxTotal += lineTotals.tax;
  }

  subtotal = quantizeMoney(subtotal);
  taxTotal = quantizeMoney(taxTotal);
  const preDiscount = quantizeMoney(subtotal + taxTotal);
  const discRaw = parseAmount(discountValue);
  const discountAmount =
    discountType === "percent"
      ? quantizeMoney(preDiscount * (discRaw / 100))
      : quantizeMoney(Math.min(discRaw, preDiscount));
  const total = quantizeMoney(preDiscount - discountAmount);
  const totalEgp = currencyCode === "EGP" ? total : quantizeMoney(total * conversionRateToEgp);

  return {
    subtotal,
    taxTotal,
    discountAmount,
    total,
    totalEgp,
    balanceDue: total,
  };
}
