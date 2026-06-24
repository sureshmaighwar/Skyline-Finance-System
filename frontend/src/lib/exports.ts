import api from "../api";
import { downloadBlob } from "./utils";
import { deskTodayIso } from "./expenses";
import { getApiErrorMessage } from "./apiErrors";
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
  const query = qs({ ...params, format });
  try {
    const res = await api.get(`/api/${resource}/export${query}`, {
      responseType: "blob",
      validateStatus: (status) => status < 500,
    });
    if (res.status >= 400) {
      const text = await (res.data as Blob).text();
      try {
        const parsed = JSON.parse(text) as { error?: { message?: string }; message?: string };
        throw new Error(parsed.error?.message || parsed.message || "Export failed.");
      } catch (err) {
        if (err instanceof Error && err.message !== "Export failed.") throw err;
        throw new Error(text || "Export failed.");
      }
    }
    downloadBlob(res.data as Blob, `${prefix}-${today}.${format}`);
  } catch (err) {
    throw new Error(getApiErrorMessage(err, "Export failed."));
  }
}
