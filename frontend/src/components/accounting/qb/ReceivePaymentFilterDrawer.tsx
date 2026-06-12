import { QbDatePicker, QbDrawer } from "../../expenses/qb/QbShell";

export type ReceivePaymentFilters = {
  dateFrom: string;
  dateTo: string;
  dueBefore: string;
  invoiceNo: string;
  overdueOnly: boolean;
};

type ReceivePaymentFilterDrawerProps = {
  open: boolean;
  onClose: () => void;
  filters: ReceivePaymentFilters;
  onChange: (patch: Partial<ReceivePaymentFilters>) => void;
  onApply: () => void;
  onClear: () => void;
};

export function ReceivePaymentFilterDrawer({
  open,
  onClose,
  filters,
  onChange,
  onApply,
  onClear,
}: ReceivePaymentFilterDrawerProps) {
  return (
    <QbDrawer open={open} onClose={onClose} title="Filter outstanding transactions">
      <div className="space-y-4 p-4">
        <div>
          <label className="mb-1 block text-xs font-medium text-slate-600">Invoice no.</label>
          <input
            value={filters.invoiceNo}
            onChange={(e) => onChange({ invoiceNo: e.target.value })}
            className="qb-input w-full rounded border px-3 py-2 text-sm"
            placeholder="e.g. 8952"
          />
        </div>
        <QbDatePicker label="Invoice date from" value={filters.dateFrom} onChange={(v) => onChange({ dateFrom: v })} />
        <QbDatePicker label="Invoice date to" value={filters.dateTo} onChange={(v) => onChange({ dateTo: v })} />
        <QbDatePicker label="Due before" value={filters.dueBefore} onChange={(v) => onChange({ dueBefore: v })} />
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={filters.overdueOnly}
            onChange={(e) => onChange({ overdueOnly: e.target.checked })}
          />
          Overdue only
        </label>
        <div className="flex flex-wrap gap-2 border-t pt-4">
          <button type="button" className="qb-btn-primary rounded px-4 py-2 text-sm font-semibold" onClick={onApply}>
            Apply filters
          </button>
          <button type="button" className="rounded border px-4 py-2 text-sm" onClick={onClear}>
            Clear
          </button>
        </div>
      </div>
    </QbDrawer>
  );
}
