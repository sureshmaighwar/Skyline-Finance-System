import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, Download, Loader2 } from "lucide-react";
import { toast } from "sonner";
import * as XLSX from "xlsx";

import { Button, Modal } from "../ui";
import { ImportDropzone } from "./ImportDropzone";
import { GlImportFunnelBanner, GlMirrorSectionsHelp } from "./GlMirrorSectionsHelp";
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
  REGISTER_IMPORT_GUIDE,
  type ImportCommitResponse,
  type ImportEntity,
  type ImportMismatchDetails,
  type ImportOptions,
  type ImportPreviewResponse,
} from "../../lib/imports";
import { getApiErrorMessage } from "../../lib/apiErrors";

type Step = "upload" | "map" | "preview" | "results";
type PreviewRowFilter = "all" | "create" | "update" | "already_exists" | "errors";

const TRANSACTION_IMPORT_ENTITIES: ImportEntity[] = [
  "account_history",
  "supplier_transactions",
  "journal_entries",
  "expenses",
  "bills",
  "transfers",
];

function showsCoaBalanceToggle(entity: ImportEntity): boolean {
  return TRANSACTION_IMPORT_ENTITIES.includes(entity);
}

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
  const base: ImportOptions = {
    update_existing: true,
    skip_duplicates: true,
    import_inactive: false,
    import_balances: entity === "chart_of_accounts",
    update_coa_balances: false,
  };
  if (entity === "chart_of_accounts") {
    return {
      ...base,
      balance_mode: "set_from_csv",
      balance_as_of_date: new Date().toISOString().slice(0, 10),
    };
  }
  if (TRANSACTION_IMPORT_ENTITIES.includes(entity)) {
    return {
      ...base,
      create_linked_documents: entity === "supplier_transactions",
      ...(entity === "account_history"
        ? {
            strict_balance_check: false,
            bank_sections_only: true,
            import_ap_sections: true,
            allow_balance_mismatch: false,
          }
        : {}),
    };
  }
  return base;
}

function linkedDocumentsHelper(entity: ImportEntity): string {
  switch (entity) {
    case "account_history":
      return "OFF = register rows only on this bank account; ON = route Expenses, Bills, Journals, Transfers to their pages.";
    case "supplier_transactions":
      return "OFF = bills and vendor credits only (AP subledger); ON = bill payments and expenses on respective pages + register.";
    case "expenses":
      return "OFF = Expense records on Expenses page only; ON = expense + bank register posting (balance per COA checkbox).";
    case "bills":
      return "OFF = Bills page only (AP); ON = bill + linked flows where applicable.";
    case "journal_entries":
      return "OFF = Journal entries on Journals page only; ON = posted JE + bank register lines (balance per COA checkbox).";
    case "transfers":
      return "OFF = Transfers page only; ON = transfer + both bank registers (balance per COA checkbox).";
    default:
      return "OFF = local module only; ON = full cross-module routing.";
  }
}

function serializeImportOptions(options: ImportOptions): string {
  return JSON.stringify(options);
}

function isGeneralLedgerFile(file: File | null): boolean {
  return (file?.name ?? "").toLowerCase().includes("general ledger");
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
  const [previewOptionsSnapshot, setPreviewOptionsSnapshot] = useState("");
  const [supplierResetConfirmed, setSupplierResetConfirmed] = useState(false);

  const label = IMPORT_ENTITY_LABELS[entity];
  const registerImportMode =
    entity === "account_history" && bankAccountId != null && Number.isFinite(bankAccountId);
  const guide = registerImportMode ? REGISTER_IMPORT_GUIDE : ENTITY_IMPORT_GUIDES[entity];

  useEffect(() => {
    setOptions(defaultImportOptions(entity));
  }, [entity]);

  useEffect(() => {
    if (entity !== "account_history" || !file || registerImportMode) return;
    const isGl = isGeneralLedgerFile(file);
    setOptions((prev) => ({
      ...prev,
      create_linked_documents: isGl,
      strict_balance_check: isGl && prev.update_coa_balances === true,
      ...(isGl
        ? {
            update_existing: true,
            skip_duplicates: false,
            bank_sections_only: true,
            import_ap_sections: true,
          }
        : {}),
    }));
  }, [entity, file, registerImportMode]);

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
    setPreviewOptionsSnapshot("");
    setSupplierResetConfirmed(false);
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
      ...(registerImportMode
        ? { create_linked_documents: true, update_coa_balances: true }
        : {}),
      ...(entity === "account_history" && !registerImportMode && isGeneralLedgerFile(file)
        ? { is_general_ledger: true }
        : {}),
    }),
    [options, bankAccountId, entity, file, registerImportMode],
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
      setPreviewOptionsSnapshot(serializeImportOptions(importOptions));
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
      if (data.coa_balances_unchanged) {
        const frozen = data.frozen_register_rows ?? 0;
        toast.success(
          frozen > 0
            ? `Import completed. ${data.created ?? 0} records created; COA balances unchanged (${frozen} register rows frozen).`
            : `Import completed. ${data.created ?? 0} records created; COA balances unchanged.`,
        );
      } else {
        toast.success("Import completed.");
      }
      onComplete?.();
      onImportSuccess?.(data);
    },
    onError: (err) => toast.error(getApiErrorMessage(err, "Import failed.")),
  });

  const headerOptions = useMemo(() => preview?.headers ?? [], [preview?.headers]);

  const displayedPreviewRows = useMemo(() => {
    if (!preview) return [];
    const allRows = preview.rows;
    if (previewRowFilter === "errors") {
      if (preview.error_rows?.length) return preview.error_rows;
      return allRows.filter((row) => row.action === "error" || (row.errors?.length ?? 0) > 0);
    }
    if (previewRowFilter === "create") {
      return allRows.filter((row) => (row.action || "create") === "create");
    }
    if (previewRowFilter === "update") {
      return allRows.filter((row) => row.action === "update");
    }
    if (previewRowFilter === "already_exists") {
      return allRows.filter((row) => row.action === "skip" && row.skip_reason === "already_exists");
    }
    return allRows;
  }, [preview, previewRowFilter]);

  const errorRowCount = preview?.error_rows?.length ?? preview?.summary?.error ?? 0;
  const newRowCount = preview?.summary?.create ?? 0;
  const updateRowCount = preview?.summary?.update ?? 0;
  const alreadyExistsCount = preview?.summary?.already_exists ?? 0;
  const beginningBalanceCount = preview?.summary?.beginning_balance_rows ?? 0;
  const skipOtherCount = preview?.summary?.skip_other ?? Math.max(0, (preview?.summary?.skip ?? 0) - alreadyExistsCount);
  const glFileRowsLoaded = preview?.summary?.file_rows_loaded ?? 0;
  const glParsedTransactionRows = preview?.summary?.parsed_transaction_rows ?? 0;
  const glSkippedNonBank = preview?.summary?.skipped_non_bank_sections ?? 0;
  const glBankSectionsOnly = options.bank_sections_only !== false;
  const recordsOnlyMode =
    options.update_coa_balances !== true || preview?.records_only_mode === true;
  const isGlAccountHistory =
    !registerImportMode &&
    entity === "account_history" &&
    (preview?.is_general_ledger || isGeneralLedgerFile(file));
  const showGlSectionHelp =
    !registerImportMode && (isGlAccountHistory || (entity === "account_history" && isGeneralLedgerFile(file)));
  const previewStale =
    step === "preview" &&
    previewOptionsSnapshot !== "" &&
    previewOptionsSnapshot !== serializeImportOptions(importOptions);
  const supplierImportHealth = preview?.supplier_import_health;
  const supplierRequiresReset =
    entity === "supplier_transactions" && supplierImportHealth?.requires_clean_reset === true;
  const supplierCommitBlocked = supplierRequiresReset && !supplierResetConfirmed;

  const renderTransactionImportOptions = () => {
    if (registerImportMode) {
      return (
        <p className="rounded-lg border border-slate-200 bg-slate-50/80 p-4 text-sm text-slate-600">
          Register import treats every file row as new data: it creates a new transaction and its linked document
          (Expense, Bill, Transfer, Invoice, Payment) on the matching page, and posts to this account&apos;s register
          so the Chart of Accounts balance updates live. There is <strong>no</strong> duplicate check against the
          ledger (GL) transactions. Only an exact re-import of the same row (all columns identical to a row already
          imported here) is skipped.
        </p>
      );
    }
    return (
    <div className="grid gap-2 rounded-lg border border-slate-200 bg-slate-50/80 p-4 sm:grid-cols-2">
      {TRANSACTION_IMPORT_ENTITIES.includes(entity) ? (
        <label className="flex flex-col gap-1 text-sm sm:col-span-2">
          <span className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={options.create_linked_documents === true}
              onChange={(event) =>
                setOptions((prev) => ({ ...prev, create_linked_documents: event.target.checked }))
              }
            />
            Create linked documents
          </span>
          <span className="text-xs text-slate-500">{linkedDocumentsHelper(entity)}</span>
        </label>
      ) : null}
      {showsCoaBalanceToggle(entity) ? (
        <label className="flex flex-col gap-1 text-sm sm:col-span-2">
          <span className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={options.update_coa_balances === true}
              onChange={(event) => {
                const checked = event.target.checked;
                setOptions((prev) => ({
                  ...prev,
                  update_coa_balances: checked,
                  ...(checked ? {} : { strict_balance_check: false }),
                }));
              }}
            />
            Update Chart of Accounts balances
          </span>
          <span className="text-xs text-slate-500">
            OFF = balances unchanged; ON = import posts to account balances.
          </span>
        </label>
      ) : null}
      {showGlSectionHelp ? (
        <>
          <label className="flex flex-col gap-1 text-sm sm:col-span-2">
            <span className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={glBankSectionsOnly}
                onChange={(event) =>
                  setOptions((prev) => ({ ...prev, bank_sections_only: event.target.checked }))
                }
              />
              Import bank/cash register sections only (recommended)
            </span>
            <span className="text-xs text-slate-500">
              QuickBooks lists the same payment twice in the file — bank side + expense/AP side. ON = each payment once.
            </span>
          </label>
          <div className="sm:col-span-2">
            <GlMirrorSectionsHelp
              fileLineCount={rowCount}
              fileRowsLoaded={glFileRowsLoaded}
              parsedTransactionRows={glParsedTransactionRows}
              willImportRows={preview?.total_rows ?? 0}
              skippedNonBank={glSkippedNonBank}
              bankSectionsOnly={glBankSectionsOnly}
              createLinkedDocuments={options.create_linked_documents === true}
              showCounts={Boolean(preview && (step === "preview" || step === "map"))}
            />
          </div>
          <label
            className="flex items-center gap-2 text-sm"
            title={recordsOnlyMode ? "Disabled in records-only mode" : undefined}
          >
            <input
              type="checkbox"
              checked={options.strict_balance_check === true && !recordsOnlyMode}
              disabled={recordsOnlyMode}
              onChange={(event) =>
                setOptions((prev) => ({ ...prev, strict_balance_check: event.target.checked }))
              }
            />
            Strict balance check (QB Balance column)
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={options.update_existing !== false}
                onChange={(event) =>
                  setOptions((prev) => ({ ...prev, update_existing: event.target.checked }))
                }
              />
              Update exact matches (upsert)
            </span>
            <span className="text-xs text-slate-500">
              ON = re-import updates memo/register text when the full row fingerprint matches; otherwise creates new rows.
            </span>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={options.skip_duplicates === true}
              onChange={(event) =>
                setOptions((prev) => ({ ...prev, skip_duplicates: event.target.checked }))
              }
            />
            Skip duplicates (legacy — off for GL migration)
          </label>
        </>
      ) : null}
    </div>
    );
  };

  useEffect(() => {
    if (step !== "preview" || !previewStale || previewMutation.isPending) return;
    const timer = window.setTimeout(() => {
      previewMutation.mutate();
    }, 350);
    return () => window.clearTimeout(timer);
  }, [step, previewStale, importOptions, previewMutation.isPending]);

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
      title={`Import ${registerImportMode ? "register" : label}`}
      description={
        registerImportMode
          ? "Upload QuickBooks register rawdata for this account, map columns to the manual entry form, then confirm."
          : "Upload a QuickBooks export, map columns, preview rows, then confirm."
      }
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
                {registerImportMode
                  ? "Rows import as manual register entries on this account. Category defaults to this account when empty."
                  : "Import order: (1) Currencies (manual) → (2) Chart of Accounts (reference balances) → (3) Projects → (4) Suppliers (reference balances) → (5) GL All Accounts workbook (live register + documents)."}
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
                onClick={() =>
                  void downloadImportTemplate(entity, registerImportMode ? bankAccountId : undefined).catch((err) =>
                    toast.error(err instanceof Error ? err.message : "Download failed."),
                  )
                }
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
            {TRANSACTION_IMPORT_ENTITIES.includes(entity) ? renderTransactionImportOptions() : null}
            {(entity === "chart_of_accounts" || entity === "suppliers") && (
              <div className="grid gap-2 rounded-lg border border-slate-200 bg-slate-50/80 p-4 sm:grid-cols-2">
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={options.update_existing !== false}
                    onChange={(event) =>
                      setOptions((prev) => ({ ...prev, update_existing: event.target.checked }))
                    }
                  />
                  Update existing records
                </label>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={options.skip_duplicates !== false}
                    onChange={(event) =>
                      setOptions((prev) => ({ ...prev, skip_duplicates: event.target.checked }))
                    }
                  />
                  Skip duplicates
                </label>
                {entity === "chart_of_accounts" ? (
                  <>
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={options.import_balances !== false}
                        onChange={(event) =>
                          setOptions((prev) => ({ ...prev, import_balances: event.target.checked }))
                        }
                      />
                      Import Total balance as QuickBooks reference
                    </label>
                    <p className="text-xs text-slate-500 sm:col-span-2">
                      Reference balance is stored for reconciliation. Live starting balance stays 0 until GL All Accounts
                      import posts register rows.
                    </p>
                    <label className="flex flex-col gap-1 text-sm sm:col-span-2">
                      <span>Balance as-of date (optional metadata)</span>
                      <input
                        type="date"
                        className="rounded border border-slate-300 px-2 py-1"
                        value={options.balance_as_of_date ?? ""}
                        onChange={(event) =>
                          setOptions((prev) => ({ ...prev, balance_as_of_date: event.target.value }))
                        }
                      />
                    </label>
                  </>
                ) : null}
                {entity === "suppliers" ? (
                  <>
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={options.import_balances !== false}
                        onChange={(event) =>
                          setOptions((prev) => ({ ...prev, import_balances: event.target.checked }))
                        }
                      />
                      Import Open Balance as QuickBooks reference
                    </label>
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={options.import_opening_bills === true}
                        onChange={(event) =>
                          setOptions((prev) => ({ ...prev, import_opening_bills: event.target.checked }))
                        }
                      />
                      Also create opening AP bills (legacy — GL import preferred)
                    </label>
                  </>
                ) : null}
              </div>
            )}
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
            {recordsOnlyMode && showsCoaBalanceToggle(entity) ? (
              <div className="rounded-lg border border-sky-200 bg-sky-50 p-4 text-sm text-sky-950">
                <p className="font-semibold">Records-only mode</p>
                <p className="mt-1 text-slate-700">
                  Chart of Accounts balances will not change. Transactions and register rows are created for history
                  and drill-down; check &quot;Update Chart of Accounts balances&quot; only if you want this import to
                  post to account balances.
                </p>
              </div>
            ) : null}
            {entity === "account_history" && isGlAccountHistory ? (
              <GlImportFunnelBanner
                fileLineCount={rowCount}
                fileRowsLoaded={glFileRowsLoaded}
                parsedTransactionRows={glParsedTransactionRows}
                willImportRows={preview?.total_rows ?? 0}
                skippedNonBank={glSkippedNonBank}
                bankSectionsOnly={glBankSectionsOnly}
                createLinkedDocuments={options.create_linked_documents === true}
              />
            ) : null}
            <div className="grid gap-2 rounded-lg bg-slate-50 p-4 text-sm sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-md border border-emerald-100 bg-emerald-50/80 px-3 py-2">
                <p className="text-[10px] font-semibold uppercase text-emerald-700">New transactions</p>
                <p className="text-lg font-bold text-emerald-900">{summary.create ?? 0}</p>
              </div>
              {isGlAccountHistory ? (
                <div className="rounded-md border border-sky-100 bg-sky-50/80 px-3 py-2">
                  <p className="text-[10px] font-semibold uppercase text-sky-800">Will update</p>
                  <p className="text-lg font-bold text-sky-950">{summary.update ?? 0}</p>
                </div>
              ) : (
                <div
                  className="rounded-md border border-amber-100 bg-amber-50/80 px-3 py-2"
                  title="Rows that match a register or linked document from a previous import."
                >
                  <p className="text-[10px] font-semibold uppercase text-amber-800">Already exists</p>
                  <p className="text-lg font-bold text-amber-950">{summary.already_exists ?? 0}</p>
                </div>
              )}
              {isGlAccountHistory ? (
                <div className="rounded-md border border-slate-200 bg-white px-3 py-2">
                  <p className="text-[10px] font-semibold uppercase text-slate-500">Beginning balance</p>
                  <p className="text-lg font-bold text-slate-800">{summary.beginning_balance_rows ?? 0}</p>
                </div>
              ) : (
                <div className="rounded-md border border-slate-200 bg-white px-3 py-2">
                  <p className="text-[10px] font-semibold uppercase text-slate-500">Skipped (other)</p>
                  <p className="text-lg font-bold text-slate-800">{skipOtherCount}</p>
                </div>
              )}
              {!isGlAccountHistory ? (
                <div className="rounded-md border border-slate-200 bg-white px-3 py-2">
                  <p className="text-[10px] font-semibold uppercase text-slate-500">Skipped (other)</p>
                  <p className="text-lg font-bold text-slate-800">{skipOtherCount}</p>
                </div>
              ) : null}
              <div className="rounded-md border border-red-100 bg-red-50/80 px-3 py-2">
                <p className="text-[10px] font-semibold uppercase text-red-700">Errors</p>
                <p className="text-lg font-bold text-red-900">{summary.error ?? 0}</p>
              </div>
            </div>
            {entity === "account_history" && isGlAccountHistory ? (
              <div className="grid gap-2 rounded-lg border border-sky-100 bg-sky-50/40 p-4 text-sm sm:grid-cols-3 lg:grid-cols-6">
                <div>Expenses: {summary.expenses ?? 0}</div>
                <div>Journals: {summary.journal_entries ?? 0}</div>
                <div>Bill pays: {summary.bill_payments ?? 0}</div>
                <div>AR pays: {summary.invoice_payments ?? 0}</div>
                <div>Transfers: {summary.transfers ?? 0}</div>
                <div>Balance errs: {summary.balance_errors ?? 0}</div>
              </div>
            ) : null}
            {previewStale ? (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">
                Import options changed — refreshing preview…
              </div>
            ) : null}
            {TRANSACTION_IMPORT_ENTITIES.includes(entity) ? renderTransactionImportOptions() : null}
            {!TRANSACTION_IMPORT_ENTITIES.includes(entity) ? (
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {entity !== "account_history" ? (
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={options.update_existing !== false}
                      onChange={(event) =>
                        setOptions((prev) => ({ ...prev, update_existing: event.target.checked }))
                      }
                    />
                    Update existing records
                  </label>
                ) : null}
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={options.skip_duplicates !== false}
                    onChange={(event) =>
                      setOptions((prev) => ({ ...prev, skip_duplicates: event.target.checked }))
                    }
                  />
                  Skip duplicates
                </label>
                {entity !== "account_history" ? (
                  <label className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={Boolean(options.import_inactive)}
                      onChange={(event) =>
                        setOptions((prev) => ({ ...prev, import_inactive: event.target.checked }))
                      }
                    />
                    Import inactive/deleted rows
                  </label>
                ) : null}
              </div>
            ) : (
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={options.skip_duplicates !== false}
                  onChange={(event) =>
                    setOptions((prev) => ({ ...prev, skip_duplicates: event.target.checked }))
                  }
                />
                Skip duplicates
              </label>
            )}
            {preview.balance_reconciliation?.length ? (
              <div className="rounded-lg border border-slate-200 p-4 text-sm">
                <p className="font-semibold text-slate-800">Balance reconciliation (preview)</p>
                <p className="mt-1 text-xs text-slate-500">
                  Skyline ending uses starting balance + register deltas. QB column is the validation reference.
                </p>
                <ul className="mt-2 space-y-1 font-mono text-xs">
                  {preview.balance_reconciliation.slice(0, 8).map((row) => (
                    <li key={row.account_code}>
                      {row.account_code}: QB {row.qb_ending_balance} vs Skyline {row.skyline_ending_balance} (Δ{" "}
                      {row.difference})
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {errorRowCount > 0 || newRowCount > 0 || updateRowCount > 0 || alreadyExistsCount > 0 ? (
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
                {newRowCount > 0 ? (
                  <Button
                    type="button"
                    variant={previewRowFilter === "create" ? "primary" : "secondary"}
                    className="h-8 px-3 text-xs"
                    onClick={() => setPreviewRowFilter("create")}
                  >
                    New only ({newRowCount})
                  </Button>
                ) : null}
                {updateRowCount > 0 ? (
                  <Button
                    type="button"
                    variant={previewRowFilter === "update" ? "primary" : "secondary"}
                    className="h-8 px-3 text-xs"
                    onClick={() => setPreviewRowFilter("update")}
                  >
                    Will update ({updateRowCount})
                  </Button>
                ) : null}
                {alreadyExistsCount > 0 ? (
                  <Button
                    type="button"
                    variant={previewRowFilter === "already_exists" ? "primary" : "secondary"}
                    className="h-8 px-3 text-xs"
                    onClick={() => setPreviewRowFilter("already_exists")}
                  >
                    Already exists ({alreadyExistsCount})
                  </Button>
                ) : null}
                {errorRowCount > 0 ? (
                  <Button
                    type="button"
                    variant={previewRowFilter === "errors" ? "primary" : "secondary"}
                    className="h-8 px-3 text-xs"
                    onClick={() => setPreviewRowFilter("errors")}
                  >
                    Errors only ({errorRowCount})
                  </Button>
                ) : null}
              </div>
            ) : null}
            {supplierRequiresReset ? (
              <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950">
                <p className="font-semibold">Existing QuickBooks AP data detected</p>
                <p className="mt-1">
                  This file has {supplierImportHealth?.duplicate_row_count ?? 0} row(s) already in the database.
                  Run{" "}
                  <code className="rounded bg-amber-100 px-1">python manage.py reset_qb_supplier_data --confirm</code>{" "}
                  or confirm below — the import will auto-purge QB AP on commit, but preview duplicates mean a prior
                  partial import may still exist.
                </p>
                <label className="mt-3 flex items-center gap-2 font-medium">
                  <input
                    type="checkbox"
                    checked={supplierResetConfirmed}
                    onChange={(event) => setSupplierResetConfirmed(event.target.checked)}
                  />
                  I ran reset_qb_supplier_data --confirm (or accept auto-purge on commit)
                </label>
              </div>
            ) : null}
            {!supplierRequiresReset && (supplierImportHealth?.payment_at_risk_count ?? 0) > 0 ? (
              <div className="rounded-lg border border-sky-200 bg-sky-50 p-4 text-sm text-sky-950">
                <p className="font-semibold">Payments apply after bills in this import</p>
                <p className="mt-1">
                  {supplierImportHealth?.payment_at_risk_note ??
                    `${supplierImportHealth?.payment_at_risk_count ?? 0} payment row(s) will apply after bills from this import are created.`}
                </p>
              </div>
            ) : null}
            <ImportPreviewTable
              rows={displayedPreviewRows}
              totalRows={
                previewRowFilter === "errors"
                  ? errorRowCount
                  : previewRowFilter === "create"
                    ? newRowCount
                    : previewRowFilter === "update"
                      ? updateRowCount
                    : previewRowFilter === "already_exists"
                      ? alreadyExistsCount
                      : preview.total_rows
              }
            />
            <div className="flex justify-end gap-2">
              <Button type="button" variant="secondary" onClick={() => setStep("map")}>
                Back
              </Button>
              <Button
                type="button"
                onClick={() => commitMutation.mutate()}
                disabled={commitMutation.isPending || previewStale || previewMutation.isPending || supplierCommitBlocked}
              >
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
                {result.coa_balances_unchanged
                  ? " Chart of Accounts balances were not changed by this import."
                  : ""}
                {(result.expenses_created ?? result.expenses ?? 0) > 0
                  ? ` Expenses: ${result.expenses_created ?? result.expenses}.`
                  : ""}
                {(result.bills ?? 0) > 0 ? ` Bills: ${result.bills}.` : ""}
                {(result.bill_payments ?? result.bill_payments_created ?? 0) > 0
                  ? ` Bill payments: ${result.bill_payments ?? result.bill_payments_created}.`
                  : ""}
                {(result.vendor_credits ?? 0) > 0 ? ` Vendor credits: ${result.vendor_credits}.` : ""}
                {(result.journals_created ?? 0) > 0 ? ` Journals: ${result.journals_created}.` : ""}
              </p>
              {result.entity === "supplier_transactions" && result.commit_stats ? (
                <p className="mt-2 text-emerald-950">
                  {(result.commit_stats.purged_bills ?? 0) > 0 ||
                  (result.commit_stats.purged_bill_payments ?? 0) > 0 ? (
                    <>
                      Purged before import: {result.commit_stats.purged_bills ?? 0} bills,{" "}
                      {result.commit_stats.purged_bill_payments ?? 0} payments,{" "}
                      {result.commit_stats.purged_expenses ?? 0} expenses.{" "}
                    </>
                  ) : null}
                  Credits applied: {result.commit_stats.credits_applied_count ?? 0} (
                  {result.commit_stats.credits_applied_amount ?? "0"}). Deposits closed:{" "}
                  {result.commit_stats.deposit_credits_closed ?? 0}.
                  {(result.commit_stats.payments_deferred_applied ?? 0) > 0
                    ? ` Payments deferred then applied: ${result.commit_stats.payments_deferred_applied}.`
                    : ""}
                  {(result.commit_stats.fixable_payment_skips ?? 0) === 0 &&
                  (result.commit_stats.payments_deferred_applied ?? 0) > 0 ? (
                    <> Fixable payment skips: 0.</>
                  ) : null}
                  {(result.commit_stats.payments_skipped_no_bills ?? 0) > 0
                    ? ` Payments skipped (no open bills): ${result.commit_stats.payments_skipped_no_bills}.`
                    : ""}
                  {(result.commit_stats.currency_fallback_payments ?? 0) > 0
                    ? ` Currency fallback applied: ${result.commit_stats.currency_fallback_payments}.`
                    : ""}
                </p>
              ) : null}
              {result.entity === "supplier_transactions" &&
              (result.commit_stats?.unapplied_payments?.length ?? 0) > 0 ? (
                <details className="mt-2 text-amber-950">
                  <summary className="cursor-pointer font-medium">
                    Unapplied orphan payments (
                    {result.commit_stats?.unapplied_payments?.filter((row) => row.orphan !== false).length ??
                      result.commit_stats?.unapplied_payments?.length ??
                      0}
                    ) — historical rows with no matching bill
                  </summary>
                  <ul className="mt-2 max-h-40 list-disc space-y-1 overflow-y-auto pl-5 text-xs">
                    {(result.commit_stats?.unapplied_payments ?? []).slice(0, 15).map((row, idx) => (
                      <li key={`${row.supplier_id}-${row.source_row ?? idx}`}>
                        {row.supplier_name}: {row.amount} {row.currency_code}
                        {row.source_row ? ` (CSV row ${row.source_row})` : ""}
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
              {result.entity === "supplier_transactions" &&
              ((result.commit_stats?.fixable_payment_skips ?? 0) > 0 ||
                (result.commit_stats?.bills_skipped_duplicate ?? 0) > 0) ? (
                <p className="mt-2 font-medium text-amber-900">
                  AP may not match QuickBooks: {result.commit_stats?.bills_skipped_duplicate ?? 0} duplicate bill
                  skip(s), {result.commit_stats?.fixable_payment_skips ?? 0} fixable payment skip(s).
                  Run reset + single re-import if banner totals look wrong.
                </p>
              ) : null}
              {result.entity === "supplier_transactions" &&
              (result.commit_stats?.fixable_payment_skips ?? 0) === 0 &&
              (result.commit_stats?.payments_deferred_applied ?? 0) > 0 ? (
                <p className="mt-2 font-medium text-emerald-950">
                  Payment-before-bill rows were deferred and applied — fixable payment skips: 0.
                </p>
              ) : null}
              {result.entity === "supplier_transactions" &&
              (result.skipped ?? 0) > 0 &&
              result.supplier_stats?.length ? (
                <details className="mt-2 text-emerald-950">
                  <summary className="cursor-pointer font-medium">Skipped rows by supplier</summary>
                  <ul className="mt-2 max-h-40 list-disc space-y-1 overflow-y-auto pl-5 text-xs">
                    {result.supplier_stats
                      .filter((row) => row.skipped > 0)
                      .slice(0, 12)
                      .map((row) => (
                        <li key={row.supplier_id}>
                          Supplier #{row.supplier_id}: {row.skipped} skipped
                          {row.skipped_reasons?.length ? ` — ${row.skipped_reasons.slice(0, 2).join("; ")}` : ""}
                        </li>
                      ))}
                  </ul>
                </details>
              ) : null}
              {showGlSectionHelp && !glBankSectionsOnly ? (
                <p className="mt-2 text-amber-900">
                  Imported all GL sections — verify Bank Register and module pages for duplicate lines.
                </p>
              ) : null}
            </div>
            {result.balance_reconciliation?.length ? (
              <div className="rounded-lg border border-slate-200 p-4 text-sm text-slate-800">
                <p className="font-semibold">Post-import balance reconciliation</p>
                <ul className="mt-2 space-y-1 font-mono text-xs">
                  {result.balance_reconciliation.map((row) => (
                    <li key={row.account_code}>
                      {row.account_code}: QB {row.qb_ending_balance} vs Skyline {row.skyline_ending_balance} (Δ{" "}
                      {row.difference})
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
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
