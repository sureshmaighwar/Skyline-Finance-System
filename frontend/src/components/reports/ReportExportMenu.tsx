import { useEffect, useRef, useState } from "react";
import { ChevronDown, Download } from "lucide-react";
import { toast } from "sonner";

import { exportReport, type ExportFormat, type ReportRunParams } from "../../lib/reports";

type Props = {
  params: ReportRunParams;
  companyName: string;
  resolvedFromDate?: string;
  resolvedToDate?: string;
  collapsedRowKeys?: string[];
  disabled?: boolean;
};

const FORMAT_LABELS: Record<ExportFormat, string> = {
  csv: "Export as CSV",
  xlsx: "Export to Excel",
  pdf: "Export to PDF",
};

export function ReportExportMenu({
  params,
  companyName,
  resolvedFromDate,
  resolvedToDate,
  collapsedRowKeys = [],
  disabled = false,
}: Props) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handleClick = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open]);

  const runExport = async (format: ExportFormat) => {
    setOpen(false);
    setBusy(true);
    try {
      const exportParams: ReportRunParams = {
        ...params,
        from_date: resolvedFromDate ?? params.from_date,
        to_date: resolvedToDate ?? params.to_date,
        collapsed_row_keys: collapsedRowKeys.length ? collapsedRowKeys : undefined,
      };
      await exportReport(exportParams, format, companyName);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div ref={rootRef} className="relative inline-block">
      <button
        type="button"
        disabled={disabled || busy}
        className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        onClick={() => setOpen((prev) => !prev)}
      >
        <Download className="h-4 w-4" />
        Export
        <ChevronDown className="h-4 w-4" />
      </button>
      {open ? (
        <div className="absolute right-0 z-10 mt-1 min-w-[160px] rounded border border-slate-200 bg-white py-1 shadow-lg">
          {(Object.keys(FORMAT_LABELS) as ExportFormat[]).map((format) => (
            <button
              key={format}
              type="button"
              className="block w-full px-4 py-2 text-left text-sm hover:bg-slate-50"
              onClick={() => void runExport(format)}
            >
              {FORMAT_LABELS[format]}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
