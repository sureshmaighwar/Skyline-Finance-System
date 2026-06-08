import { type ExpenseListRow, formatExpenseMoney } from "../../lib/expenses";

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-slate-500">{label}</dt>
      <dd className="font-medium text-slate-900">{value}</dd>
    </>
  );
}

export function ExpenseDeleteConfirmBody({
  row,
}: {
  row: ExpenseListRow;
}) {
  const dateLabel = new Date(`${row.payment_date}T12:00:00`).toLocaleDateString("en-US");

  return (
    <div className="mb-6 rounded border border-slate-200 bg-slate-50 p-4">
      <dl className="grid grid-cols-[minmax(5rem,auto)_1fr] gap-x-4 gap-y-2.5 text-sm">
        <DetailRow label="Ref #" value={String(row.ref_no)} />
        <DetailRow label="Date" value={dateLabel} />
        <DetailRow label="Type" value={row.type} />
        <DetailRow label="Payee" value={row.payee_label || "—"} />
        <DetailRow label="Category" value={row.category_summary || "—"} />
        <DetailRow label="Subtotal" value={formatExpenseMoney(row.subtotal, row.currency_code)} />
        <DetailRow label="Sales tax" value={formatExpenseMoney(row.tax_total, row.currency_code)} />
        <DetailRow label="Total" value={formatExpenseMoney(row.total, row.currency_code)} />
        <DetailRow label="Total (EGP)" value={formatExpenseMoney(row.total_egp, "EGP")} />
      </dl>
    </div>
  );
}

export function ExpenseBulkDeleteConfirmBody({
  rows,
  totalLabel,
}: {
  rows: ExpenseListRow[];
  totalLabel: string;
}) {
  const preview = rows.slice(0, 5);
  const remaining = rows.length - preview.length;

  return (
    <div className="mb-6 space-y-3">
      <p className="text-sm text-slate-600">
        {rows.length} transaction{rows.length === 1 ? "" : "s"} totaling <strong>{totalLabel}</strong> will be
        permanently deleted.
      </p>
      <div className="overflow-x-auto rounded border border-slate-200">
        <table className="min-w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-3 py-2">Ref #</th>
              <th className="px-3 py-2">Date</th>
              <th className="px-3 py-2">Payee</th>
              <th className="px-3 py-2">Category</th>
              <th className="px-3 py-2 text-right">Total</th>
            </tr>
          </thead>
          <tbody>
            {preview.map((row) => (
              <tr key={row.id} className="border-t border-slate-100">
                <td className="px-3 py-2">{row.ref_no}</td>
                <td className="px-3 py-2">{new Date(`${row.payment_date}T12:00:00`).toLocaleDateString("en-US")}</td>
                <td className="max-w-[140px] truncate px-3 py-2">{row.payee_label || "—"}</td>
                <td className="max-w-[160px] truncate px-3 py-2">{row.category_summary || "—"}</td>
                <td className="px-3 py-2 text-right tabular-nums">{formatExpenseMoney(row.total, row.currency_code)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {remaining > 0 ? <p className="text-xs text-slate-500">and {remaining} more…</p> : null}
    </div>
  );
}
