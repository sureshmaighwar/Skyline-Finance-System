import { toast } from "sonner";

import { QbDocumentFooter } from "./QbDocumentFooter";
import { QbSplitButton } from "../../expenses/qb/QbShell";

type InvoiceDocumentFooterProps = {
  onCancel: () => void;
  onPrint: () => void;
  onSave: () => void;
  onSaveAndNew?: () => void;
  onSaveAndClose?: () => void;
  onReceivePayment?: () => void;
  onDelete?: () => void;
  saving?: boolean;
};

export function InvoiceDocumentFooter({
  onCancel,
  onPrint,
  onSave,
  onSaveAndNew,
  onSaveAndClose,
  onReceivePayment,
  onDelete,
  saving,
}: InvoiceDocumentFooterProps) {
  return (
    <div className="qb-form-footer qb-no-print mt-6 flex flex-col gap-3 border-t border-[var(--qb-border)] pt-4 lg:flex-row lg:items-center lg:justify-between">
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onCancel} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Cancel
        </button>
        <button type="button" onClick={onPrint} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Print or download
        </button>
        {onReceivePayment ? (
          <button type="button" onClick={onReceivePayment} className="qb-link px-2 py-2 text-sm">
            Receive payment
          </button>
        ) : null}
        {onDelete ? (
          <button type="button" onClick={onDelete} className="px-2 py-2 text-sm text-red-600 hover:underline">
            Delete
          </button>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {onSaveAndClose || onSaveAndNew ? (
          <QbSplitButton
            label="Save and close"
            onPrimary={onSaveAndClose ?? onSave}
            options={[
              ...(onSaveAndNew ? [{ label: "Save and new", onClick: onSaveAndNew }] : []),
              { label: "Save", onClick: onSave },
            ]}
          />
        ) : (
          <button type="button" disabled={saving} onClick={onSave} className="qb-btn-primary rounded px-6 py-2 text-sm font-semibold disabled:opacity-60">
            {saving ? "Saving…" : "Save"}
          </button>
        )}
        <QbSplitButton
          label="Review and send"
          onPrimary={() => toast.message("Share link copied (stub).")}
          options={[
            { label: "Share link", onClick: () => toast.message("Share link copied (stub).") },
            { label: "Save & Share (WhatsApp)", onClick: () => toast.message("WhatsApp share stub.") },
          ]}
        />
      </div>
    </div>
  );
}
