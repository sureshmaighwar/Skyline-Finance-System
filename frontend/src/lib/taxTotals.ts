import type { BillCategoryLine, BillItemLine, JournalEntryLine } from "./accountingDocs";
import { computeLineTotals, parseAmount, type ExpenseTaxMode } from "./expenses";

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

export function buildTaxRatesById(rates: TaxRateRow[]): Record<number, string> {
  const map: Record<number, string> = {};
  for (const rate of rates) {
    map[rate.id] = rate.rate_percent;
  }
  return map;
}

function resolveBillItemAmount(line: BillItemLine): number {
  const qty = parseAmount(line.qty || "1");
  const rate = parseAmount(line.rate);
  const calculated = quantizeMoney(qty * rate);
  if (calculated > 0) return calculated;
  return quantizeMoney(parseAmount(line.amount));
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
  amountsAre: ExpenseTaxMode,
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

  for (const line of lines) {
    const debit = parseAmount(line.debit);
    if (debit <= 0) continue;
    const lineTotals = aggregateLineTotals(debit, line.tax_rate_id, taxMode, taxRatesById);
    subtotal += lineTotals.subtotal;
    taxTotal += lineTotals.tax;
  }

  subtotal = quantizeMoney(subtotal);
  taxTotal = quantizeMoney(taxTotal);
  const total = quantizeMoney(subtotal + taxTotal);
  const totalEgp = currencyCode === "EGP" ? total : quantizeMoney(total * conversionRateToEgp);
  return { subtotal, taxTotal, total, totalEgp };
}
