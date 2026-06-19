import api from "../api";
import { downloadBlob } from "./utils";
import { deskTodayIso } from "./expenses";
import type { ExportFormat } from "../components/export/ExportMenuButton";

function qs(params: Record<string, string | number | undefined | boolean>): string {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "") search.set(k, String(v));
  });
  const q = search.toString();
  return q ? `?${q}` : "";
}

export async function downloadListExport(
  resource: string,
  format: ExportFormat,
  params: Record<string, string | number | undefined | boolean> = {},
  filenamePrefix?: string,
) {
  const prefix = filenamePrefix ?? resource.replace(/-/g, "_");
  const today = deskTodayIso();
  const res = await api.get(`/api/${resource}/export.${format}${qs(params)}`, { responseType: "blob" });
  downloadBlob(res.data as Blob, `${prefix}-${today}.${format}`);
}
