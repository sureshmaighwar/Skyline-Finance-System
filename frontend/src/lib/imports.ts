import api from "../api";
import { apiData, apiDataWithMessage } from "../envelope";
import { getApiErrorMessage } from "./apiErrors";
import { downloadBlob } from "./utils";
import axios from "axios";

export type ImportEntity =
  | "chart_of_accounts"
  | "account_history"
  | "suppliers"
  | "supplier_transactions"
  | "projects"
  | "journal_entries"
  | "expenses"
  | "bills"
  | "transfers";

export type ImportSystemField = {
  key: string;
  label: string;
  required?: boolean;
};

export type ImportPreviewRow = Record<string, unknown> & {
  row?: number;
  action?: string;
  skip_reason?: string;
  errors?: string[];
  warnings?: string[];
};

export type ImportPreviewResponse = {
  entity: ImportEntity;
  label: string;
  preview_token: string;
  system_fields: ImportSystemField[];
  suggested_mapping: Record<string, string | null>;
  column_mapping: Record<string, string | null>;
  headers: string[];
  rows: ImportPreviewRow[];
  error_rows?: ImportPreviewRow[];
  total_rows: number;
  summary: Record<string, number>;
  missing_accounts?: string[];
  missing_currencies?: string[];
  detected_export_type?: string;
  detected_export_label?: string;
  export_mismatch?: boolean;
  export_mismatch_message?: string;
  suggested_entity?: ImportEntity;
  balance_reconciliation?: BalanceReconciliationRow[];
  is_general_ledger?: boolean;
  records_only_mode?: boolean;
  register_import_mode?: boolean;
  supplier_import_health?: {
    duplicate_row_count?: number;
    payment_at_risk_count?: number;
    payment_at_risk_note?: string;
    requires_clean_reset?: boolean;
  };
};

export type BalanceReconciliationRow = {
  account_code: string;
  account_name?: string;
  qb_ending_balance: string;
  skyline_ending_balance: string;
  difference: string;
};

export type ImportMismatchDetails = {
  detected_export_type?: string;
  detected_export_label?: string;
  selected_entity?: string;
  suggested_entity?: ImportEntity;
  export_mismatch?: boolean;
};

export type ImportCommitResponse = {
  entity: ImportEntity;
  created?: number;
  updated?: number;
  skipped?: number;
  errors?: number;
  error_rows?: ImportPreviewRow[];
  affected_account_ids?: number[];
  affected_accounts?: { bank_account_id: number; entries_created: number }[];
  balance_reconciliation?: BalanceReconciliationRow[];
  expenses_created?: number;
  expenses?: number;
  bills?: number;
  bill_payments?: number;
  bill_payments_created?: number;
  vendor_credits?: number;
  journals_created?: number;
  invoice_payments_created?: number;
  transfers_created?: number;
  frozen_register_rows?: number;
  coa_balances_unchanged?: boolean;
  commit_stats?: {
    payments_skipped_no_bills?: number;
    payments_skipped_surplus?: number;
    payments_skipped_blank?: number;
    bills_skipped_duplicate?: number;
    credits_applied_amount?: string;
    credits_applied_count?: number;
    deposit_credits_closed?: number;
    purged_register_rows?: number;
    purged_bills?: number;
    purged_bill_payments?: number;
    purged_expenses?: number;
    unapplied_payments?: Array<{
      supplier_id: number;
      supplier_name: string;
      amount: string;
      currency_code: string;
      source_row?: number;
      reason: string;
      orphan?: boolean;
    }>;
    currency_fallback_payments?: number;
    payments_deferred_applied?: number;
    fixable_payment_skips?: number;
  };
  supplier_stats?: Array<{
    supplier_id: number;
    created: number;
    skipped: number;
    skipped_reasons: string[];
  }>;
};

export type ImportOptions = {
  update_existing?: boolean;
  skip_duplicates?: boolean;
  import_inactive?: boolean;
  import_balances?: boolean;
  balance_mode?: "set_from_csv" | "adjust_for_register";
  balance_as_of_date?: string;
  bank_account_id?: number;
  create_linked_documents?: boolean;
  strict_balance_check?: boolean;
  bank_sections_only?: boolean;
  import_ap_sections?: boolean;
  allow_balance_mismatch?: boolean;
  is_general_ledger?: boolean;
  /** When false (default), import creates records but does not move COA balances. */
  update_coa_balances?: boolean;
  /** Suppliers: set reported_open_balance only (no opening AP bills). */
  balance_sync_only?: boolean;
  /** Suppliers: legacy opening-bill path when true. */
  import_opening_bills?: boolean;
};

export async function previewImport(
  entity: ImportEntity,
  file: File,
  columnMapping?: Record<string, string | null>,
  options?: ImportOptions,
): Promise<ImportPreviewResponse> {
  const form = new FormData();
  form.append("file", file);
  form.append("entity", entity);
  if (columnMapping) form.append("column_mapping", JSON.stringify(columnMapping));
  if (options) form.append("options", JSON.stringify(options));
  const res = await api.post(`/api/imports/preview/?entity=${encodeURIComponent(entity)}`, form, {
    headers: { "Content-Type": "multipart/form-data" },
    timeout: 600_000,
  });
  return apiData(res);
}

export async function commitImport(
  previewToken: string,
  options?: ImportOptions,
  idempotencyKey?: string,
): Promise<ImportCommitResponse & { message: string }> {
  const headers: Record<string, string> = {};
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const body: Record<string, unknown> = { preview_token: previewToken, options: options ?? {} };
  if (idempotencyKey) body.idempotency_key = idempotencyKey;
  const { data, message } = apiDataWithMessage<ImportCommitResponse>(
    await api.post("/api/imports/commit/", body, {
      headers,
      timeout: 600_000,
    }),
  );
  return { ...data, message };
}

export async function downloadImportTemplate(entity: ImportEntity, bankAccountId?: number): Promise<void> {
  const qs =
    entity === "account_history" && bankAccountId != null && Number.isFinite(bankAccountId)
      ? `?bank_account_id=${bankAccountId}`
      : "";
  const res = await api.get(`/api/imports/templates/${entity}/${qs}`, { responseType: "blob" });
  downloadBlob(res.data as Blob, `${entity}-import-template.csv`);
}

/** Client-side helper mirroring backend fuzzy header normalization. */
export function normalizeImportHeader(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

export function autoMapColumns(headers: string[], systemFields: ImportSystemField[]): Record<string, string | null> {
  const normalized = new Map(headers.map((h) => [normalizeImportHeader(h), h]));
  const aliases: Record<string, string[]> = {
    number: ["number", "account_number", "no", "code"],
    full_name: ["full_name", "account_full_name", "name"],
    type: ["type", "account_type"],
    detail_type: ["detail_type", "detail"],
    entry_date: ["date"],
    transaction_type: ["transaction_type", "txn_type"],
    amount: ["amount"],
    memo: ["memo_description", "memo", "memo description"],
    display_name: ["vendor", "display_name", "supplier"],
    journal_no: ["journal_no", "journal_number", "no"],
    journal_date: ["journal_date", "date"],
    account_code: ["account_code", "account"],
    payment_date: ["date", "payment_date"],
    payment_account: ["payment_account", "account"],
    transfer_date: ["date", "transfer_date"],
    from_account: ["from_account", "transfer_from"],
    to_account: ["to_account", "transfer_to"],
  };
  const mapping: Record<string, string | null> = {};
  for (const field of systemFields) {
    const candidates = aliases[field.key] ?? [field.key];
    let matched: string | null = null;
    for (const candidate of candidates) {
      if (normalized.has(candidate)) {
        matched = normalized.get(candidate) ?? null;
        break;
      }
    }
    mapping[field.key] = matched;
  }
  return mapping;
}

export const IMPORT_ENTITY_LABELS: Record<ImportEntity, string> = {
  chart_of_accounts: "Chart of Accounts",
  account_history: "Account History",
  suppliers: "Suppliers",
  supplier_transactions: "Supplier transactions",
  projects: "Projects",
  journal_entries: "Journal Entries",
  expenses: "Expenses",
  bills: "Bills",
  transfers: "Transfers",
};

export type ImportGuide = {
  qbExport: string;
  expectedFile: string;
  importOrder?: number;
};

export const ENTITY_IMPORT_GUIDES: Record<ImportEntity, ImportGuide> = {
  chart_of_accounts: {
    qbExport: "QuickBooks → Reports → Account List → Export to CSV (or Lists → Chart of accounts → Export).",
    expectedFile: "Example: SkyLine Tours_Account List.csv with columns Number, Full name, Type, Detail type, Currency, Deleted.",
    importOrder: 2,
  },
  account_history: {
    qbExport:
      "QuickBooks → Reports → General Ledger (All Accounts) → Export to Excel (.xlsx). One workbook replaces the old split CSV account-history imports.",
    expectedFile:
      "General Ledger All Accounts .xlsx with one sheet per account. Use Import GL All Accounts from Chart of Accounts (CLI for large files).",
    importOrder: 5,
  },
  suppliers: {
    qbExport: "QuickBooks → Expenses → Suppliers → Export.",
    expectedFile: "Columns include Vendor, Company, Email, Phone, Currency, Open Balance.",
    importOrder: 4,
  },
  supplier_transactions: {
    qbExport: "QuickBooks → Reports → Transaction List by Supplier → Export to CSV.",
    expectedFile: "Section-per-supplier report with Date, Transaction type, Number, Memo, Account full name, Amount.",
    importOrder: 5,
  },
  projects: {
    qbExport: "QuickBooks Projects export or Projects1–4.xlsx from your DATA folder.",
    expectedFile: "Columns: Project name, Customer, File/unit ref, Status, Start/End dates, Budget.",
    importOrder: 3,
  },
  journal_entries: {
    qbExport: "Use Skyline template or export journal lines with journal_no, journal_date, account_code, debit, credit.",
    expectedFile: "Flat CSV grouped by journal number; debits must equal credits per entry.",
    importOrder: 5,
  },
  expenses: {
    qbExport: "QuickBooks expense/transaction list export with Date, Payment account, Payee, Category, Amount.",
    expectedFile: "Payment account and category must match imported Chart of Accounts codes/names.",
    importOrder: 5,
  },
  bills: {
    qbExport: "QuickBooks bills export with Bill date, Vendor, Account/Category, Amount.",
    expectedFile: "Import suppliers and Chart of Accounts first.",
    importOrder: 5,
  },
  transfers: {
    qbExport: "QuickBooks transfer export with Date, Transfer from, Transfer to, Amount.",
    expectedFile: "Both accounts must exist in Chart of Accounts.",
    importOrder: 5,
  },
};

export const REGISTER_IMPORT_GUIDE: ImportGuide = {
  qbExport:
    "QuickBooks → open the account register → export raw data (Excel/CSV) with Date, Transaction Type, Unit, Memo, Category, Product, Debit, Credit, Amount.",
  expectedFile:
    "Per-account register export such as 11107 Units Rental Revenues-rawdata.xlsx. Columns should match the New entry form on this register page.",
};

export function parseImportMismatch(error: unknown): { message: string; mismatch: ImportMismatchDetails | null } {
  if (axios.isAxiosError(error)) {
    const body = error.response?.data as {
      error?: string;
      message?: string;
      data?: { details?: ImportMismatchDetails };
    };
    const details = body?.data?.details;
    return {
      message: getApiErrorMessage(error, "Preview failed."),
      mismatch: details?.export_mismatch ? details : null,
    };
  }
  return { message: error instanceof Error ? error.message : "Preview failed.", mismatch: null };
}

export function countQbCsvDataRows(text: string): number {
  const looksLikeDate = (value: string) => /^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$/.test(value.trim());
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  let headerIdx = -1;
  for (let i = 0; i < Math.min(lines.length, 20); i++) {
    const norm = lines[i].toLowerCase();
    if (norm.includes("full name") && norm.includes("number") && norm.includes("type")) {
      headerIdx = i;
      break;
    }
    if (norm.includes("date") && norm.includes("transaction type") && norm.includes("amount")) {
      headerIdx = i;
      break;
    }
    if (norm.startsWith("vendor,") || norm.includes(",vendor,")) {
      headerIdx = i;
      break;
    }
  }
  if (headerIdx < 0) return Math.max(lines.length - 1, 0);
  const dataLines = lines.slice(headerIdx + 1).filter((line) => {
    const upper = line.toUpperCase();
    if (upper.startsWith("TOTAL,") || upper.includes("TOTAL FOR") || upper.includes("GMT")) {
      return false;
    }
    const parts = line.split(",");
    const first = (parts[0] ?? "").trim();
    const second = (parts[1] ?? "").trim();
    if (first && !looksLikeDate(first) && !looksLikeDate(second) && !second) {
      return false;
    }
    return true;
  });
  return dataLines.length;
}

export function downloadImportErrorsCsv(rows: ImportPreviewRow[], filename: string): void {
  if (!rows.length) return;
  const keys = Array.from(new Set(rows.flatMap((row) => Object.keys(row).filter((k) => k !== "errors" && k !== "warnings"))));
  const header = [...keys, "errors"].join(",");
  const lines = rows.map((row) =>
    [...keys.map((key) => JSON.stringify(row[key] ?? "")), JSON.stringify((row.errors ?? []).join("; "))].join(","),
  );
  downloadBlob(new Blob([[header, ...lines].join("\n")], { type: "text/csv;charset=utf-8" }), filename);
}