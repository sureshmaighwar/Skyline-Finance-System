import { useRef, useState } from "react";
import { ChevronDown, Upload } from "lucide-react";

import { QbDropdownPortal } from "../expenses/qb/QbDropdownPortal";
import { useCloseOnOutsideClick } from "../expenses/qb/useCloseOnOutsideClick";
import { BulkImportModal } from "./BulkImportModal";
import type { ImportEntity } from "../../lib/imports";

type SuppliersImportMenuProps = {
  className?: string;
  onComplete?: () => void;
};

const MENU_ITEMS: { entity: ImportEntity; label: string; description: string }[] = [
  {
    entity: "suppliers",
    label: "Import suppliers (master)",
    description: "Suppliers.xls — Vendor, Email, Open Balance",
  },
  {
    entity: "supplier_transactions",
    label: "Import transactions (QB report)",
    description: "Transaction List by Supplier — bills, payments, expenses",
  },
];

export function SuppliersImportMenu({ className, onComplete }: SuppliersImportMenuProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [entity, setEntity] = useState<ImportEntity>("suppliers");
  const wrapperRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useCloseOnOutsideClick(menuOpen, () => setMenuOpen(false), [wrapperRef, panelRef]);

  const openImport = (nextEntity: ImportEntity) => {
    setEntity(nextEntity);
    setMenuOpen(false);
    setModalOpen(true);
  };

  return (
    <>
      <div ref={wrapperRef} className="relative inline-flex">
        <button
          type="button"
          onClick={() => setMenuOpen((v) => !v)}
          aria-expanded={menuOpen}
          aria-haspopup="menu"
          className={
            className ??
            "inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
          }
        >
          <Upload className="h-4 w-4" />
          Import
          <ChevronDown className={`h-4 w-4 transition-transform ${menuOpen ? "rotate-180" : ""}`} />
        </button>
        <QbDropdownPortal
          open={menuOpen}
          triggerRef={wrapperRef}
          panelRef={panelRef}
          align="right"
          minWidth={280}
          panelHeightEstimate={120}
          className="py-1"
        >
          <div role="menu">
            {MENU_ITEMS.map((item) => (
              <button
                key={item.entity}
                type="button"
                role="menuitem"
                className="block w-full px-4 py-2.5 text-left hover:bg-slate-50"
                onClick={() => openImport(item.entity)}
              >
                <span className="block text-sm font-medium text-slate-800">{item.label}</span>
                <span className="mt-0.5 block text-xs text-slate-500">{item.description}</span>
              </button>
            ))}
          </div>
        </QbDropdownPortal>
      </div>
      <BulkImportModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        entity={entity}
        onComplete={onComplete}
        onSwitchEntity={(next) => setEntity(next)}
      />
    </>
  );
}
