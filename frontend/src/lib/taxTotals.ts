import type { BillCategoryLine, BillItemLine, JournalEntryLine } from "./accountingDocs";
import { computeLineTotals, type ExpenseTaxMode } from "./expenses";

export type TaxRateRow = { id: number; rate_percent: string };

export type DocumentTaxTotals = {
  subtotal: number;
  taxTotal: number;
  total: number;
  totalEgp: number;
};

function quantizeMoney(value: number): number {
  return Math.round(value * 100) / 100;
}

function parseAmount(raw: string | number): number {
  const n = Number.parseFloat(String(raw ?? 0).replace(/,/g, ""));
  return Number.isFinite(n) ? n : 0;
}

export function buildTaxRatesById(rates: TaxRateRow[]): Record<number, string> {
  const map: Record<number, string> = {};
  for (const rate of rates) {
    map[rate.id] = rate.rate_percent;
  }
  return map;
}

function resolveBillItemAmount(line: BillItemLine): number {
  const amount = parseAmount(line.amount);
  if (amount > 0) return quantizeMoney(amount);
  const qty = parseAmount(line.qty || "1");
  const rate = parseAmount(line.rate);
  return quantizeMoney(qty * rate);
}

function aggregateLineTotals(
  amount: string | number,
  taxRateId: number | null,
  taxMode: ExpenseTaxMode,
  taxRatesById: Record<number, string>,
): { subtotal: number; tax: number; total: number } {
  const rate = taxRateId ? taxRatesById[taxRateId] ?? "0" : "0";
  return computeLineTotals(amount, rate, taxMode);
}

export function computeBillLiveTotals(
  categoryLines: BillCategoryLine[],
  itemLines: BillItemLine[],
  amountsAre: "exclusive" | "inclusive",
  taxRatesById: Record<number, string>,
  conversionRateToEgp = 1,
  currencyCode = "EGP",
): DocumentTaxTotals {
  const taxMode: ExpenseTaxMode = amountsAre;
  let subtotal = 0;
  let taxTotal = 0;

  for (const line of categoryLines) {
    const lineTotals = aggregateLineTotals(line.amount, line.tax_rate_id, taxMode, taxRatesById);
    subtotal += lineTotals.subtotal;
    taxTotal += lineTotals.tax;
  }

  for (const line of itemLines) {
    const amount = resolveBillItemAmount(line);
    const lineTotals = aggregateLineTotals(amount, line.tax_rate_id, taxMode, taxRatesById);
    subtotal += lineTotals.subtotal;
    taxTotal += lineTotals.tax;
  }

  subtotal = quantizeMoney(subtotal);
  taxTotal = quantizeMoney(taxTotal);
  const total = quantizeMoney(subtotal + taxTotal);
  const totalEgp = currencyCode === "EGP" ? total : quantizeMoney(total * conversionRateToEgp);
  return { subtotal, taxTotal, total, totalEgp };
}

export function computeJournalTaxSummary(
  lines: JournalEntryLine[],
  taxMode: ExpenseTaxMode,
  taxRatesById: Record<number, string>,
  conversionRateToEgp = 1,
  currencyCode = "EGP",
): DocumentTaxTotals {
  let subtotal = 0;
  let taxTotal = 0;
  let total = 0;

  for (const line of lines) {
    const debit = parseAmount(line.debit);
    const credit = parseAmount(line.credit);
    const amount = debit > 0 ? debit : credit;
    if (amount <= 0) continue;
    const lineTotals = aggregateLineTotals(amount, line.tax_rate_id, taxMode, taxRatesById);
    subtotal += lineTotals.subtotal;
    taxTotal += lineTotals.tax;
    total += lineTotals.total;
  }

  subtotal = quantizeMoney(subtotal);
  taxTotal = quantizeMoney(taxTotal);
  total = quantizeMoney(total);
  const totalEgp = currencyCode === "EGP" ? total : quantizeMoney(total * conversionRateToEgp);
  return { subtotal, taxTotal, total, totalEgp };
}
