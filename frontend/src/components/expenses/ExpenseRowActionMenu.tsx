import { useRef, useState } from "react";
import { ChevronDown } from "lucide-react";

import { QbDropdownPortal } from "./qb/QbDropdownPortal";
import { useCloseOnOutsideClick } from "./qb/useCloseOnOutsideClick";

type ExpenseRowActionMenuProps = {
  onViewEdit: () => void;
  onDuplicate?: () => void;
  onDelete: () => void;
};

export function ExpenseRowActionMenu({ onViewEdit, onDuplicate, onDelete }: ExpenseRowActionMenuProps) {
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useCloseOnOutsideClick(open, () => setOpen(false), [wrapperRef, panelRef]);

  return (
    <div ref={wrapperRef} className="relative inline-flex items-center whitespace-nowrap">
      <button type="button" className="qb-link text-sm" onClick={onViewEdit}>
        View/Edit
      </button>
      <button
        type="button"
        className="rounded p-0.5 text-[var(--qb-link)] hover:bg-slate-100"
        aria-label="More actions"
        aria-expanded={open}
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
      >
        <ChevronDown className={`h-3.5 w-3.5 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      <QbDropdownPortal
        open={open}
        triggerRef={wrapperRef}
        panelRef={panelRef}
        align="right"
        minWidth={140}
        panelHeightEstimate={onDuplicate ? 88 : 48}
        className="py-1"
      >
        <div>
          {onDuplicate ? (
            <button
              type="button"
              className="block w-full px-4 py-2 text-left text-sm text-slate-700 hover:bg-slate-50"
              onClick={(e) => {
                e.stopPropagation();
                setOpen(false);
                onDuplicate();
              }}
            >
              Duplicate
            </button>
          ) : null}
          <button
            type="button"
            className="block w-full px-4 py-2 text-left text-sm text-slate-700 hover:bg-slate-50"
            onClick={(e) => {
              e.stopPropagation();
              setOpen(false);
              onDelete();
            }}
          >
            Delete
          </button>
        </div>
      </QbDropdownPortal>
    </div>
  );
}
