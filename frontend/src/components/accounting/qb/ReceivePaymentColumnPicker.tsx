import { Settings2 } from "lucide-react";

import type { ReceivePaymentColumnId } from "../../../lib/invoices";
import { RECEIVE_PAYMENT_COLUMNS } from "../../../lib/invoices";
import { QbDrawer } from "../../expenses/qb/QbShell";

type ReceivePaymentColumnPickerProps = {
  open: boolean;
  onClose: () => void;
  visibleColumns: ReceivePaymentColumnId[];
  onChange: (columns: ReceivePaymentColumnId[]) => void;
};

export function ReceivePaymentColumnPicker({
  open,
  onClose,
  visibleColumns,
  onChange,
}: ReceivePaymentColumnPickerProps) {
  return (
    <QbDrawer open={open} onClose={onClose} title="Columns">
      <div className="space-y-2 p-4">
        {RECEIVE_PAYMENT_COLUMNS.map((col) => (
          <label key={col.id} className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={visibleColumns.includes(col.id)}
              onChange={(e) =>
                onChange(
                  e.target.checked
                    ? [...visibleColumns, col.id]
                    : visibleColumns.filter((id) => id !== col.id),
                )
              }
            />
            {col.label}
          </label>
        ))}
      </div>
    </QbDrawer>
  );
}

export function ReceivePaymentColumnPickerButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" className="rounded border p-2" onClick={onClick} title="Columns" aria-label="Choose columns">
      <Settings2 className="h-4 w-4" />
    </button>
  );
}
