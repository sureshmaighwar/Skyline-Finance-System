import { cn, formatCurrency, downloadBlob } from "./utils";
import api from "../api";
import { apiData } from "../envelope";

export type ExpenseListRow = {
  id: number;
  ref_no: number;
  payment_date: string;
  type: string;
  payee_room_id: number | null;
  payee_label: string;
  supplier_id: number | null;
  supplier_label?: string;
  category_summary: string;
  category_id: number | null;
  subtotal: string;
  tax_total: string;
  total: string;
  currency_code: string;
  total_egp: string;
};

export type ExpenseLine = {
  id?: number;
  category_id: number | null;
  chart_account_id?: number | null;
  category_label?: string;
  description: string;
  amount: string;
  tax_rate_id: number | null;
  tax_amount?: string;
  billable: boolean;
  project_room_id: number | null;
  project_room_label?: string;
  customer_id?: number | null;
  project_id?: number | null;
  line_memo: string;
  sort_order?: number;
};

export type ExpenseDetail = {
  id: number;
  ref_no: number;
  payee_room_id: number | null;
  payee_label: string;
  supplier_id: number | null;
  supplier_label?: string;
  payment_account_id: number;
  payment_account_label: string;
  payment_date: string;
  payment_method_id: number | null;
  currency_id: number;
  currency_code: string;
  tax_mode: "exclusive" | "inclusive" | "out_of_scope";
  memo: string;
  subtotal: string;
  tax_total: string;
  total: string;
  total_egp: string;
  lines: ExpenseLine[];
  attachments: { id: number; original_name: string; size_bytes: number; url: string; uploaded_at: string }[];
};

export type DropdownOption = {
  id: number;
  label: string;
  subLabel?: string;
};

export function formatExpenseMoney(value: string | number, currencyCode = "EGP"): string {
  const sym = currencyCode === "EGP" ? "E£" : currencyCode === "USD" ? "$" : currencyCode === "EUR" ? "€" : `${currencyCode} `;
  return `${sym}${formatCurrency(value)}`;
}

export function deskTodayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

export function last12MonthsRange(): { from: string; to: string } {
  const to = new Date();
  const from = new Date();
  from.setFullYear(from.getFullYear() - 1);
  return { from: from.toISOString().slice(0, 10), to: to.toISOString().slice(0, 10) };
}

export async function fetchExpenses(params: Record<string, string | number | undefined>) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") search.set(k, String(v));
  });
  return apiData<{ count: number; page: number; limit: number; total_pages: number; results: ExpenseListRow[] }>(
    await api.get(`/api/expenses/?${search.toString()}`),
  );
}

export async function exportExpensesCsv(params: Record<string, string | undefined>) {
  const { downloadListExport } = await import("./exports");
  await downloadListExport("expenses", "csv", params);
}

export async function exportExpenses(format: "csv" | "xlsx" | "pdf", params: Record<string, string | undefined>) {
  const { downloadListExport } = await import("./exports");
  await downloadListExport("expenses", format, params);
}

export function emptyLine(): ExpenseLine {
  return {
    category_id: null,
    chart_account_id: null,
    description: "",
    amount: "0",
    tax_rate_id: null,
    billable: false,
    project_room_id: null,
    customer_id: null,
    project_id: null,
    line_memo: "",
    sort_order: 0,
  };
}

export const EXPENSE_COLUMNS = [
  { id: "payment_date", label: "DATE", default: true },
  { id: "type", label: "TYPE", default: true },
  { id: "ref_no", label: "NO.", default: true },
  { id: "payee_label", label: "PAYEE", default: true },
  { id: "category_summary", label: "CATEGORY", default: true },
  { id: "subtotal", label: "TOTAL BEFORE SALES TAX", default: true },
  { id: "tax_total", label: "SALES TAX", default: true },
  { id: "total", label: "TOTAL", default: true },
  { id: "action", label: "ACTION", default: true },
] as const;

export type ExpenseColumnId = (typeof EXPENSE_COLUMNS)[number]["id"];

export type ExpenseTaxMode = ExpenseDetail["tax_mode"];

export const TAX_MODE_LABELS: Record<ExpenseTaxMode, string> = {
  exclusive: "Amounts are Exclusive of Tax",
  inclusive: "Amounts are Inclusive of Tax",
  out_of_scope: "Out of Scope of Tax",
};

export const TAX_MODE_HELP: Record<ExpenseTaxMode, string> = {
  exclusive: "Line amounts are before VAT. Tax is added on top to reach the total.",
  inclusive: "Line amounts include VAT (receipt total). Tax is extracted from the amount.",
  out_of_scope: "No VAT applies. Tax rates are ignored for all lines.",
};

function quantizeMoney(value: number): number {
  return Math.round(value * 100) / 100;
}

export function parseAmount(raw: string | number | null | undefined): number {
  const cleaned = String(raw ?? "")
    .replace(/[^\d.,-]/g, "")
    .replace(/,/g, "");
  const n = Number.parseFloat(cleaned);
  return Number.isFinite(n) ? n : 0;
}

export function computeLineTotals(
  amount: string | number,
  ratePercent: string | number,
  taxMode: ExpenseTaxMode,
): { subtotal: number; tax: number; total: number } {
  const amt = quantizeMoney(parseAmount(amount));
  const rate = parseAmount(ratePercent);
  if (taxMode === "out_of_scope" || rate <= 0) {
    return { subtotal: amt, tax: 0, total: amt };
  }
  if (taxMode === "inclusive") {
    const tax = quantizeMoney((amt * rate) / (100 + rate));
    const subtotal = quantizeMoney(amt - tax);
    return { subtotal, tax, total: amt };
  }
  const tax = quantizeMoney((amt * rate) / 100);
  return { subtotal: amt, tax, total: quantizeMoney(amt + tax) };
}

export function computeExpenseLiveTotals(
  lines: ExpenseLine[],
  taxMode: ExpenseTaxMode,
  taxRatesById: Record<number, string>,
  conversionRateToEgp = 1,
  currencyCode = "EGP",
): { subtotal: number; taxTotal: number; total: number; totalEgp: number } {
  let subtotal = 0;
  let taxTotal = 0;
  let total = 0;
  for (const line of lines) {
    const rate = line.tax_rate_id ? taxRatesById[line.tax_rate_id] ?? "0" : "0";
    const lineTotals = computeLineTotals(line.amount, rate, taxMode);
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

export function stripAmountCommas(value: string): string {
  return value.replace(/,/g, "");
}

export async function downloadExpenseVoucherPdf(id: number, refNo: string | number) {
  const res = await api.get(`/api/expenses/${id}/pdf/`, { responseType: "blob" });
  downloadBlob(res.data as Blob, `expense-voucher-${refNo}.pdf`);
}

export function cnQb(...inputs: Parameters<typeof cn>) {
  return cn(...inputs);
}
