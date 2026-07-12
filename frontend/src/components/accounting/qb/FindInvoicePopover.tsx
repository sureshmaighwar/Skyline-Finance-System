import { useEffect, useRef, useState } from "react";

import { QbDrawer } from "../../expenses/qb/QbShell";
import { QbDropdownPortal } from "../../expenses/qb/QbDropdownPortal";
import { useCloseOnOutsideClick } from "../../expenses/qb/useCloseOnOutsideClick";

type FindInvoicePopoverProps = {
  onFind: (invoiceNo: string) => void;
};

function FindInvoiceForm({
  invoiceNo,
  setInvoiceNo,
  onCancel,
  onFind,
}: {
  invoiceNo: string;
  setInvoiceNo: (value: string) => void;
  onCancel: () => void;
  onFind: () => void;
}) {
  return (
    <>
      <div className="mb-3 flex items-center justify-between">
        <label className="text-xs font-medium text-slate-600">Invoice no.</label>
        <button type="button" className="text-slate-400 hover:text-slate-600" onClick={onCancel} aria-label="Close">
          ×
        </button>
      </div>
      <input
        autoFocus
        value={invoiceNo}
        onChange={(e) => setInvoiceNo(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && invoiceNo.trim()) onFind();
          if (e.key === "Escape") onCancel();
        }}
        className="qb-input mb-4 w-full rounded border px-3 py-2 text-sm ring-1 ring-emerald-600"
      />
      <div className="flex justify-between gap-2">
        <button type="button" className="rounded border px-4 py-2 text-sm" onClick={onCancel}>
          Cancel
        </button>
        <button
          type="button"
          disabled={!invoiceNo.trim()}
          className="rounded bg-emerald-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
          onClick={onFind}
        >
          Find
        </button>
      </div>
    </>
  );
}

export function FindInvoicePopover({ onFind }: FindInvoicePopoverProps) {
  const [open, setOpen] = useState(false);
  const [invoiceNo, setInvoiceNo] = useState("");
  const [isMobile, setIsMobile] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const mq = window.matchMedia("(max-width: 767px)");
    const sync = () => setIsMobile(mq.matches);
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  useCloseOnOutsideClick(open && !isMobile, () => setOpen(false), [triggerRef, panelRef]);

  const close = () => {
    setOpen(false);
    setInvoiceNo("");
  };

  const submit = () => {
    if (!invoiceNo.trim()) return;
    onFind(invoiceNo.trim());
    close();
  };

  return (
    <div className="qb-find-invoice-row w-full md:w-auto">
      <button
        ref={triggerRef}
        type="button"
        className="w-full rounded border border-emerald-600 px-3 py-2 text-sm font-medium text-emerald-700 hover:bg-emerald-50 md:w-auto"
        onClick={() => setOpen((v) => !v)}
      >
        Find by invoice no.
      </button>
      {open && isMobile ? (
        <QbDrawer open title="Find invoice" onClose={close}>
          <FindInvoiceForm invoiceNo={invoiceNo} setInvoiceNo={setInvoiceNo} onCancel={close} onFind={submit} />
        </QbDrawer>
      ) : null}
      {open && !isMobile ? (
        <QbDropdownPortal open align="right" triggerRef={triggerRef} panelRef={panelRef} minWidth={320} panelHeightEstimate={220}>
          <div className="p-4">
            <FindInvoiceForm invoiceNo={invoiceNo} setInvoiceNo={setInvoiceNo} onCancel={close} onFind={submit} />
          </div>
        </QbDropdownPortal>
      ) : null}
    </div>
  );
}
