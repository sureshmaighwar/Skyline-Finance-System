import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, Download, Loader2 } from "lucide-react";
import { toast } from "sonner";
import * as XLSX from "xlsx";

import { Button, Modal } from "../ui";
import { ImportDropzone } from "./ImportDropzone";
import { ImportPreviewTable } from "./ImportPreviewTable";
import {
  commitImport,
  countQbCsvDataRows,
  downloadImportErrorsCsv,
  downloadImportTemplate,
  ENTITY_IMPORT_GUIDES,
  IMPORT_ENTITY_LABELS,
  parseImportMismatch,
  previewImport,
  type ImportCommitResponse,
  type ImportEntity,
  type ImportMismatchDetails,
  type ImportOptions,
  type ImportPreviewResponse,
} from "../../lib/imports";
import { getApiErrorMessage } from "../../lib/apiErrors";

type Step = "upload" | "map" | "preview" | "results";
type PreviewRowFilter = "all" | "errors";

type BulkImportModalProps = {
  open: boolean;
  onClose: () => void;
  entity: ImportEntity;
  bankAccountId?: number;
  onComplete?: () => void;
  onImportSuccess?: (result: ImportCommitResponse) => void;
  onSwitchEntity?: (entity: ImportEntity) => void;
};

function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

function defaultImportOptions(entity: ImportEntity): ImportOptions {
  return {
    update_existing: true,
    skip_duplicates: true,
    import_inactive: false,
    import_balances: entity === "chart_of_accounts" || entity === "suppliers",
  };
}

export function BulkImportModal({
  open,
  onClose,
  entity,
  bankAccountId,
  onComplete,
  onImportSuccess,
  onSwitchEntity,
}: BulkImportModalProps) {
  const [step, setStep] = useState<Step>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [fileBytes, setFileBytes] = useState<ArrayBuffer | null>(null);
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [columnMapping, setColumnMapping] = useState<Record<string, string | null>>({});
  const [options, setOptions] = useState<ImportOptions>(() => defaultImportOptions(entity));
  const [result, setResult] = useState<ImportCommitResponse | null>(null);
  const [rowCount, setRowCount] = useState<number | null>(null);
  const [guideOpen, setGuideOpen] = useState(true);
  const [mismatch, setMismatch] = useState<ImportMismatchDetails | null>(null);
  const [mismatchMessage, setMismatchMessage] = useState("");
  const [previewRowFilter, setPreviewRowFilter] = useState<PreviewRowFilter>("all");

  const label = IMPORT_ENTITY_LABELS[entity];
  const guide = ENTITY_IMPORT_GUIDES[entity];

  useEffect(() => {
    setOptions(defaultImportOptions(entity));
  }, [entity]);

  const uploadFile = (): File | null => {
    if (!file || !fileBytes) return null;
    return new File([fileBytes], file.name, { type: file.type });
  };

  const reset = () => {
    setStep("upload");
    setFile(null);
    setFileBytes(null);
    setPreview(null);
    setColumnMapping({});
    setResult(null);
    setRowCount(null);
    setMismatch(null);
    setMismatchMessage("");
    setPreviewRowFilter("all");
    setOptions(defaultImportOptions(entity));
  };

  const handleImportError = (err: unknown) => {
    const parsed = parseImportMismatch(err);
    if (parsed.mismatch) {
      setMismatch(parsed.mismatch);
      setMismatchMessage(parsed.message);
      return;
    }
    toast.error(parsed.message);
  };

  const handleFileSelected = async (next: File | null) => {
    setFile(next);
    setFileBytes(null);
    setMismatch(null);
    setMismatchMessage("");
    if (!next) {
      setRowCount(null);
      return;
    }
    try {
      const ext = next.name.split(".").pop()?.toLowerCase() ?? "";
      const buffer = await next.arrayBuffer();
      setFileBytes(buffer);
      if (ext === "csv") {
        const text = new TextDecoder().decode(buffer);
        setRowCount(countQbCsvDataRows(text));
        return;
      }
      const workbook = XLSX.read(buffer, { type: "array" });
      const sheet = workbook.Sheets[workbook.SheetNames[0]];
      const rows = XLSX.utils.sheet_to_json<string[]>(sheet, { header: 1, defval: "" }) as string[][];
      const nonEmpty = rows.filter((row) => row.some((cell) => String(cell).trim()));
      setRowCount(Math.max(nonEmpty.length - 1, 0));
    } catch {
      setRowCount(null);
    }
  };

  const handleClose = () => {
    reset();
    onClose();
  };

  const importOptions = useMemo<ImportOptions>(
    () => ({
      ...options,
      ...(bankAccountId != null && Number.isFinite(bankAccountId) ? { bank_account_id: bankAccountId } : {}),
    }),
    [options, bankAccountId],
  );

  const previewMutation = useMutation({
    mutationFn: async () => {
      const upload = uploadFile();
      if (!upload) throw new Error("Choose a file first.");
      return previewImport(entity, upload, columnMapping, importOptions);
    },
    onSuccess: (data) => {
      setPreview(data);
      setColumnMapping(data.column_mapping || data.suggested_mapping || {});
      if (data.missing_accounts?.length) {
        toast.warning(`Missing ${data.missing_accounts.length} account(s). Import Chart of Accounts first.`);
      }
      if (data.missing_currencies?.length) {
        toast.warning(`Add missing currencies in Dropdown Setup: ${data.missing_currencies.join(", ")}`);
      }
      setPreviewRowFilter((data.summary?.error ?? 0) > 0 ? "errors" : "all");
      setStep("preview");
    },
    onError: handleImportError,
  });

  const commitMutation = useMutation({
    mutationFn: async () => {
      if (!preview?.preview_token) throw new Error("Preview expired. Upload again.");
      return commitImport(preview.preview_token, importOptions, newIdempotencyKey());
    },
    onSuccess: (data) => {
      setResult(data);
      setStep("results");
      toast.success("Import completed.");
      onComplete?.();
      onImportSuccess?.(data);
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Import failed.")),
  });

  const headerOptions = useMemo(() => preview?.headers ?? [], [preview?.headers]);

  const displayedPreviewRows = useMemo(() => {
    if (!preview) return [];
    if (previewRowFilter === "errors") {
      if (preview.error_rows?.length) return preview.error_rows;
      return preview.rows.filter((row) => row.action === "error" || (row.errors?.length ?? 0) > 0);
    }
    return preview.rows;
  }, [preview, previewRowFilter]);

  const errorRowCount = preview?.error_rows?.length ?? preview?.summary?.error ?? 0;

  const handleUploadContinue = async () => {
    const upload = uploadFile();
    if (!upload) {
      toast.error("Choose a file to continue.");
      return;
    }
    try {
      const initial = await previewImport(entity, upload, undefined, importOptions);
      setColumnMapping(initial.column_mapping || initial.suggested_mapping || {});
      setPreview(initial);
      setMismatch(null);
      setStep("map");
    } catch (err) {
      handleImportError(err);
    }
  };

  const handleSwitchEntity = () => {
    if (!mismatch?.suggested_entity || !onSwitchEntity) return;
    setMismatch(null);
    setMismatchMessage("");
    setPreview(null);
    setColumnMapping({});
    setStep("upload");
    onSwitchEntity(mismatch.suggested_entity);
  };

  const summary = preview?.summary ?? {};

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title={`Import ${label}`}
      description="Upload a QuickBooks export, map columns, preview rows, then confirm."
      maxWidthClass="max-w-4xl"
    >
      <div className="space-y-5 px-4 pb-5 sm:px-6 sm:pb-6">
        <div className="flex flex-wrap items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          {(["upload", "map", "preview", "results"] as Step[]).map((item, idx) => (
            <span key={item} className={step === item ? "text-sky-700" : ""}>
              {idx + 1}. {item}
              {idx < 3 ? " →" : ""}
            </span>
          ))}
        </div>

        <div className="rounded-lg border border-sky-100 bg-sky-50/60">
          <button
            type="button"
            className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-semibold text-sky-900"
            onClick={() => setGuideOpen((v) => !v)}
          >
            How to export from QuickBooks
            {guideOpen ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          </button>
          {guideOpen ? (
            <div className="space-y-2 border-t border-sky-100 px-4 pb-4 pt-2 text-sm text-slate-700">
              <p>
                <span className="font-medium">Export:</span> {guide.qbExport}
              </p>
              <p>
                <span className="font-medium">Expected file:</span> {guide.expectedFile}
              </p>
              <p className="text-xs text-slate-500">
                Import order: (1) Currencies → (2) Chart of Accounts → (3) Account History → (4) Suppliers → (5) Documents.
              </p>
            </div>
          ) : null}
        </div>

        {mismatch ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
            <p className="font-semibold">Wrong file type for this import</p>
            <p className="mt-1">{mismatchMessage}</p>
            {mismatch.suggested_entity && onSwitchEntity ? (
              <Button type="button" className="mt-3" onClick={handleSwitchEntity}>
                Switch to {IMPORT_ENTITY_LABELS[mismatch.suggested_entity]}
              </Button>
            ) : null}
          </div>
        ) : null}

        {step === "upload" ? (
          <>
            <ImportDropzone file={file} onFile={(next) => void handleFileSelected(next)} disabled={previewMutation.isPending} />
            {file && rowCount !== null ? <p className="text-sm text-slate-600">Detected approximately {rowCount} data row(s).</p> : null}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <button
                type="button"
                className="inline-flex items-center gap-1 text-sm text-sky-700 hover:underline"
                onClick={() => void downloadImportTemplate(entity).catch((err) => toast.error(err instanceof Error ? err.message : "Download failed."))}
              >
                <Download className="h-4 w-4" />
                Download template
              </button>
              <Button type="button" onClick={() => void handleUploadContinue()}>
                Continue
              </Button>
            </div>
          </>
        ) : null}

        {step === "map" ? (
          <>
            <p className="text-sm text-slate-600">
              Map QuickBooks columns to system fields for {file?.name}.
              {preview?.detected_export_label ? (
                <span className="ml-2 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700">
                  Detected: {preview.detected_export_label}
                </span>
              ) : null}
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              {(preview?.system_fields ?? []).map((field) => (
                <label key={field.key} className="text-sm">
                  <span className="mb-1 block font-medium text-slate-700">
                    {field.label}
                    {field.required ? " *" : ""}
                  </span>
                  <select
                    className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                    value={columnMapping[field.key] ?? ""}
                    onChange={(event) =>
                      setColumnMapping((prev) => ({
                        ...prev,
                        [field.key]: event.target.value || null,
                      }))
                    }
                  >
                    <option value="">— Not mapped —</option>
                    {headerOptions.map((header) => (
                      <option key={header} value={header}>
                        {header}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="secondary" onClick={() => setStep("upload")}>
                Back
              </Button>
              <Button type="button" onClick={() => previewMutation.mutate()} disabled={previewMutation.isPending}>
                {previewMutation.isPending ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
                Preview import
              </Button>
            </div>
          </>
        ) : null}

        {step === "preview" && preview ? (
          <>
            {preview.missing_currencies?.length ? (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
                <p className="font-semibold">Missing currencies in Skyline</p>
                <p className="mt-1">
                  Add these codes in{" "}
                  <Link to="/dashboard/accounting-team/dropdown-setup" className="font-medium text-amber-900 underline">
                    Dropdown Setup → Currencies
                  </Link>{" "}
                  before confirming (must match QuickBooks Account List Currency column):{" "}
                  <span className="font-mono">{preview.missing_currencies.join(", ")}</span>
                </p>
              </div>
            ) : null}
            {preview.missing_accounts?.length ? (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
                <p className="font-semibold">Missing accounts in Chart of Accounts</p>
                <p className="mt-1">
                  Import the QuickBooks{" "}
                  <Link to="/dashboard/accounting-team/chart-of-accounts" className="font-medium text-amber-900 underline">
                    Account List (Chart of Accounts)
                  </Link>{" "}
                  first, then re-run Account History import. Unmatched sections:
                </p>
                <ul className="mt-2 list-disc pl-5 font-mono text-xs">
                  {preview.missing_accounts.slice(0, 12).map((name) => (
                    <li key={name}>{name}</li>
                  ))}
                  {preview.missing_accounts.length > 12 ? (
                    <li>…and {preview.missing_accounts.length - 12} more</li>
                  ) : null}
                </ul>
              </div>
            ) : null}
            <div className="grid gap-2 rounded-lg bg-slate-50 p-4 text-sm sm:grid-cols-4">
              <div>Create: {summary.create ?? 0}</div>
              <div>Update: {summary.update ?? 0}</div>
              <div>Skip: {summary.skip ?? 0}</div>
              <div>Errors: {summary.error ?? 0}</div>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {entity !== "account_history" ? (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={options.update_existing !== false}
                    onChange={(event) => setOptions((prev) => ({ ...prev, update_existing: event.target.checked }))}
                  />
                  Update existing records
                </label>
              ) : null}
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={options.skip_duplicates !== false}
                  onChange={(event) => setOptions((prev) => ({ ...prev, skip_duplicates: event.target.checked }))}
                />
                Skip duplicates
              </label>
              {entity !== "account_history" ? (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={Boolean(options.import_inactive)}
                    onChange={(event) => setOptions((prev) => ({ ...prev, import_inactive: event.target.checked }))}
                  />
                  Import inactive/deleted rows
                </label>
              ) : null}
              {entity === "chart_of_accounts" ? (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={options.import_balances !== false}
                    onChange={(event) => setOptions((prev) => ({ ...prev, import_balances: event.target.checked }))}
                  />
                  Import Total balance as opening balance
                </label>
              ) : null}
              {entity === "suppliers" ? (
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={options.import_balances !== false}
                    onChange={(event) => setOptions((prev) => ({ ...prev, import_balances: event.target.checked }))}
                  />
                  Import Open Balance as opening bills
                </label>
              ) : null}
            </div>
            {errorRowCount > 0 ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm text-slate-600">Preview rows:</span>
                <Button
                  type="button"
                  variant={previewRowFilter === "all" ? "primary" : "secondary"}
                  className="h-8 px-3 text-xs"
                  onClick={() => setPreviewRowFilter("all")}
                >
                  All ({preview.total_rows})
                </Button>
                <Button
                  type="button"
                  variant={previewRowFilter === "errors" ? "primary" : "secondary"}
                  className="h-8 px-3 text-xs"
                  onClick={() => setPreviewRowFilter("errors")}
                >
                  Errors only ({errorRowCount})
                </Button>
              </div>
            ) : null}
            <ImportPreviewTable
              rows={displayedPreviewRows}
              totalRows={previewRowFilter === "errors" ? errorRowCount : preview.total_rows}
            />
            <div className="flex justify-end gap-2">
              <Button type="button" variant="secondary" onClick={() => setStep("map")}>
                Back
              </Button>
              <Button type="button" onClick={() => commitMutation.mutate()} disabled={commitMutation.isPending}>
                {commitMutation.isPending ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
                Confirm import
              </Button>
            </div>
          </>
        ) : null}

        {step === "results" && result ? (
          <>
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
              <p className="font-semibold">Import finished</p>
              <p className="mt-1">
                Created {result.created ?? 0}, updated {result.updated ?? 0}, skipped {result.skipped ?? 0}, errors{" "}
                {result.errors ?? 0}.
              </p>
            </div>
            {result.error_rows?.length ? (
              <>
                <ImportPreviewTable rows={result.error_rows} totalRows={result.error_rows.length} />
                <button
                  type="button"
                  className="inline-flex items-center gap-1 text-sm text-sky-700 hover:underline"
                  onClick={() => downloadImportErrorsCsv(result.error_rows ?? [], `${entity}-import-errors.csv`)}
                >
                  <Download className="h-4 w-4" />
                  Download error CSV
                </button>
              </>
            ) : null}
            <div className="flex justify-end">
              <Button type="button" onClick={handleClose}>
                Close
              </Button>
            </div>
          </>
        ) : null}
      </div>
    </Modal>
  );
}
