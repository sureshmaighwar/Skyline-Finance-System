import type { NumberFormatOptions, ReportCatalogItem } from "./reports";

export type ReportColumnPrefs = {
  columns: string[];
  numberFormat: NumberFormatOptions;
};

const STORAGE_PREFIX = "skyline_report_prefs_";

export function loadReportPrefs(reportId: string): ReportColumnPrefs | null {
  try {
    const raw = localStorage.getItem(`${STORAGE_PREFIX}${reportId}`);
    if (!raw) return null;
    return JSON.parse(raw) as ReportColumnPrefs;
  } catch {
    return null;
  }
}

export function saveReportPrefs(reportId: string, prefs: ReportColumnPrefs): void {
  localStorage.setItem(`${STORAGE_PREFIX}${reportId}`, JSON.stringify(prefs));
}

export function mergeColumnPrefs(
  reportId: string,
  defaultColumns: string[],
  catalogColumnIds: string[],
): string[] {
  const saved = loadReportPrefs(reportId);
  if (!saved?.columns?.length) return defaultColumns;
  const allowed = new Set(catalogColumnIds);
  const merged = saved.columns.filter((id) => allowed.has(id));
  return merged.length ? merged : defaultColumns;
}

/** Columns to send to the run/export API (prefs or catalog defaults). */
export function resolveEffectiveColumns(
  catalogItem: Pick<ReportCatalogItem, "columns" | "default_columns"> | undefined,
  selectedColumns: string[],
): string[] {
  if (!catalogItem) return [];
  if (selectedColumns.length > 0) return selectedColumns;
  const catalogIds = catalogItem.columns.map((column) => column.id);
  if (catalogItem.default_columns?.length) return catalogItem.default_columns;
  return catalogIds;
}
