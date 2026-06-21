import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Loader2, Upload } from "lucide-react";
import { toast } from "sonner";

import { Button, Modal } from "../ui";
import { createGlImportRun, fetchGlImportRunStatus, type GlImportMode } from "../../lib/glImport";

type Props = {
  open: boolean;
  onClose: () => void;
  organizationId: number;
  canUseMigrationMode: boolean;
};

const FIVE_MB = 5 * 1024 * 1024;

export function GlAllAccountsImportModal({ open, onClose, organizationId, canUseMigrationMode }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [mode, setMode] = useState<GlImportMode>("incremental");
  const [runId, setRunId] = useState<number | null>(null);

  const submitMutation = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error("Please choose a workbook first.");
      const runNow = file.size <= FIVE_MB;
      return createGlImportRun({
        file,
        mode,
        organizationId,
        runNow,
      });
    },
    onSuccess: (data) => {
      setRunId(data.run_id);
      if (data.subprocess_spawned) {
        toast.success("Small file import started in subprocess.");
      } else {
        toast.success("Run created. Copy the CLI command to execute.");
      }
    },
    onError: (err) => toast.error(err instanceof Error ? err.message : "Failed to create import run."),
  });

  const statusQuery = useQuery({
    queryKey: ["gl-import-run-status", runId, organizationId],
    queryFn: () => fetchGlImportRunStatus(runId!, organizationId),
    enabled: runId != null,
    refetchInterval: (query) => {
      const status = query.state.data?.status ?? "";
      return status === "running" || status === "pending" ? 3000 : false;
    },
  });

  const cliCommand = useMemo(() => submitMutation.data?.cli_command ?? "", [submitMutation.data]);

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Import GL All Accounts"
      description="Upload one General Ledger workbook and run the same CLI-backed pipeline."
      maxWidthClass="max-w-2xl"
    >
      <div className="space-y-4 p-4">
        <label className="flex flex-col gap-1 text-sm">
          <span>Workbook file</span>
          <input
            type="file"
            accept=".xlsx"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="rounded border border-slate-300 px-3 py-2"
          />
        </label>

        <label className="flex flex-col gap-1 text-sm">
          <span>Mode</span>
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value as GlImportMode)}
            className="rounded border border-slate-300 px-3 py-2"
          >
            {canUseMigrationMode ? <option value="initial_migration">Initial migration</option> : null}
            <option value="incremental">Incremental</option>
          </select>
        </label>

        {file && file.size > FIVE_MB ? (
          <p className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            File is larger than 5MB. UI will create a run and show CLI command; execute command manually.
          </p>
        ) : null}

        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Close
          </Button>
          <Button type="button" onClick={() => submitMutation.mutate()} disabled={submitMutation.isPending}>
            {submitMutation.isPending ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Upload className="mr-2 h-4 w-4" />}
            Create import run
          </Button>
        </div>

        {cliCommand ? (
          <div className="rounded border border-slate-200 bg-slate-50 p-3 text-xs">
            <p className="mb-1 font-semibold">CLI command</p>
            <code className="break-all">{cliCommand}</code>
          </div>
        ) : null}

        {statusQuery.data ? (
          <div className="rounded border border-sky-200 bg-sky-50 p-3 text-sm text-sky-950">
            <p>
              Run #{statusQuery.data.run_id} status: <strong>{statusQuery.data.status}</strong>
            </p>
            {statusQuery.data.summary?.register_rows ? (
              <p className="mt-1 text-xs">Register rows: {String(statusQuery.data.summary.register_rows)}</p>
            ) : null}
          </div>
        ) : null}
      </div>
    </Modal>
  );
}
