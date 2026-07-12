import api from "../api";
import axios from "axios";
import { apiData } from "../envelope";
import { getApiErrorMessage } from "./apiErrors";
import { buildExportFilename } from "./reportDatePresets";
import { downloadBlob } from "./utils";

export type ReportDatePreset =
  | "today"
  | "this_week"
  | "this_month"
  | "last_month"
  | "this_quarter"
  | "last_quarter"
  | "this_year"
  | "this_year_to_date"
  | "last_year"
  | "all_dates"
  | "custom";

export type ReportColumnDef = {
  id: string;
  label: string;
  default_visible?: boolean;
  sortable?: boolean;
  align?: "left" | "right" | "center";
};

export type ReportFilterDef = {
  id: string;
  label: string;
  type: "boolean" | "text";
  default?: boolean;
};

export type ReportCatalogItem = {
  id: string;
  title: string;
  description?: string;
  category?: string;
  category_label?: string;
  featured?: boolean;
  available?: boolean;
  render_mode?: "hierarchy" | "table";
  uses_as_of_date?: boolean;
  columns: ReportColumnDef[];
  default_columns?: string[];
  date_presets: ReportDatePreset[];
  filters?: ReportFilterDef[];
  supports_account_filter?: boolean;
  supports_pagination?: boolean;
  supports_sort?: boolean;
};

export type NumberFormatOptions = {
  divide_by_1000?: boolean;
  round_whole?: boolean;
  negative_red?: boolean;
};

/** Money column ids shared by report tables and backend number_format. */
export const REPORT_MONEY_COLUMN_IDS = new Set([
  "balance",
  "amount",
  "debit",
  "credit",
  "open_balance",
  "income",
  "costs",
  "profit",
  "profit_margin_pct",
  "budget_amount",
  "actual_costs",
  "remaining_budget",
  "starting_balance",
  "register_delta",
  "total_balance",
  "current",
  "1_30",
  "31_60",
  "61_90",
  "91_and_over",
]);

/** Account identity columns that link to register when account_id is present. */
export const REPORT_ACCOUNT_LINK_COLUMN_IDS = new Set([
  "account_code",
  "account_name",
  "code",
  "name",
  "label",
]);

export function isReportMoneyColumn(columnId: string): boolean {
  return REPORT_MONEY_COLUMN_IDS.has(columnId);
}

export function isReportAccountLinkColumn(columnId: string): boolean {
  return REPORT_ACCOUNT_LINK_COLUMN_IDS.has(columnId);
}

export type ReportRunParams = {
  report_id: string;
  preset?: ReportDatePreset;
  from_date?: string;
  to_date?: string;
  columns?: string[];
  filters?: Record<string, unknown>;
  number_format?: NumberFormatOptions;
  page?: number;
  limit?: number;
  account_id?: number;
  sort_by?: string;
  sort_dir?: "asc" | "desc";
  export_all?: boolean;
  collapsed_row_keys?: string[];
};

export type ReportResultRow = Record<string, string | number | null> & {
  row_type?: "section_header" | "group_header" | "detail" | "section_total" | "grand_total" | string;
  row_key?: string;
  indent_level?: number;
  label?: string;
  section?: string;
  account_type?: string;
  account_id?: number | null;
};

export type ReportResult = {
  meta: {
    company_name: string;
    title: string;
    from_date: string | null;
    to_date: string | null;
    report_id?: string;
    preset?: ReportDatePreset;
    resolved_from_date?: string | null;
    resolved_to_date?: string | null;
    render_mode?: "hierarchy" | "table";
    account?: string;
    zero_activity_note?: string;
    balance_warning?: string;
    company_address_lines?: string[];
    report_basis?: string;
    footer_timestamp?: string;
  };
  columns: ReportColumnDef[];
  rows: ReportResultRow[];
  totals?: Record<string, string | number | null>;
  count?: number;
  page?: number;
  total_pages?: number;
};

export type ExportFormat = "csv" | "xlsx" | "pdf";

function parseContentDispositionFilename(header: string | undefined): string | null {
  if (!header) return null;
  const starMatch = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (starMatch?.[1]) {
    try {
      return decodeURIComponent(starMatch[1].trim());
    } catch {
      return starMatch[1].trim();
    }
  }
  const match = /filename="?([^";]+)"?/i.exec(header);
  if (!match?.[1]) return null;
  return decodeURIComponent(match[1].replace(/"/g, "").trim());
}

async function parseBlobExportError(data: unknown, fallback: string): Promise<string> {
  if (data instanceof Blob) {
    const text = await data.text();
    try {
      const parsed = JSON.parse(text) as { error?: string | { message?: string }; message?: string };
      const parsedError = typeof parsed.error === "string" ? parsed.error : parsed.error?.message;
      return parsedError || parsed.message || text || fallback;
    } catch {
      return text || fallback;
    }
  }
  if (typeof data === "string" && data) {
    try {
      const parsed = JSON.parse(data) as { error?: string | { message?: string }; message?: string };
      const parsedError = typeof parsed.error === "string" ? parsed.error : parsed.error?.message;
      return parsedError || parsed.message || data;
    } catch {
      return data;
    }
  }
  return fallback;
}

export async function fetchReportCatalog() {
  return apiData<{ company_name: string; reports: ReportCatalogItem[]; presets: ReportDatePreset[] }>(
    await api.get("/api/financial-reports/catalog/"),
  );
}

export async function runReport(body: ReportRunParams) {
  return apiData<ReportResult>(await api.post("/api/financial-reports/run/", body));
}

export async function exportReport(
  body: ReportRunParams,
  format: ExportFormat,
  companyName = "SkyLine Tours",
) {
  try {
    // Use /run/ (same route as preview) — ad blockers often block /export/ and /download/.
    const res = await api.post(
      "/api/financial-reports/run/",
      { ...body, format, export_all: true },
      {
        responseType: "blob",
        validateStatus: (status) => status < 600,
      },
    );
    if (res.status >= 400) {
      throw new Error(await parseBlobExportError(res.data, "Export failed."));
    }
    const serverName = parseContentDispositionFilename(res.headers["content-disposition"] as string | undefined);
    const fromDate = body.from_date ?? undefined;
    const toDate = body.to_date ?? undefined;
    const fallback = buildExportFilename(companyName, body.report_id, fromDate, toDate, format);
    downloadBlob(res.data as Blob, serverName || fallback);
  } catch (err) {
    if (axios.isAxiosError(err) && err.response?.data instanceof Blob) {
      throw new Error(await parseBlobExportError(err.response.data, "Export failed."));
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

export const PRESET_LABELS: Record<ReportDatePreset, string> = {
  today: "Today",
  this_week: "This week to date",
  this_month: "This month to date",
  last_month: "Last month",
  this_quarter: "This quarter to date",
  last_quarter: "Last quarter",
  this_year: "This year",
  this_year_to_date: "This year to date",
  last_year: "Last year",
  all_dates: "All dates",
  custom: "Custom dates",
};
