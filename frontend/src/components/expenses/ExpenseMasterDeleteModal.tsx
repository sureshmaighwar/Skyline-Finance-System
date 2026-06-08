import { AlertTriangle } from "lucide-react";

import { Button, Modal } from "../ui";

type MasterRow = Record<string, unknown>;

type ExpenseMasterDeleteModalProps = {
  open: boolean;
  rows: MasterRow[];
  title: string;
  onClose: () => void;
  onConfirm: () => void;
  deleting?: boolean;
  previewKeys?: { key: string; label: string }[];
};

export function ExpenseMasterDeleteModal({
  open,
  rows,
  title,
  onClose,
  onConfirm,
  deleting,
  previewKeys = [
    { key: "code", label: "Code" },
    { key: "name", label: "Name" },
  ],
}: ExpenseMasterDeleteModalProps) {
  const isBulk = rows.length > 1;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      description={isBulk ? `${rows.length} records will be permanently removed.` : "This record will be permanently removed."}
      maxWidthClass="max-w-lg"
    >
      <div className="mb-4 flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3">
        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-red-600" />
        <p className="text-sm text-red-800">This action cannot be undone. Review the records below before confirming.</p>
      </div>
      <ul className="mb-4 max-h-48 space-y-2 overflow-y-auto text-sm">
        {rows.slice(0, 5).map((row) => (
          <li key={String(row.id)} className="rounded-lg border border-slate-200 bg-gradient-to-r from-sky-50/50 to-amber-50/30 px-3 py-2.5">
            {previewKeys.map(({ key, label }) => {
              const val = row[key];
              if (val === undefined || val === null || val === "") return null;
              return (
                <span key={key} className="mr-3 inline-block">
                  <span className="text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</span>
                  <span className="ml-1 font-medium text-slate-800">{String(val)}</span>
                </span>
              );
            })}
          </li>
        ))}
        {rows.length > 5 ? <li className="text-slate-500">…and {rows.length - 5} more</li> : null}
      </ul>
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose} disabled={deleting}>
          Cancel
        </Button>
        <Button variant="danger" onClick={onConfirm} disabled={deleting}>
          {deleting ? "Deleting…" : "Delete"}
        </Button>
      </div>
    </Modal>
  );
}
