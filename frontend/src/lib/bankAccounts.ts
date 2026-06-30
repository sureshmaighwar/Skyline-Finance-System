import api from "../api";
import axios from "axios";
import { apiData } from "../envelope";
import type { ExportFormat } from "../components/export/ExportMenuButton";
import { getApiErrorMessage } from "./apiErrors";
import { formatRate2dp } from "./fxCrossRate";
import { downloadBlob } from "./utils";

export type BankAccountRow = {
  id: number;
  code: string;
  name: string;
  description: string;
  account_type: string;
  account_type_label: string;
  detail_type: string;
  detail_type_label: string;
  parent_id: number | null;
  parent_label: string | null;
  is_subaccount: boolean;
  currency_id: number;
  currency_code: string;
  starting_balance: string;
  balance_as_of_date: string | null;
  receptionist_register: boolean;
  is_active: boolean;
  quickbooks_balance: string;
  bank_balance: string;
};

export type RegisterEntryRow = {
  id: number | string;
  source:
    | "manual"
    | "receptionist"
    | "expense"
    | "journal"
    | "transfer"
    | "bill"
    | "bill_payment"
    | "invoice"
    | "invoice_payment";
  editable?: boolean;
  can_edit?: boolean;
  can_delete?: boolean;
  delete_action?: "delete" | "void" | null;
  source_id?: number | null;
  source_edit_path?: string | null;
  entry_date: string;
  recorded_at: string | null;
  transaction_type: string;
  transaction_type_id?: number | null;
  name: string;
  unit_room_id?: number | null;
  unit_label?: string;
  memo: string;
  category_id?: number | null;
  chart_account_id?: number | null;
  category_label: string;
  product_service_id?: number | null;
  product_service_label: string;
  ref_no?: string;
  supplier_label?: string;
  customer_label?: string;
  project_label?: string;
  quantity?: string;
  rate?: string;
  sales_rep?: string;
  service_date?: string;
  tax_code?: string;
  tax_amount?: string;
  transfer_account_label?: string;
  bill_nos?: string;
  invoice_no?: string;
  attachment_count?: number;
  linked_doc_label?: string;
  linked_doc_path?: string | null;
  side?: string;
  debit: string;
  credit: string;
  amount: string;
  entry_currency_id?: number | null;
  entry_currency_code?: string;
  exchange_rate?: string | null;
  foreign_amount?: string | null;
  balance: string | null;
  affects_balance?: boolean;
};

export type RegisterResponse = {
  starting_balance: string;
  ending_balance: string;
  has_frozen_balance_rows?: boolean;
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: RegisterEntryRow[];
};

export type PaginatedBankAccounts = {
  count: number;
  page: number;
  limit: number;
  total_pages: number;
  results: BankAccountRow[];
};

export async function fetchBankAccounts(params: Record<string, string | number | undefined>): Promise<PaginatedBankAccounts> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") qs.set(k, String(v));
  });
  const q = qs.toString();
  return apiData(await api.get(q ? `/api/bank-accounts/?${q}` : "/api/bank-accounts/"));
}

export async function fetchBankAccount(
  id: number,
  params?: Record<string, string | number | undefined>,
): Promise<BankAccountRow> {
  const qs = new URLSearchParams();
  Object.entries(params ?? {}).forEach(([k, v]) => {
    if (v !== undefined && v !== "") qs.set(k, String(v));
  });
  const q = qs.toString();
  return apiData(await api.get(q ? `/api/bank-accounts/${id}/?${q}` : `/api/bank-accounts/${id}/`));
}

export async function fetchRegister(accountId: number, params: Record<string, string | number | undefined>): Promise<RegisterResponse> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") qs.set(k, String(v));
  });
  const q = qs.toString();
  return apiData(await api.get(q ? `/api/bank-accounts/${accountId}/register/?${q}` : `/api/bank-accounts/${accountId}/register/`));
}

export function formatBankMoney(value: string | number, currency = "EGP"): string {
  const n = Number(value);
  if (!Number.isFinite(n)) {
    return "â";
  }
  return new Intl.NumberFormat("en-EG", { style: "currency", currency, minimumFractionDigits: 2 }).format(n);
}

export function formatRegisterExchangeRate(row: RegisterEntryRow): string {
  if (row.rate?.trim()) return row.rate;
  if (row.exchange_rate && row.entry_currency_code) {
    const rate = formatRate2dp(row.exchange_rate);
    return `1 ${row.entry_currency_code} = ${rate} EGP`;
  }
  if (row.exchange_rate) return formatRate2dp(row.exchange_rate);
  return "";
}

export type RegisterAmountDisplay = {
  primary: string;
  secondary?: string;
};

/** Show foreign currency entered and converted ledger amount when they differ. */
export function formatRegisterAmountDisplay(
  row: RegisterEntryRow,
  accountCurrencyCode: string,
  ledgerAmount?: string,
): RegisterAmountDisplay {
  const accountCode = (accountCurrencyCode || "EGP").toUpperCase();
  const entryCode = (row.entry_currency_code || accountCode).toUpperCase();
  const foreign = (row.foreign_amount || "").trim();
  const ledger = (ledgerAmount ?? row.amount ?? "").trim();

  if (foreign && entryCode !== accountCode && ledger) {
    return {
      primary: formatBankMoney(ledger, accountCode),
      secondary: `from ${formatBankMoney(foreign, entryCode)}`,
    };
  }
  if (ledger) {
    return { primary: formatBankMoney(ledger, accountCode) };
  }
  return { primary: "—" };
}

export type RegisterEntryPayload = {
  entry_date: string;
  transaction_type_id: number;
  unit_room_id?: number | null;
  unit_label?: string | null;
  memo?: string;
  category_id?: number | null;
  chart_account_id?: number | null;
  side: "debit" | "credit";
  amount: string;
  entry_currency_id?: number | null;
  exchange_rate?: string | null;
  product_service_id?: number | null;
};

export async function updateRegisterEntry(accountId: number, entryId: number, payload: RegisterEntryPayload) {
  return apiData(await api.put(`/api/bank-accounts/${accountId}/register/${entryId}/`, payload));
}

export async function deleteRegisterEntry(accountId: number, entryId: number) {
  return apiData(await api.delete(`/api/bank-accounts/${accountId}/register/${entryId}/`));
}

export async function deleteBankAccount(id: number) {
  return apiData(await api.delete(`/api/bank-accounts/${id}/`));
}

export async function exportBankAccountsCsv(params: Record<string, string | undefined>) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v) qs.set(k, v);
  });
  const q = qs.toString();
  try {
    const res = await api.get(`/api/bank-accounts/export${q ? `?${q}` : ""}`, { responseType: "blob" });
    downloadBlob(res.data as Blob, `bank-accounts-${new Date().toISOString().slice(0, 10)}.csv`);
    return;
  } catch {
    void 0; // fallback: client-side export from list API below
  }
  const data = await fetchBankAccounts({ ...params, page: 1, limit: 500 });
  const header = ["Code", "Name", "Account Type", "Currency", "QB Balance", "Bank Balance", "Active"];
  const lines = data.results.map((r) =>
    [
      r.code,
      `"${r.name.replace(/"/g, '""')}"`,
      r.account_type_label || r.account_type,
      r.currency_code,
      r.quickbooks_balance,
      r.bank_balance,
      r.is_active ? "Active" : "Inactive",
    ].join(","),
  );
  const csv = [header.join(","), ...lines].join("\n");
  downloadBlob(new Blob([csv], { type: "text/csv;charset=utf-8" }), `bank-accounts-${new Date().toISOString().slice(0, 10)}.csv`);
}

export async function exportRegister(accountId: number, format: ExportFormat, params: Record<string, string | undefined>) {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v) searchParams.set(k, v);
  });
  const ext = format === "xlsx" ? "xlsx" : format === "pdf" ? "pdf" : "csv";
  const query = searchParams.toString();
  const path = `/api/bank-accounts/${accountId}/register/export${query ? `?${query}&format=${ext}` : `?format=${ext}`}`;
  try {
    const res = await api.get(path, {
      responseType: "blob",
      validateStatus: (status) => status < 600,
    });
    if (res.status >= 400) {
      const data = res.data as Blob;
      const text = await data.text();
      try {
        const parsed = JSON.parse(text) as { error?: string | { message?: string }; message?: string };
        const parsedError = typeof parsed.error === "string" ? parsed.error : parsed.error?.message;
        throw new Error(parsedError || parsed.message || "Export failed.");
      } catch (err) {
        if (err instanceof Error && err.message !== "Export failed.") throw err;
        throw new Error(text || "Export failed.");
      }
    }
    downloadBlob(res.data as Blob, `register-${accountId}.${ext}`);
  } catch (err) {
    if (axios.isAxiosError(err) && err.response?.data instanceof Blob) {
      const text = await err.response.data.text();
      try {
        const parsed = JSON.parse(text) as { error?: string | { message?: string }; message?: string };
        const parsedError = typeof parsed.error === "string" ? parsed.error : parsed.error?.message;
        throw new Error(parsedError || parsed.message || "Export failed.");
      } catch (parseErr) {
        if (parseErr instanceof Error && parseErr.message !== "Export failed.") throw parseErr;
        throw new Error(text || "Export failed.");
      }
    }
    const message = getApiErrorMessage(err, "Export failed.");
    const code = (err as { code?: string })?.code;
    if (
      code === "ERR_NETWORK" ||
      /blocked by client|network error|failed to fetch/i.test(message)
    ) {
      throw new Error(
        "Download blocked by a browser extension. Disable ad blocker for localhost or allow this site.",
      );
    }
    throw err instanceof Error ? err : new Error(message);
  }
}

/** @deprecated Use exportRegister(accountId, "csv", params) */
export async function exportRegisterCsv(accountId: number, params: Record<string, string | undefined>) {
  await exportRegister(accountId, "csv", params);
}

/** QB footer/meta transaction types excluded from register manual form dropdown. */
function normalizeRegisterTxTypeName(name: string): string {
  return (name || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_");
}

export function isRegisterFormTxTypeExcluded(name: string): boolean {
  const norm = normalizeRegisterTxTypeName(name);
  if (!norm) return true;
  if (norm === "beginning_balance" || norm === "opening_balance") return true;
  if (norm === "total" || norm === "grand_total") return true;
  if (norm.startsWith("total_for")) return true;
  if (norm === "exchange_gain_or_loss") return true;
  return false;
}

export type RegisterTxTypeOption = { id: number; name: string; kind: string };

export function filterRegisterFormTxTypes<T extends { name: string }>(types: T[]): T[] {
  return types.filter((t) => (t.name || "").trim() && !isRegisterFormTxTypeExcluded(t.name));
}

/** @deprecated Use filterRegisterFormTxTypes */
export function filterManualRegisterTxTypes<T extends { name: string }>(types: T[]): T[] {
  return filterRegisterFormTxTypes(types);
}
