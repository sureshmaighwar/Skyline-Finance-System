import { QbSplitButton } from "../../expenses/qb/QbShell";

type ReceivePaymentFooterProps = {
  onCancel: () => void;
  onClear: () => void;
  onPrint: () => void;
  onSave: () => void;
  onSaveAndClose: () => void;
  onSaveAndNew?: () => void;
  saving?: boolean;
};

export function ReceivePaymentFooter({
  onCancel,
  onClear,
  onPrint,
  onSave,
  onSaveAndClose,
  onSaveAndNew,
  saving,
}: ReceivePaymentFooterProps) {
  return (
    <div className="qb-form-footer qb-no-print mt-6 flex flex-col gap-3 border-t border-[var(--qb-border)] pt-4 lg:flex-row lg:items-center lg:justify-between">
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onCancel} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Cancel
        </button>
        <button type="button" onClick={onClear} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Clear
        </button>
        <button type="button" onClick={onPrint} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Print
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={saving} onClick={onSave} className="rounded border border-emerald-700 px-5 py-2 text-sm font-semibold text-emerald-700 disabled:opacity-60">
          {saving ? "Saving…" : "Save"}
        </button>
        <QbSplitButton
          label="Save and close"
          onPrimary={onSaveAndClose}
          options={[
            { label: "Save", onClick: onSave },
            ...(onSaveAndNew ? [{ label: "Save and new", onClick: onSaveAndNew }] : []),
          ]}
        />
      </div>
    </div>
  );
}
