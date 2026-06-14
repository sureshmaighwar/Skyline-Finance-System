import { useState } from "react";
import { Upload } from "lucide-react";

import { BulkImportModal } from "./BulkImportModal";
import type { ImportEntity } from "../../lib/imports";

type ImportToolbarButtonProps = {
  entity: ImportEntity;
  label?: string;
  className?: string;
  onComplete?: () => void;
};

export function ImportToolbarButton({ entity, label = "Import", className, onComplete }: ImportToolbarButtonProps) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={
          className ??
          "inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50"
        }
      >
        <Upload className="h-4 w-4" />
        {label}
      </button>
      <BulkImportModal open={open} onClose={() => setOpen(false)} entity={entity} onComplete={onComplete} />
    </>
  );
}
