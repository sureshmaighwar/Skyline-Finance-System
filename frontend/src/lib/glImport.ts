import api from "../api";
import { apiData } from "../envelope";

export type GlImportMode = "initial_migration" | "incremental";

export type GlImportRunResponse = {
  run_id: number;
  status: string;
  mode?: GlImportMode;
  organization_id?: number;
  cli_command: string;
  subprocess_spawned?: boolean;
  auto_started?: boolean;
  file_size_bytes?: number;
};

export type GlImportRunStatus = {
  run_id: number;
  organization_id: number;
  mode: GlImportMode;
  status: string;
  summary: Record<string, unknown>;
  checkpoint: Record<string, unknown>;
  source_file_hash: string;
  source_file_name: string;
  created_at?: string;
  started_at: string | null;
  completed_at: string | null;
  audit_events?: Array<{
    id: number;
    event_type: string;
    severity?: string;
    message: string;
    payload: Record<string, unknown>;
    created_at: string;
  }>;
};

export const GL_IMPORT_AUTO_START_MAX_BYTES = 5 * 1024 * 1024;

export function shouldAutoStartGlImport(fileSizeBytes: number): boolean {
  return fileSizeBytes <= GL_IMPORT_AUTO_START_MAX_BYTES;
}

export async function createGlImportRun(params: {
  file: File;
  organizationId: number;
  mode: GlImportMode;
  runNow?: boolean;
}): Promise<GlImportRunResponse> {
  const form = new FormData();
  form.append("file", params.file);
  form.append("organization_id", String(params.organizationId));
  form.append("mode", params.mode);
  if (params.runNow) form.append("run_now", "true");
  const res = await api.post("/api/imports/gl-all-accounts/", form, {
    headers: { "Content-Type": "multipart/form-data" },
    timeout: 60_000,
  });
  return apiData(res);
}

export async function fetchGlImportRunStatus(runId: number, organizationId: number): Promise<GlImportRunStatus> {
  const res = await api.get(`/api/imports/gl-all-accounts/${runId}/`, {
    params: { organization_id: organizationId },
  });
  return apiData(res);
}
