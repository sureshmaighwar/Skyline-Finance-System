import type { CSSProperties } from "react";
import { Trash2, X } from "lucide-react";

type QbBatchBarProps = {
  label: string;
  onDelete: () => void;
  onClearSelection?: () => void;
  deleting?: boolean;
};

const barStyle: CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  flexWrap: "wrap",
  gap: 12,
  minHeight: 44,
  padding: "10px 16px",
  background: "linear-gradient(90deg, #0c4a6e 0%, #1e293b 100%)",
  borderLeft: "4px solid #d97706",
  borderBottom: "1px solid #334155",
  color: "#ffffff",
  boxShadow: "0 2px 8px rgba(15, 23, 42, 0.15)",
};

const actionsStyle: CSSProperties = {
  display: "flex",
  alignItems: "center",
  flexWrap: "wrap",
  gap: 8,
  marginLeft: "auto",
};

const labelStyle: CSSProperties = {
  fontWeight: 600,
  color: "#ffffff",
  flexShrink: 0,
};

const btnInnerStyle: CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 6,
};

export function QbBatchBar({ label, onDelete, onClearSelection, deleting }: QbBatchBarProps) {
  return (
    <div
      className="qb-master-batch-bar qb-no-print"
      role="toolbar"
      aria-label="Bulk actions"
      style={barStyle}
    >
      <span className="qb-master-batch-label" style={labelStyle}>
        {label}
      </span>
      <div className="qb-master-batch-actions" style={actionsStyle}>
        {onClearSelection ? (
          <button type="button" onClick={onClearSelection} className="qb-master-batch-clear" style={btnInnerStyle}>
            <X className="h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>Clear</span>
          </button>
        ) : null}
        <button
          type="button"
          onClick={onDelete}
          disabled={deleting}
          className="qb-master-batch-delete"
          style={{ ...btnInnerStyle, marginLeft: onClearSelection ? 4 : 0 }}
        >
          <Trash2 className="h-3.5 w-3.5 shrink-0" aria-hidden />
          <span>{deleting ? "Deleting…" : "Delete"}</span>
        </button>
      </div>
    </div>
  );
}
