import type { NumberFormatOptions, ReportCatalogItem } from "./reports";

export type ReportColumnPrefs = {
  columns: string[];
  numberFormat: NumberFormatOptions;
};

const STORAGE_PREFIX = "skyline_report_prefs_";

export function normalizeReportColumnId(reportId: string, columnId: string): string {
  if (reportId === "transaction_detail_by_account" && columnId === "source") {
    return "transaction_type";
  }
  return columnId;
}

export function loadReportPrefs(reportId: string): ReportColumnPrefs | null {
  try {
    const raw = localStorage.getItem(`${STORAGE_PREFIX}${reportId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as ReportColumnPrefs;
    return {
      ...parsed,
      columns: (parsed.columns ?? []).map((id) => normalizeReportColumnId(reportId, id)),
    };
  } catch {
    return null;
  }
}

export function saveReportPrefs(reportId: string, prefs: ReportColumnPrefs): void {
  localStorage.setItem(
    `${STORAGE_PREFIX}${reportId}`,
    JSON.stringify({
      ...prefs,
      columns: prefs.columns.map((id) => normalizeReportColumnId(reportId, id)),
    }),
  );
}

export function mergeColumnPrefs(
  reportId: string,
  defaultColumns: string[],
  catalogColumnIds: string[],
): string[] {
  const saved = loadReportPrefs(reportId);
  if (!saved?.columns?.length) return defaultColumns;
  const allowed = new Set(catalogColumnIds);
  const merged = saved.columns.map((id) => normalizeReportColumnId(reportId, id)).filter((id) => allowed.has(id));
  return merged.length ? merged : defaultColumns;
}

/** Columns to send to the run/export API (prefs or catalog defaults). */
export function resolveEffectiveColumns(
  catalogItem: Pick<ReportCatalogItem, "id" | "columns" | "default_columns"> | undefined,
  selectedColumns: string[],
): string[] {
  if (!catalogItem) return [];
  const reportId = catalogItem.id;
  const catalogIds = catalogItem.columns.map((column) => column.id);
  const allowed = new Set(catalogIds);
  if (selectedColumns.length > 0) {
    const normalizedSelected = selectedColumns
      .map((id) => normalizeReportColumnId(reportId, id))
      .filter((id) => allowed.has(id));
    if (normalizedSelected.length > 0) return normalizedSelected;
  }
  if (catalogItem.default_columns?.length) {
    const normalizedDefaults = catalogItem.default_columns
      .map((id) => normalizeReportColumnId(reportId, id))
      .filter((id) => allowed.has(id));
    if (normalizedDefaults.length > 0) return normalizedDefaults;
  }
  return catalogIds;
}
