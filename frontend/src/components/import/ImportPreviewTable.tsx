import type { ImportPreviewRow } from "../../lib/imports";

type ImportPreviewTableProps = {
  rows: ImportPreviewRow[];
  totalRows: number;
};

function previewStatus(row: ImportPreviewRow): { label: string; className: string; title?: string } {
  const action = String(row.action || "create");
  const skipReason = String(row.skip_reason || "");

  if (action === "error" || (row.errors?.length ?? 0) > 0) {
    return { label: "Error", className: "bg-red-50 text-red-700" };
  }
  if (action === "skip" && skipReason === "already_exists") {
    return {
      label: "Already exists",
      className: "bg-amber-50 text-amber-800",
      title: "This row matches a register or linked document from a previous import.",
    };
  }
  if (action === "skip") {
    return { label: "Skipped", className: "bg-slate-100 text-slate-600" };
  }
  if (action === "update") {
    const summary = String(row.linked_summary || "");
    return {
      label: "Will update",
      className: "bg-sky-50 text-sky-700",
      title: summary || "Exact fingerprint match — metadata will refresh without changing balances.",
    };
  }
  return { label: "Will create", className: "bg-emerald-50 text-emerald-700" };
}

export function ImportPreviewTable({ rows, totalRows }: ImportPreviewTableProps) {
  if (!rows.length) {
    return <p className="text-sm text-slate-500">No preview rows returned.</p>;
  }

  const columns = Object.keys(rows[0]).filter(
    (key) => !["errors", "warnings", "skip_reason"].includes(key),
  );

  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600">
        Showing {rows.length} of {totalRows} rows
      </p>
      <div className="max-h-80 overflow-auto rounded-lg border border-slate-200">
        <table className="min-w-full text-xs">
          <thead className="sticky top-0 bg-slate-50 text-[11px] uppercase text-slate-500">
            <tr>
              {columns.map((col) => (
                <th key={col} className="px-3 py-2 text-left font-semibold">
                  {col.replace(/_/g, " ")}
                </th>
              ))}
              <th className="px-3 py-2 text-left font-semibold">Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, idx) => {
              const status = previewStatus(row);
              return (
                <tr key={idx} className="border-t border-slate-100">
                  {columns.map((col) => (
                    <td key={col} className="px-3 py-2 align-top text-slate-700">
                      {String(row[col] ?? "")}
                    </td>
                  ))}
                  <td className="px-3 py-2 align-top">
                    <span
                      className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${status.className}`}
                      title={status.title}
                    >
                      {status.label}
                    </span>
                    {row.errors?.length ? (
                      <ul className="mt-1 list-disc pl-4 text-red-600">
                        {row.errors.map((err, i) => (
                          <li key={i}>{err}</li>
                        ))}
                      </ul>
                    ) : null}
                    {row.warnings?.length ? (
                      <ul className="mt-1 list-disc pl-4 text-amber-600">
                        {row.warnings.map((warn, i) => (
                          <li key={i}>{warn}</li>
                        ))}
                      </ul>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
