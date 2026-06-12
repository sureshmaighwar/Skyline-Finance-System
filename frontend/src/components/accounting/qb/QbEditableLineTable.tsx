import type { ReactNode } from "react";

type QbEditableLineTableProps = {
  title?: string;
  headerExtra?: ReactNode;
  columns: string[];
  children: ReactNode;
  footer?: ReactNode;
  onAddLine?: () => void;
  addLabel?: string;
};

export function QbEditableLineTable({
  title,
  headerExtra,
  columns,
  children,
  footer,
  onAddLine,
  addLabel = "Add lines",
}: QbEditableLineTableProps) {
  return (
    <div className="qb-line-grid">
      {title || headerExtra ? (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-[var(--qb-border)] pb-3">
          {title ? <h3 className="text-sm font-semibold text-slate-800">{title}</h3> : <span />}
          {headerExtra}
        </div>
      ) : null}
      <div className="qb-line-grid-scroll min-w-0 max-w-full overflow-x-auto">
        <table className="qb-doc-line-table w-full min-w-[720px] text-sm">
          <thead className="sticky top-0 z-10 border-b bg-white text-[11px] uppercase text-slate-500">
            <tr>
              <th className="w-10 px-2 py-2 text-left">#</th>
              {columns.map((col) => (
                <th key={col} className="px-2 py-2 text-left">
                  {col}
                </th>
              ))}
              <th className="w-16 px-2 py-2" />
            </tr>
          </thead>
          <tbody>{children}</tbody>
          {footer ? <tfoot className="border-t bg-slate-50 font-semibold">{footer}</tfoot> : null}
        </table>
      </div>
      {onAddLine ? (
        <div className="mt-3">
          <button type="button" onClick={onAddLine} className="rounded border border-[var(--qb-border)] px-3 py-1.5 text-sm hover:bg-slate-50">
            {addLabel}
          </button>
        </div>
      ) : null}
    </div>
  );
}
