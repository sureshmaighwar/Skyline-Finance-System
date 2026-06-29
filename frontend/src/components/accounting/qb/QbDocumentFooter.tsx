import { QbSplitButton } from "../../expenses/qb/QbShell";

type QbDocumentFooterProps = {
  onCancel: () => void;
  onClear?: () => void;
  onPrint?: () => void;
  onSave: () => void;
  onSaveAndNew?: () => void;
  onSaveAndClose?: () => void;
  saving?: boolean;
  saveLabel?: string;
};

export function QbDocumentFooter({
  onCancel,
  onClear,
  onPrint,
  onSave,
  onSaveAndNew,
  onSaveAndClose,
  saving,
  saveLabel = "Save",
}: QbDocumentFooterProps) {
  const splitOptions = [
    ...(onSaveAndNew ? [{ label: "Save and new", onClick: onSaveAndNew }] : []),
    ...(onSaveAndClose ? [{ label: "Save and close", onClick: onSaveAndClose }] : []),
  ];

  return (
    <div className="qb-form-footer qb-no-print mt-6 flex flex-col gap-3 border-t border-[var(--qb-border)] pt-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={onCancel} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
          Cancel
        </button>
        {onClear ? (
          <button type="button" onClick={onClear} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
            Clear
          </button>
        ) : null}
        {onPrint ? (
          <button type="button" onClick={onPrint} className="rounded border border-[var(--qb-border)] px-4 py-2 text-sm hover:bg-slate-50">
            Print
          </button>
        ) : null}
        <button type="button" disabled className="cursor-not-allowed rounded border border-slate-100 px-4 py-2 text-sm text-slate-400" title="Coming soon">
          Make recurring
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {splitOptions.length > 0 ? (
          <QbSplitButton label={saving ? "Saving..." : saveLabel} onPrimary={onSave} options={splitOptions} disabled={saving} />
        ) : (
          <button type="button" disabled={saving} onClick={onSave} className="qb-btn-primary rounded px-6 py-2 text-sm font-semibold disabled:opacity-60">
            {saving ? "Saving…" : saveLabel}
          </button>
        )}
      </div>
    </div>
  );
}
