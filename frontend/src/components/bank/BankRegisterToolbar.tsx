import { useEffect, useMemo, useState } from "react";
import { Columns3, Printer, Upload } from "lucide-react";

import { ExportMenuButton, type ExportFormat } from "../export/ExportMenuButton";

export type RegisterColumnId =
  | "ref_no"
  | "supplier"
  | "customer"
  | "unit"
  | "recorded_at"
  | "name"
  | "memo"
  | "category"
  | "product"
  | "project"
  | "quantity"
  | "rate"
  | "sales_rep"
  | "service_date"
  | "tax_code"
  | "tax_amount"
  | "bill_nos"
  | "invoice_no"
  | "attachments"
  | "source"
  | "linked_doc"
  | "debit"
  | "credit"
  | "amount"
  | "balance";

const ALL_COLUMNS: { id: RegisterColumnId; label: string; default: boolean }[] = [
  { id: "ref_no", label: "No.", default: true },
  { id: "supplier", label: "Supplier", default: true },
  { id: "customer", label: "Customer", default: false },
  { id: "unit", label: "Unit", default: true },
  { id: "recorded_at", label: "Recorded At", default: true },
  { id: "name", label: "Name", default: true },
  { id: "memo", label: "Memo", default: true },
  { id: "category", label: "Category / Split", default: true },
  { id: "product", label: "Product/Service", default: true },
  { id: "project", label: "Project", default: false },
  { id: "quantity", label: "Quantity", default: false },
  { id: "rate", label: "Rate", default: true },
  { id: "sales_rep", label: "Sales Rep", default: false },
  { id: "service_date", label: "Service Date", default: false },
  { id: "tax_code", label: "Tax Code", default: false },
  { id: "tax_amount", label: "Tax Amount", default: false },
  { id: "bill_nos", label: "Bill No.", default: false },
  { id: "invoice_no", label: "Invoice No.", default: false },
  { id: "attachments", label: "Files", default: false },
  { id: "source", label: "Source", default: true },
  { id: "linked_doc", label: "Linked document", default: true },
  { id: "debit", label: "Debit", default: true },
  { id: "credit", label: "Credit", default: true },
  { id: "amount", label: "Amount", default: true },
  { id: "balance", label: "Balance", default: true },
];

const STORAGE_KEY = "skyline_bank_register_columns_v3";

function loadVisibleColumns(): Set<RegisterColumnId> {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as RegisterColumnId[];
      return new Set(parsed);
    }
  } catch {
    /* ignore */
  }
  return new Set(ALL_COLUMNS.filter((c) => c.default).map((c) => c.id));
}

type BankRegisterToolbarProps = {
  search: string;
  onSearchChange: (v: string) => void;
  dateFrom: string;
  dateTo: string;
  onDateFromChange: (v: string) => void;
  onDateToChange: (v: string) => void;
  onExport: (format: ExportFormat) => void | Promise<void>;
  onPrint: () => void;
  printing?: boolean;
  onColumnsChange: (visible: Set<RegisterColumnId>) => void;
  onImport?: () => void;
};

export function BankRegisterToolbar({
  search,
  onSearchChange,
  dateFrom,
  dateTo,
  onDateFromChange,
  onDateToChange,
  onExport,
  onPrint,
  printing = false,
  onColumnsChange,
  onImport,
}: BankRegisterToolbarProps) {
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [visible, setVisible] = useState<Set<RegisterColumnId>>(() => loadVisibleColumns());

  useEffect(() => {
    onColumnsChange(visible);
  }, [visible, onColumnsChange]);

  const toggleColumn = (id: RegisterColumnId) => {
    setVisible((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        if (next.size <= 3) return prev;
        next.delete(id);
      } else {
        next.add(id);
      }
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify([...next]));
      return next;
    });
  };

  const columnLabels = useMemo(() => ALL_COLUMNS, []);

  return (
    <div className="qb-register-toolbar qb-no-print">
      <h2 className="text-lg font-semibold text-slate-800">Account register</h2>
      <input
        value={search}
        onChange={(e) => onSearchChange(e.target.value)}
        placeholder="Search memo, name, unit, supplier, number…"
        className="min-w-[180px] flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
      />
      <input
        type="date"
        value={dateFrom}
        onChange={(e) => onDateFromChange(e.target.value)}
        className="rounded-lg border border-slate-200 bg-white px-2 py-2 text-sm"
        title="From date"
      />
      <input
        type="date"
        value={dateTo}
        onChange={(e) => onDateToChange(e.target.value)}
        className="rounded-lg border border-slate-200 bg-white px-2 py-2 text-sm"
        title="To date"
      />
      <div className="relative">
        <button
          type="button"
          onClick={() => setColumnsOpen((o) => !o)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
        >
          <Columns3 className="h-4 w-4" />
          Columns
        </button>
        {columnsOpen ? (
          <div className="absolute right-0 top-full z-20 mt-1 max-h-[360px] min-w-[220px] overflow-y-auto rounded-lg border border-slate-200 bg-white p-2 shadow-lg">
            {columnLabels.map((col) => (
              <label key={col.id} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-sm hover:bg-slate-50">
                <input type="checkbox" checked={visible.has(col.id)} onChange={() => toggleColumn(col.id)} />
                {col.label}
              </label>
            ))}
          </div>
        ) : null}
      </div>
      <button
        type="button"
        onClick={onPrint}
        disabled={printing}
        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm disabled:opacity-50"
      >
        <Printer className="h-4 w-4" />
        {printing ? "Preparing…" : "Print"}
      </button>
      <ExportMenuButton onExport={onExport} />
      {onImport ? (
        <button
          type="button"
          onClick={onImport}
          className="inline-flex items-center gap-1 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm font-medium text-sky-800 hover:bg-sky-100"
        >
          <Upload className="h-4 w-4" />
          Import register
        </button>
      ) : null}
    </div>
  );
}

export { ALL_COLUMNS as REGISTER_COLUMNS };
