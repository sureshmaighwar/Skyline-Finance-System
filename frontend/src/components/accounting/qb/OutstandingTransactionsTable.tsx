import { formatExpenseMoney } from "../../../lib/expenses";
import type { OpenInvoiceRow, ReceivePaymentColumnId } from "../../../lib/invoices";
import { RECEIVE_PAYMENT_COLUMNS } from "../../../lib/invoices";
import { QbSortableHeader } from "../../expenses/qb/QbSortableHeader";

type OutstandingTransactionsTableProps = {
  rows: OpenInvoiceRow[];
  selected: Set<number>;
  payments: Record<number, string>;
  currencyCode: string;
  visibleColumns: ReceivePaymentColumnId[];
  ordering: string;
  onToggleRow: (id: number) => void;
  onToggleAll: (checked: boolean) => void;
  onPaymentChange: (id: number, value: string) => void;
  onSort: (key: string) => void;
  isLoading?: boolean;
};

export function OutstandingTransactionsTable({
  rows,
  selected,
  payments,
  currencyCode,
  visibleColumns,
  ordering,
  onToggleRow,
  onToggleAll,
  onPaymentChange,
  onSort,
  isLoading,
}: OutstandingTransactionsTableProps) {
  const sortDir = ordering.startsWith("-") ? "desc" : "asc";
  const activeSortKey = ordering.startsWith("-") ? ordering.slice(1) : ordering;
  const show = (id: ReceivePaymentColumnId) => visibleColumns.includes(id);
  const colCount = 1 + visibleColumns.length;

  if (isLoading) {
    return <p className="py-8 text-center text-sm text-slate-500">Loading outstanding transactions…</p>;
  }

  if (!rows.length) {
    return <p className="py-8 text-center text-sm text-slate-500">There are no transactions matching the criteria.</p>;
  }

  return (
    <div className="overflow-x-auto">
      <table className="qb-table w-full min-w-[720px] text-sm">
        <thead className="border-b text-[11px] uppercase text-slate-500">
          <tr>
            <th className="px-3 py-2">
              <input
                type="checkbox"
                checked={rows.length > 0 && rows.every((r) => selected.has(r.id))}
                onChange={(e) => onToggleAll(e.target.checked)}
              />
            </th>
            {show("description") ? (
              <QbSortableHeader label="Description" sortKey="invoice_no" activeSortKey={activeSortKey} sortDir={sortDir} onSort={onSort} />
            ) : null}
            {show("due_date") ? (
              <QbSortableHeader label="Due date" sortKey="due_date" activeSortKey={activeSortKey} sortDir={sortDir} onSort={onSort} />
            ) : null}
            {show("original_amount") ? <th className="px-3 py-2 text-right font-semibold">Original amount</th> : null}
            {show("open_balance") ? (
              <QbSortableHeader label="Open balance" sortKey="balance_due" activeSortKey={activeSortKey} sortDir={sortDir} onSort={onSort} align="right" />
            ) : null}
            {show("payment") ? <th className="px-3 py-2 text-right font-semibold">Payment</th> : null}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} id={`open-invoice-${row.id}`} className="border-b border-slate-100 hover:bg-slate-50">
              <td className="px-3 py-2">
                <input type="checkbox" checked={selected.has(row.id)} onChange={() => onToggleRow(row.id)} />
              </td>
              {show("description") ? <td className="px-3 py-2">{row.description}</td> : null}
              {show("due_date") ? <td className="px-3 py-2">{row.due_date ?? "—"}</td> : null}
              {show("original_amount") ? (
                <td className="px-3 py-2 text-right tabular-nums">{formatExpenseMoney(row.original_amount, currencyCode)}</td>
              ) : null}
              {show("open_balance") ? (
                <td className="px-3 py-2 text-right tabular-nums">{formatExpenseMoney(row.open_balance, currencyCode)}</td>
              ) : null}
              {show("payment") ? (
                <td className="px-3 py-2">
                  <input
                    value={payments[row.id] ?? row.payment}
                    onChange={(e) => onPaymentChange(row.id, e.target.value)}
                    className="qb-input w-full rounded border px-2 py-1 text-right text-sm"
                  />
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <td colSpan={colCount} className="px-3 py-2 text-right text-xs text-slate-500">
              {rows.length} transaction{rows.length === 1 ? "" : "s"}
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

export function readReceivePaymentColumns(): ReceivePaymentColumnId[] {
  try {
    const raw = sessionStorage.getItem("skyline_receive_payment_columns");
    if (raw) return JSON.parse(raw) as ReceivePaymentColumnId[];
  } catch {
    /* ignore */
  }
  return RECEIVE_PAYMENT_COLUMNS.filter((c) => c.default).map((c) => c.id);
}
